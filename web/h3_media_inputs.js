// H3 reference media: Prompt-Processor-style self-built dynamic sockets.
//
// The wire names are dotted (ref_images.ref_image_1, ...) because existing
// workflows serialize those exact keys. They are plain V3 inputs on the
// backend - no COMFY_AUTOGROW_V3 and no group-head rows. This module only
// controls how many sockets are visible: base + highest connected + 1,
// capped per group. display_name on the backend keeps the visible label bare.

const MEDIA_GROUPS = Object.freeze([
  { group: "ref_images", base: "ref_image", type: "IMAGE", limit: 9 },
  { group: "ref_videos", base: "ref_video", type: "IMAGE", limit: 3 },
  { group: "ref_video_audios", base: "ref_video_audio", type: "AUDIO", limit: 3 },
  { group: "ref_audios", base: "ref_audio", type: "AUDIO", limit: 3 },
]);

const MEDIA_GROUP_ORDER = Object.freeze(
  Object.fromEntries(MEDIA_GROUPS.map((config, index) => [config.group, index])),
);

// Dotted names with the full group prefix; reject cross-group mismatches
// (e.g. ref_images.ref_video_1) so a stray slot is never adopted.
const MEDIA_NAME_RE =
  /^(ref_images|ref_videos|ref_video_audios|ref_audios)\.ref_(image|video|video_audio|audio)_(\d+)$/;

const EXPECTED_BASE = Object.freeze({
  ref_images: "image",
  ref_videos: "video",
  ref_video_audios: "video_audio",
  ref_audios: "audio",
});

function parseMediaInput(input) {
  const name = typeof input === "string" ? input : String(input?.name || "");
  const match = MEDIA_NAME_RE.exec(name);
  if (!match) return null;
  const [, group, base, rawIndex] = match;
  if (EXPECTED_BASE[group] !== base) return null;
  const config = MEDIA_GROUPS.find((item) => item.group === group);
  const index = Number(rawIndex);
  if (!config || !Number.isInteger(index) || index < 1 || index > config.limit) return null;
  return { group, base, index, name };
}

function mediaInputName(config, index) {
  return `${config.group}.${config.base}_${index}`;
}

function mediaInputLabel(config, index) {
  return `${config.base}_${index}`;
}

function isInputConnected(input, slot, node) {
  if (node && Number.isInteger(slot)) {
    if (typeof node.isInputConnected === "function") return node.isInputConnected(slot);
    try {
      return node.getInputLink?.(slot) != null;
    } catch {
      return false;
    }
  }
  return input?.link != null;
}

function desiredInputCount(config, inputs, isConnected) {
  let highest = 0;
  for (const [slot, input] of (inputs || []).entries()) {
    const parsed = parseMediaInput(input);
    if (parsed?.group === config.group && isConnected(input, slot) && parsed.index > highest) {
      highest = parsed.index;
    }
  }
  return highest === 0 ? 1 : Math.min(config.limit, highest + 1);
}

function graphLink(node, linkRef) {
  if (linkRef == null) return null;
  if (typeof linkRef === "object") return linkRef;
  const links = node.graph?.links;
  if (links instanceof Map) {
    return links.get(linkRef) || links.get(String(linkRef)) || null;
  }
  if (Array.isArray(links)) {
    return links.find((link) => String(link?.id) === String(linkRef)) || null;
  }
  return links?.[linkRef] || links?.[String(linkRef)] || null;
}

function updateInputLabels(node) {
  for (const input of node.inputs || []) {
    const parsed = parseMediaInput(input);
    if (!parsed) continue;
    const label = mediaInputLabel(
      MEDIA_GROUPS.find((item) => item.group === parsed.group),
      parsed.index,
    );
    input.label = label;
    input.localized_name = label;
  }
}

function inputLinkAt(node, slot) {
  if (typeof node.getInputLink === "function") {
    try {
      const link = node.getInputLink(slot);
      if (link) return link;
    } catch {
      // Fall through to legacy slot storage.
    }
  }
  const input = node.inputs?.[slot];
  try {
    return graphLink(node, input?.link);
  } catch {
    return null;
  }
}

function setLinkTargetSlot(link, slot) {
  if (!link) return false;
  if (Array.isArray(link)) {
    link[4] = slot;
    return Number(link[4]) === slot;
  }
  try {
    link.target_slot = slot;
    return Number(link.target_slot) === slot;
  } catch {
    return false;
  }
}

