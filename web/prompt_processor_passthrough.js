/** Prompt Processor pass-through for skipped nodes.
 *
 *  When a Prompt Processor is bypassed (mode 4) or muted (mode 2), ComfyUI
 *  omits it from the API prompt and resolves its outputs through the generic
 *  bypass rules. That routes "prompt" to the first matching STRING input
 *  (system_prompt) and mutes produce nothing at all. Redirect every downstream
 *  link of the "prompt" output to the source of the linked "user_prompt"
 *  input instead, so a skipped processor still hands the user prompt to the
 *  next node.
 */

const NODE_TYPE = "Prompt Processor";
const PROMPT_OUTPUT = "prompt";
const USER_PROMPT_INPUT = "user_prompt";
const SKIPPED_MODES = new Set([2, 4]); // NEVER (mute), BYPASS

function readLink(link) {
  if (Array.isArray(link)) {
    return {
      id: link[0],
      originId: link[1],
      originSlot: link[2],
      targetId: link[3],
      targetSlot: link[4],
    };
  }
  if (link && typeof link === "object") {
    return {
      id: link.id,
      originId: link.origin_id ?? link.originId,
      originSlot: link.origin_slot ?? link.originSlot,
      targetId: link.target_id ?? link.targetId,
      targetSlot: link.target_slot ?? link.targetSlot,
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

/** Rewrites the API prompt in place. Returns the number of links redirected. */
export function applyPromptProcessorPassThrough(workflow, output) {
  if (!workflow || !output) return 0;
  const nodes = Array.isArray(workflow.nodes) ? workflow.nodes : [];
  const links = Array.isArray(workflow.links) ? workflow.links : [];
  const nodeById = new Map(
    nodes.map((node) => [String(node?.id), node]),
  );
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

    const userLink = links
      .map(readLink)
      .find((link) => link && sameId(link.id, userInput.link));
    if (!userLink) continue;

    const sourceId = String(userLink.originId);
    // The user prompt source may itself be skipped/muted; do not create a
    // dangling API link.
    if (!output[sourceId]) continue;
    const sourceSlot = Number(userLink.originSlot);

    for (const rawLink of links) {
      const link = readLink(rawLink);
      if (!link) continue;
      if (!sameId(link.originId, node.id)) continue;
      if (Number(link.originSlot) !== promptSlot) continue;

      const target = nodeById.get(String(link.targetId));
      const targetInput = target?.inputs?.[Number(link.targetSlot)];
      const inputName = targetInput?.name;
      const apiTarget = output[String(link.targetId)];
      if (!inputName || !apiTarget?.inputs) continue;

      apiTarget.inputs[inputName] = [sourceId, sourceSlot];
      redirected += 1;
    }
  }

  return redirected;
}
