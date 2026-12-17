/** Prompt Processor pass-through for skipped nodes.
 *
 *  When a Prompt Processor is bypassed (mode 4) or muted (mode 2), ComfyUI
 *  omits it from the API prompt and resolves its outputs through the generic
 *  bypass rules. That routes "prompt" to the first matching STRING input
 *  (user_prompt) and mutes produce nothing at all. Redirect every downstream
 *  link of the "prompt" output to the source of the linked "user_prompt"
 *  input instead, so a skipped processor still hands the user prompt to the
 *  next node.
 *
 *  Virtual relay nodes (SetGroup / GetGroup, Reroute) never appear in the API
 *  prompt, so both ends of the redirect have to walk through them:
 *  - downstream: SetGroup -> matching GetGroup output -> real target input
 *  - upstream: a bypassed/virtual node feeding user_prompt resolves to the
 *    node its own bypass rules would pass through (for example an ignored
 *    easy stylesSelector forwarding its positive input).
 */

const NODE_TYPE = "Prompt Processor";
const PROMPT_OUTPUT = "prompt";
const USER_PROMPT_INPUT = "user_prompt";
const SKIPPED_MODES = new Set([2, 4]); // NEVER (mute), BYPASS
const SET_GROUP_TYPE = "AstralSetGroup";
const GET_GROUP_TYPE = "AstralGetGroup";
const REROUTE_TYPES = new Set(["Reroute", "Reroute (rgthree)"]);
const MAX_TRACE_DEPTH = 64;

function readLink(link) {
  if (Array.isArray(link)) {
    return {
      id: link[0],
      originId: link[1],
      originSlot: link[2],
      targetId: link[3],
      targetSlot: link[4],
      type: link[5],
    };
  }
  if (link && typeof link === "object") {
    return {
      id: link.id,
      originId: link.origin_id ?? link.originId,
      originSlot: link.origin_slot ?? link.originSlot,
      targetId: link.target_id ?? link.targetId,
      targetSlot: link.target_slot ?? link.targetSlot,
      type: link.type,
    };
  }
  return null;
}

function sameId(left, right) {
  return String(left) === String(right);
}

function slotIndex(slots, name) {
  return Array.isArray(slots)
    ? slots.findIndex((slot) => slot?.name === name)
    : -1;
}

function portNameKey(name) {
  return String(name ?? "").trim().toLocaleLowerCase();
}

function typeList(type) {
  const raw = Array.isArray(type) ? type : String(type ?? "").split(",");
  return raw.map((item) => String(item).trim()).filter(Boolean);
}

function typesCompatible(left, right) {
  const leftTypes = typeList(left);
  const rightTypes = typeList(right);
  if (!leftTypes.length || !rightTypes.length) {
    return leftTypes.includes("*") || rightTypes.includes("*");
  }
  if (leftTypes.includes("*") || rightTypes.includes("*")) return true;
  return leftTypes.some((item) => rightTypes.includes(item));
}

function linkTable(links) {
  const parsed = [];
  const byOrigin = new Map();
  const byTarget = new Map();
  const byId = new Map();
  for (const rawLink of links) {
    const link = readLink(rawLink);
    if (!link) continue;
    parsed.push(link);
    if (link.id != null) byId.set(String(link.id), link);
    const originKey = `${String(link.originId)}:${Number(link.originSlot)}`;
    let bucket = byOrigin.get(originKey);
    if (!bucket) {
      bucket = [];
      byOrigin.set(originKey, bucket);
    }
    bucket.push(link);
    byTarget.set(
      `${String(link.targetId)}:${Number(link.targetSlot)}`,
      link,
    );
  }
  return { parsed, byOrigin, byTarget, byId };
}

function liveNodes(graph) {
  return Array.isArray(graph?._nodes) ? graph._nodes : [];
}

function liveNodeById(graph, id) {
  return liveNodes(graph).find((node) => sameId(node?.id, id)) || null;
}

// Exact match through the live GetGroup binding when the graph is available,
// so duplicate SetGroup port names cannot redirect the wrong group.
function liveGetOutputsForSetPort(graph, setId, setSlot) {
  const matches = [];
  let canUseLiveBindings = false;
  for (const node of liveNodes(graph)) {
    if (node?.type !== GET_GROUP_TYPE) continue;
    if (typeof node.getResolvedPort !== "function") continue;
    canUseLiveBindings = true;
    const outputs = node.outputs || [];
    for (let slot = 0; slot < outputs.length; slot += 1) {
      const output = outputs[slot];
      if (!output || output._astralGetPlaceholder) continue;
      let port = null;
      try {
        port = node.getResolvedPort(slot);
      } catch {
        port = null;
      }
      if (!port?.setNode) continue;
      if (
        sameId(port.setNode.id, setId)
        && Number(port.slot) === Number(setSlot)
      ) {
        matches.push({ nodeId: node.id, slot });
      }
    }
  }
  return canUseLiveBindings ? matches : null;
}