// Moving inputs between occupied slots must be atomic: the frontend's link
// store rejects a one-by-one target_slot update when the destination is still
// taken, which silently leaves old links pointing at the wrong sockets.
function reorderNodeInputs(node, nextInputs) {
  const inputs = node.inputs || [];
  if (nextInputs.length !== inputs.length) return false;
  if (nextInputs.every((input, slot) => input === inputs[slot])) return false;

  if (!node.graph) {
    inputs.splice(0, inputs.length, ...nextInputs);
    return true;
  }

  const originalInputs = inputs.slice();
  const participants = [];
  for (let slot = 0; slot < inputs.length; slot += 1) {
    const link = inputLinkAt(node, slot);
    if (link) participants.push({ input: inputs[slot], link, from: slot });
  }

  const park = (entries) => {
    let parked = true;
    entries.forEach((entry, index) => {
      if (!parked) return;
      if (!setLinkTargetSlot(entry.link, -(index + 1))) parked = false;
    });
    return parked;
  };
  const restore = (order) => {
    park(participants);
    inputs.splice(0, inputs.length, ...order);
    for (const entry of participants) setLinkTargetSlot(entry.link, entry.from);
  };

  if (!park(participants)) {
    restore(originalInputs);
    return false;
  }

  const targetSlots = new Map(nextInputs.map((input, slot) => [input, slot]));
  inputs.splice(0, inputs.length, ...nextInputs);
  let ok = true;
  for (const entry of participants) {
    const target = targetSlots.get(entry.input);
    if (target == null || !setLinkTargetSlot(entry.link, target)) {
      ok = false;
      break;
    }
  }
  if (!ok) {
    restore(originalInputs);
    return false;
  }
  return true;
}

function reorderMediaInputs(node) {
  const inputs = node.inputs || [];
  const mediaInputs = inputs.filter(parseMediaInput);
  if (mediaInputs.length < 2) return false;
  const sortedMedia = [...mediaInputs].sort((left, right) => {
    const a = parseMediaInput(left);
    const b = parseMediaInput(right);
    return MEDIA_GROUP_ORDER[a.group] - MEDIA_GROUP_ORDER[b.group] || a.index - b.index;
  });
  const reordered = inputs.slice();
  let cursor = 0;
  for (let slot = 0; slot < reordered.length; slot += 1) {
    if (!parseMediaInput(reordered[slot])) continue;
    reordered[slot] = sortedMedia[cursor];
    cursor += 1;
  }
  return reorderNodeInputs(node, reordered);
}

// Pre-PP-port graphs restore with bare autogrow group heads (ref_images, ...)
// that parseMediaInput() cannot see (it only accepts dotted ports), so sync
// used to leave those rows on the node forever. Remove only those legacy
// group-head rows; dotted ports and all other inputs are left untouched.
// Slots are removed in reverse so earlier indices stay valid.
function removeLegacyGroupHeads(node) {
  const removals = [];
  for (const [slot, input] of (node.inputs || []).entries()) {
    const name = typeof input?.name === "string" ? input.name : "";
    if (!Object.prototype.hasOwnProperty.call(MEDIA_GROUP_ORDER, name)) continue;
    const type = String(input?.type || "").toUpperCase();
    if (type !== "COMFY_AUTOGROW_V3" && !type.includes("AUTOGROW")) continue;
    removals.push(slot);
  }
  for (const slot of removals.reverse()) {
    node.removeInput(slot);
  }
  return removals.length > 0;
}

// user_prompt is the backend's last optional input (h3_chat.py, after the 18
// dotted media ports), so fresh nodes get it at the bottom. Restored old
// graphs may keep it mid-list; move it to the end, keeping its link slot in
// sync (same approach as reorderMediaInputs). Only the exact bare name
// "user_prompt" is matched - dotted ports and first/last_frame stay put.
const USER_PROMPT_NAME = "user_prompt";

function moveUserPromptToBottom(node) {
  const inputs = node.inputs || [];
  const slot = inputs.findIndex((input) => input?.name === USER_PROMPT_NAME);
  if (slot < 0 || slot === inputs.length - 1) return false;
  const reordered = inputs.slice();
  const [input] = reordered.splice(slot, 1);
  reordered.push(input);
  return reorderNodeInputs(node, reordered);
}

export function syncH3MediaInputs(node) {
  if (!node || !Array.isArray(node.inputs)) return false;
  let changed = false;
  if (removeLegacyGroupHeads(node)) changed = true;
  const isConnected = (input, slot) => isInputConnected(input, slot, node);

  for (const config of MEDIA_GROUPS) {
    const desired = desiredInputCount(config, node.inputs, isConnected);
    const existing = new Map();
    for (const input of node.inputs) {
      const parsed = parseMediaInput(input);
      if (parsed?.group === config.group) existing.set(parsed.index, input);
    }
    for (let index = 1; index <= desired; index += 1) {
      if (existing.has(index)) continue;
      const label = mediaInputLabel(config, index);
      const input = node.addInput(mediaInputName(config, index), config.type, { label });
      input.label = label;
      input.localized_name = label;
      existing.set(index, input);
      changed = true;
    }
    const removals = [];
    for (const [slot, input] of node.inputs.entries()) {
      const parsed = parseMediaInput(input);
      if (parsed?.group === config.group && parsed.index > desired && !isConnected(input, slot)) {
        removals.push(slot);
      }
    }
    for (const slot of removals.reverse()) {
      node.removeInput(slot);
      changed = true;
    }
  }

  if (reorderMediaInputs(node)) changed = true;
  if (moveUserPromptToBottom(node)) changed = true;
  updateInputLabels(node);
  if (changed) node.graph?.setDirtyCanvas?.(true, true);
  return changed;
}