function workflowGetOutputsForSetPort(nodes, portName) {
  const key = portNameKey(portName);
  if (!key || key === "*") return [];
  const matches = [];
  for (const node of nodes) {
    if (node?.type !== GET_GROUP_TYPE) continue;
    (node.outputs || []).forEach((output, slot) => {
      if (portNameKey(output?.name) === key) {
        matches.push({ nodeId: node.id, slot });
      }
    });
  }
  return matches;
}

function redirectLink(link, context, depth) {
  if (!link || depth > MAX_TRACE_DEPTH) return 0;
  const targetId = String(link.targetId);
  const target = context.nodeById.get(targetId);
  if (!target) return 0;
  const targetSlot = Number(link.targetSlot);
  const visitKey = `${link.id ?? ""}:${targetId}:${targetSlot}`;
  if (context.visited.has(visitKey)) return 0;
  context.visited.add(visitKey);

  if (target.type === SET_GROUP_TYPE) {
    const portName = target.inputs?.[targetSlot]?.name;
    if (!portName || portNameKey(portName) === "*") return 0;
    const liveGraph = context.graph;
    const liveSet = liveGraph ? liveNodeById(liveGraph, target.id) : null;
    const liveMatches = liveSet
      ? liveGetOutputsForSetPort(liveGraph, liveSet.id, targetSlot)
      : null;
    const consumers = liveMatches ?? workflowGetOutputsForSetPort(
      context.nodes,
      portName,
    );
    let count = 0;
    for (const consumer of consumers) {
      const outLinks = context.byOrigin.get(
        `${String(consumer.nodeId)}:${Number(consumer.slot)}`,
      ) || [];
      for (const outLink of outLinks) {
        count += redirectLink(outLink, context, depth + 1);
      }
    }
    return count;
  }

  if (REROUTE_TYPES.has(target.type)) {
    const outLinks = context.byOrigin.get(`${targetId}:0`) || [];
    let count = 0;
    for (const outLink of outLinks) {
      count += redirectLink(outLink, context, depth + 1);
    }
    return count;
  }

  const inputName = target.inputs?.[targetSlot]?.name;
  const apiTarget = context.output[targetId];
  if (!inputName || !apiTarget?.inputs) return 0;

  apiTarget.inputs[inputName] = [context.sourceId, context.sourceSlot];
  return 1;
}

function bypassInputIndex(inputs, outputSlot, outputType, targetType) {
  const targetRaw = Array.isArray(targetType)
    ? targetType.join(",")
    : String(targetType ?? "");
  if (targetRaw === "*" || targetRaw === "") {
    return inputs.length > outputSlot ? outputSlot : 0;
  }
  const opposite = inputs[outputSlot];
  if (
    opposite
    && typesCompatible(opposite.type, outputType)
    && typesCompatible(opposite.type, targetType)
  ) {
    return outputSlot;
  }
  const exact = inputs.findIndex(
    (input) => String(input?.type ?? "") === targetRaw,
  );
  if (exact !== -1) return exact;
  return inputs.findIndex(
    (input) => (
      typesCompatible(input?.type, outputType)
      && typesCompatible(input?.type, targetType)
    ),
  );
}

function resolveGetGroupInput(nodeId, slot, targetType, context, depth) {
  const liveNode = context.graph ? liveNodeById(context.graph, nodeId) : null;
  if (liveNode && typeof liveNode.getResolvedPort === "function") {
    let port = null;
    try {
      port = liveNode.getResolvedPort(slot);
    } catch {
      port = null;
    }
    if (port?.setNode) {
      const inputLink = context.byTarget.get(
        `${String(port.setNode.id)}:${Number(port.slot)}`,
      );
      if (!inputLink) return null;
      return resolveOutputSource(
        inputLink.originId,
        inputLink.originSlot,
        targetType || inputLink.type,
        context,
        depth + 1,
      );
    }
  }

  const node = context.nodeById.get(String(nodeId));
  const key = portNameKey(node?.outputs?.[slot]?.name);
  if (!key || key === "*") return null;
  for (const candidate of context.nodes) {
    if (candidate?.type !== SET_GROUP_TYPE) continue;
    const inputIndex = (candidate.inputs || []).findIndex(
      (input) => portNameKey(input?.name) === key,
    );
    if (inputIndex < 0) continue;
    const inputLinkId = candidate.inputs[inputIndex]?.link;
    if (inputLinkId == null) continue;
    const inputLink = context.byId.get(String(inputLinkId));
    if (!inputLink) continue;
    return resolveOutputSource(
      inputLink.originId,
      inputLink.originSlot,
      targetType || inputLink.type,
      context,
      depth + 1,
    );
  }
  return null;
}

// Resolves an upstream output to a node that actually exists in the API
// prompt, following skipped/virtual nodes the same way frontend execution does.
function resolveOutputSource(nodeId, slot, targetType, context, depth) {
  if (depth > MAX_TRACE_DEPTH) return null;
  const workflowNode = context.nodeById.get(String(nodeId));
  const liveNode = context.graph ? liveNodeById(context.graph, nodeId) : null;
  const nodeType = workflowNode?.type ?? liveNode?.type;
  const isVirtual = Boolean(liveNode?.isVirtualNode) || REROUTE_TYPES.has(nodeType);
  const apiNode = context.output[String(nodeId)];
  if (apiNode && !isVirtual) {
    return { nodeId: String(nodeId), slot: Number(slot) };
  }

  const visitKey = `SRC:${String(nodeId)}:${Number(slot)}`;
  if (context.sourceVisited.has(visitKey)) return null;
  context.sourceVisited.add(visitKey);

  const mode = Number(workflowNode?.mode ?? liveNode?.mode ?? 0);
  if (mode === 2) return null; // Muted nodes produce no output.

  if (nodeType === NODE_TYPE && SKIPPED_MODES.has(mode)) {
    const inputIndex = workflowNode
      ? Array.isArray(workflowNode.inputs)
        ? workflowNode.inputs.findIndex(
          (input) => input?.name === USER_PROMPT_INPUT,
        )
        : -1
      : -1;
    const userInput = inputIndex >= 0 ? workflowNode.inputs[inputIndex] : null;
    if (userInput?.link == null) return null;
    const inputLink = context.byId.get(String(userInput.link));
    if (!inputLink) return null;
    return resolveOutputSource(
      inputLink.originId,
      inputLink.originSlot,
      userInput.type || inputLink.type || targetType,
      context,
      depth + 1,
    );
  }

  if (mode === 4) {
    const inputs = workflowNode?.inputs || liveNode?.inputs || [];
    const outputs = workflowNode?.outputs || liveNode?.outputs || [];
    const outputSlot = Number(slot);
    const outputType = outputs[outputSlot]?.type ?? targetType ?? "*";
    const finalType = targetType || outputType;
    const inputIndex = bypassInputIndex(
      inputs,
      outputSlot,
      outputType,
      finalType,
    );
    if (inputIndex < 0) return null;
    const inputLinkId = inputs[inputIndex]?.link;
    if (inputLinkId == null) return null;
    const inputLink = context.byId.get(String(inputLinkId));
    if (!inputLink) return null;
    return resolveOutputSource(
      inputLink.originId,
      inputLink.originSlot,
      finalType,
      context,
      depth + 1,
    );
  }

  if (REROUTE_TYPES.has(nodeType)) {
    const inputLinkId = workflowNode?.inputs?.[0]?.link;
    if (inputLinkId == null) return null;
    const inputLink = context.byId.get(String(inputLinkId));
    if (!inputLink) return null;
    return resolveOutputSource(
      inputLink.originId,
      inputLink.originSlot,
      targetType || inputLink.type,
      context,
      depth + 1,
    );
  }

  if (nodeType === GET_GROUP_TYPE) {
    return resolveGetGroupInput(String(nodeId), Number(slot), targetType, context, depth);
  }

  return null;
}

/** Rewrites the API prompt in place. Returns the number of links redirected. */
export function applyPromptProcessorPassThrough(workflow, output, graph = null) {
  if (!workflow || !output) return 0;
  const nodes = Array.isArray(workflow.nodes) ? workflow.nodes : [];
  const links = Array.isArray(workflow.links) ? workflow.links : [];
  const nodeById = new Map(
    nodes.map((node) => [String(node?.id), node]),
  );
  const { parsed: parsedLinks, byOrigin, byTarget, byId } = linkTable(links);
  let redirected = 0;

  for (const node of nodes) {
    if (node?.type !== NODE_TYPE) continue;
    if (!SKIPPED_MODES.has(Number(node.mode))) continue;

    const promptSlot = slotIndex(node.outputs, PROMPT_OUTPUT);
    if (promptSlot < 0) continue;

    const userInput = Array.isArray(node.inputs)
      ? node.inputs.find((slot) => slot?.name === USER_PROMPT_INPUT)
      : null;
    if (userInput?.link == null) continue;

    const userLink = parsedLinks.find(
      (link) => sameId(link.id, userInput.link),
    );
    if (!userLink) continue;

    const context = {
      nodes,
      nodeById,
      output,
      graph,
      byOrigin,
      byTarget,
      byId,
      sourceVisited: new Set(),
      visited: new Set(),
      sourceId: null,
      sourceSlot: -1,
    };
    const source = resolveOutputSource(
      userLink.originId,
      userLink.originSlot,
      userLink.type || userInput.type || "*",
      context,
      0,
    );
    // The user prompt source may itself be muted/unresolvable; do not create
    // a dangling API link.
    if (!source) continue;
    context.sourceId = source.nodeId;
    context.sourceSlot = source.slot;

    const promptLinks = byOrigin.get(`${String(node.id)}:${promptSlot}`) || [];
    for (const link of promptLinks) {
      redirected += redirectLink(link, context, 0);
    }
  }

  return redirected;
}
