import { app } from "../../scripts/app.js";

const MODE = 1001;
const MODE_TEXT = "Right-Angle Curve";
const RADIUS = 5;
const PORT_STUB = 10 + RADIUS;
const CLEARANCE = 5;
const CHANNEL_STEP = 10;
const CHANNEL_TOLERANCE = 8;
const MAX_DETOUR = 220;

const frameChannels = [];
const frameSegments = [];
const frameRoutePlan = new Map();
let frameRects = [];
let frameRectsReady = false;
const state = { patched: false, option: false };

function isActive() {
  return Number(app.canvas?.links_render_mode) === MODE;
}

function collectNodeRects() {
  const graph = app.canvas?.graph || app.graph;
  const nodes = graph?._nodes || [];
  const title = Number(window.LiteGraph?.NODE_TITLE_HEIGHT) || 30;
  const rects = [];
  for (const node of nodes) {
    if (!node || node.flags?.collapsed) continue;
    const width = Number(node.size?.[0]) || 0;
    const height = Number(node.size?.[1]) || 0;
    if (width <= 0 || height <= 0) continue;
    rects.push({
      id: String(node.id),
      x1: node.pos[0] - CLEARANCE,
      y1: node.pos[1] - title - CLEARANCE,
      x2: node.pos[0] + width + CLEARANCE,
      y2: node.pos[1] + height + CLEARANCE,
    });
  }
  return rects;
}

function resetFrameLanes() {
  frameChannels.length = 0;
  frameSegments.length = 0;
  frameRoutePlan.clear();
  frameRects = collectNodeRects();
  frameRectsReady = true;
}

function segmentHitsRect(x1, y1, x2, y2, rect) {
  if (Math.abs(x1 - x2) < 0.01) {
    return (
      x1 > rect.x1 &&
      x1 < rect.x2 &&
      Math.max(y1, y2) > rect.y1 &&
      Math.min(y1, y2) < rect.y2
    );
  }
  if (Math.abs(y1 - y2) < 0.01) {
    return (
      y1 > rect.y1 &&
      y1 < rect.y2 &&
      Math.max(x1, x2) > rect.x1 &&
      Math.min(x1, x2) < rect.x2
    );
  }
  return false;
}

function countNodeHits(pts, rects, excluded) {
  let hits = 0;
  for (const rect of rects) {
    for (let i = 1; i < pts.length; i++) {
      const portStub = i === 1 || i === pts.length - 1;
      if (portStub && excluded?.has(rect.id)) continue;
      if (
        segmentHitsRect(
          pts[i - 1][0],
          pts[i - 1][1],
          pts[i][0],
          pts[i][1],
          rect,
        )
      ) {
        hits++;
        break;
      }
    }
  }
  return hits;
}

function countChannelHits(pts, channels) {
  let hits = 0;
  for (let i = 1; i < pts.length; i++) {
    const [x1, y1] = pts[i - 1];
    const [x2, y2] = pts[i];
    if (Math.abs(x1 - x2) > 0.01) continue;
    const low = Math.min(y1, y2);
    const high = Math.max(y1, y2);
    for (const range of channels) {
      if (
        Math.abs(x1 - range.x) < CHANNEL_TOLERANCE &&
        high > range.y1 + 0.5 &&
        low < range.y2 - 0.5
      ) {
        hits++;
        break;
      }
    }
  }
  return hits;
}

function registerChannels(pts, channels) {
  for (let i = 1; i < pts.length; i++) {
    const [x1, y1] = pts[i - 1];
    const [x2, y2] = pts[i];
    if (Math.abs(x1 - x2) > 0.01) continue;
    channels.push({
      x: x1,
      y1: Math.min(y1, y2),
      y2: Math.max(y1, y2),
    });
  }
}

function isBetterScore(a, b) {
  if (!b) return true;
  const length = Math.max(a.length, b.length);
  for (let i = 0; i < length; i++) {
    const diff = (a[i] || 0) - (b[i] || 0);
    if (Math.abs(diff) > 1e-6) return diff < 0;
  }
  return false;
}

function isZeroScore(score) {
  return score.every((value) => value === 0);
}

function registerSegments(pts) {
  for (let i = 1; i < pts.length; i++) {
    const [x1, y1] = pts[i - 1];
    const [x2, y2] = pts[i];
    if (Math.abs(x1 - x2) < 0.01 && Math.abs(y1 - y2) < 0.01) continue;
    frameSegments.push({ x1, y1, x2, y2 });
  }
}

function countCrossings(pts, segments) {
  let hits = 0;
  for (let i = 1; i < pts.length; i++) {
    const [x1, y1] = pts[i - 1];
    const [x2, y2] = pts[i];
    const vertical = Math.abs(x1 - x2) < 0.01;
    const horizontal = Math.abs(y1 - y2) < 0.01;
    if (!vertical && !horizontal) continue;
    for (let j = 0; j < segments.length; j++) {
      const seg = segments[j];
      if (vertical) {
        if (Math.abs(seg.y1 - seg.y2) > 0.01) continue;
        const low = Math.min(y1, y2);
        const high = Math.max(y1, y2);
        const left = Math.min(seg.x1, seg.x2);
        const right = Math.max(seg.x1, seg.x2);
        if (x1 > left + 0.5 && x1 < right - 0.5 && seg.y1 > low + 0.5 && seg.y1 < high - 0.5) {
          hits += 1;
        }
      } else {
        if (Math.abs(seg.x1 - seg.x2) > 0.01) continue;
        const low = Math.min(x1, x2);
        const high = Math.max(x1, x2);
        const top = Math.min(seg.y1, seg.y2);
        const bottom = Math.max(seg.y1, seg.y2);
        if (seg.x1 > low + 0.5 && seg.x1 < high - 0.5 && y1 > top + 0.5 && y1 < bottom - 0.5) {
          hits += 1;
        }
      }
    }
  }
  return hits;
}

function dist(a, b) {
  return Math.hypot(b[0] - a[0], b[1] - a[1]);
}

function measure(pts) {
  const seg = [];
  let total = 0;
  for (let i = 1; i < pts.length; i++) {
    const length = dist(pts[i - 1], pts[i]);
    seg.push(length);
    total += length;
  }
  return { seg, total };
}

function dedupe(pts) {
  const out = [];
  for (const point of pts) {
    const previous = out[out.length - 1];
    if (previous && Math.abs(previous[0] - point[0]) < 0.5 && Math.abs(previous[1] - point[1]) < 0.5) {
      continue;
    }
    out.push(point);
  }
  return out;
}

function straightRoute(s, e) {
  const pts = dedupe([
    [s.x, s.y],
    [e.x, e.y],
  ]);
  return pts.length < 2 ? null : { pts, measure: measure(pts) };
}

function slotPoint(node, slot, isInput) {
  const getter = isInput ? node.getInputPos : node.getOutputPos;
  if (typeof getter !== "function") return null;
  try {
    const pos = getter.call(node, slot);
    if (
      pos
      && Number.isFinite(Number(pos[0]))
      && Number.isFinite(Number(pos[1]))
    ) {
      return { x: Number(pos[0]), y: Number(pos[1]) };
    }
  } catch {
    // Fall back to sequential routing when slot geometry is unavailable.
  }
  return null;
}

function graphLinkList(graph) {
  const links = graph?.links;
  if (!links) return [];
  if (typeof links.values === "function") return Array.from(links.values());
  if (Array.isArray(links)) return links;
  return Object.values(links);
}

function computeRoute(linkData) {
  if (linkData.startDirection !== "right" || linkData.endDirection !== "left") {
    return null;
  }

  const s = linkData.startPoint;
  const e = linkData.endPoint;

  if (Math.abs(e.y - s.y) <= 10 && e.x - s.x >= 10) {
    return straightRoute(s, e);
  }

  if (!frameRectsReady) {
    frameRects = collectNodeRects();
    frameRectsReady = true;
  }

  const graph = app.canvas?.graph || app.graph;
  const rawId = linkData.id;
  const link =
    graph?.getLink?.(rawId) || graph?.getLink?.(Number(rawId)) || null;
  const excluded = new Set();
  if (link) {
    excluded.add(String(link.origin_id));
    excluded.add(String(link.target_id));
  }

  const minX = Math.min(s.x, e.x) - MAX_DETOUR;
  const maxX = Math.max(s.x, e.x) + MAX_DETOUR;
  const minY = Math.min(s.y, e.y) - MAX_DETOUR;
  const maxY = Math.max(s.y, e.y) + MAX_DETOUR;
  const relevant = frameRects.filter(
    (rect) =>
      !excluded.has(rect.id) &&
      rect.x2 >= minX &&
      rect.x1 <= maxX &&
      rect.y2 >= minY &&
      rect.y1 <= maxY,
  );
  const uRelevant = frameRects.filter(
    (rect) =>
      rect.x2 >= minX &&
      rect.x1 <= maxX &&
      rect.y2 >= minY &&
      rect.y1 <= maxY,
  );

  const makePoints = (midX) =>
    dedupe([
      [s.x, s.y],
      [midX, s.y],
      [midX, e.y],
      [e.x, e.y],
    ]);

  const scorePoints = (pts) => {
    const nodeHits = countNodeHits(pts, relevant);
    const channelHits = countChannelHits(pts, frameChannels);
    const crossingHits = countCrossings(pts, frameSegments);
    return {
      pts,
      score: [nodeHits, channelHits, crossingHits],
    };
  };

  const forward = e.x - s.x >= PORT_STUB * 2;
  let best = null;

  if (forward) {
    const startX = s.x + PORT_STUB;
    const endX = e.x - PORT_STUB;
    for (let midX = startX; midX <= endX + 0.01; midX += CHANNEL_STEP) {
      const candidate = scorePoints(makePoints(midX));
      if (isBetterScore(candidate.score, best?.score)) best = candidate;
      if (isZeroScore(candidate.score)) break;
    }
    if (
      best &&
      !isZeroScore(best.score) &&
      Math.abs((endX - startX) % CHANNEL_STEP) > 0.01
    ) {
      const candidate = scorePoints(makePoints(endX));
      if (isBetterScore(candidate.score, best.score)) best = candidate;
    }
  } else {
    // Backward or too-short forward: loop around so the input is entered
    // from the left, with a horizontal final segment into the port.
    const rightX = s.x + PORT_STUB;
    const leftX = e.x - PORT_STUB;
    const top = Math.min(s.y, e.y);
    const bottom = Math.max(s.y, e.y);
    const middle = (top + bottom) / 2;
    const detourYs = [];
    for (let y = middle; y >= top - 0.01; y -= CHANNEL_STEP) {
      detourYs.push(y);
    }
    for (let y = middle + CHANNEL_STEP; y <= bottom + 0.01; y += CHANNEL_STEP) {
      detourYs.push(y);
    }
    for (const detourY of detourYs) {
      const pts = dedupe([
        [s.x, s.y],
        [rightX, s.y],
        [rightX, detourY],
        [leftX, detourY],
        [leftX, e.y],
        [e.x, e.y],
      ]);
      const nodeHits = countNodeHits(pts, uRelevant, excluded);
      const channelHits = countChannelHits(pts, frameChannels);
      const crossingHits = countCrossings(pts, frameSegments);
      const crossesSource =
        leftX > Math.min(s.x, rightX) &&
        leftX < Math.max(s.x, rightX) &&
        s.y > Math.min(detourY, e.y) &&
        s.y < Math.max(detourY, e.y);
      const score = [nodeHits, channelHits, crossingHits, crossesSource ? 1 : 0];
      if (isBetterScore(score, best?.score)) {
        best = { pts, score };
      }
      if (isZeroScore(score)) break;
    }
  }
  if (!best) return null;

  registerChannels(best.pts, frameChannels);
  registerSegments(best.pts);
  return { pts: best.pts, measure: measure(best.pts) };
}

function routeMatchesPlan(plan, linkData) {
  const s = linkData.startPoint;
  const e = linkData.endPoint;
  return (
    plan
    && Math.abs(plan.s.x - s.x) < 0.75
    && Math.abs(plan.s.y - s.y) < 0.75
    && Math.abs(plan.e.x - e.x) < 0.75
    && Math.abs(plan.e.y - e.y) < 0.75
  );
}

function compareRoutePriority(a, b) {
  const aForward = a.endPoint.x - a.startPoint.x >= PORT_STUB * 2;
  const bForward = b.endPoint.x - b.startPoint.x >= PORT_STUB * 2;
  if (aForward !== bForward) return aForward ? -1 : 1;
  if (aForward) {
    const aDown = a.endPoint.y >= a.startPoint.y;
    const bDown = b.endPoint.y >= b.startPoint.y;
    if (aDown !== bDown) return aDown ? -1 : 1;
    if (Math.abs(a.startPoint.y - b.startPoint.y) > 0.01) {
      return aDown
        ? b.startPoint.y - a.startPoint.y
        : a.startPoint.y - b.startPoint.y;
    }
  }
  const aSpan = Math.abs(a.endPoint.y - a.startPoint.y);
  const bSpan = Math.abs(b.endPoint.y - b.startPoint.y);
  if (Math.abs(aSpan - bSpan) > 0.01) return bSpan - aSpan;
  if (Math.abs(a.startPoint.y - b.startPoint.y) > 0.01) {
    return b.startPoint.y - a.startPoint.y;
  }
  if (Math.abs(a.endPoint.y - b.endPoint.y) > 0.01) {
    return b.endPoint.y - a.endPoint.y;
  }
  if (Math.abs(a.startPoint.x - b.startPoint.x) > 0.01) {
    return a.startPoint.x - b.startPoint.x;
  }
  return String(a.id).localeCompare(String(b.id));
}

// Plan the whole frame before drawing so nested bundles get lanes in
// geometry order (lower/farther connections turn first) instead of whichever
// link the renderer visits first claiming the innermost lane.
function planFrameRoutes() {
  frameRoutePlan.clear();
  const graph = app.canvas?.graph || app.graph;
  const liteGraph = window.LiteGraph;
  if (!graph || liteGraph?.vueNodesMode) return;
  const RIGHT = Number(liteGraph?.RIGHT ?? 4);
  const LEFT = Number(liteGraph?.LEFT ?? 3);
  const straight = [];
  const routed = [];
  for (const link of graphLinkList(graph)) {
    if (!link || link.parentId != null) continue;
    if (link.origin_id == null || link.target_id == null) continue;
    let from = null;
    let to = null;
    try {
      from = graph.getNodeById?.(link.origin_id) || null;
      to = graph.getNodeById?.(link.target_id) || null;
    } catch {
      from = null;
      to = null;
    }
    if (!from || !to) continue;
    const output = from.outputs?.[link.origin_slot];
    const input = to.inputs?.[link.target_slot];
    if (!output || !input) continue;
    if (Number(output.dir || RIGHT) !== RIGHT) continue;
    if (Number(input.dir || LEFT) !== LEFT) continue;
    const s = slotPoint(from, link.origin_slot, false);
    const e = slotPoint(to, link.target_slot, true);
    if (!s || !e) continue;
    const item = {
      id: link.id,
      startPoint: s,
      endPoint: e,
      startDirection: "right",
      endDirection: "left",
    };
    if (Math.abs(e.y - s.y) <= 10 && e.x - s.x >= 10) {
      straight.push(item);
    } else {
      routed.push(item);
    }
  }
  for (const item of straight) {
    const route = straightRoute(item.startPoint, item.endPoint);
    if (!route) continue;
    registerSegments(route.pts);
    frameRoutePlan.set(String(item.id), {
      s: item.startPoint,
      e: item.endPoint,
      route,
    });
  }
  routed.sort(compareRoutePriority);
  for (const item of routed) {
    const route = computeRoute(item);
    if (!route) continue;
    frameRoutePlan.set(String(item.id), {
      s: item.startPoint,
      e: item.endPoint,
      route,
    });
  }
}

function buildRoute(linkData) {
  if (linkData.startDirection !== "right" || linkData.endDirection !== "left") {
    return null;
  }
  const plan = frameRoutePlan.get(String(linkData.id));
  if (routeMatchesPlan(plan, linkData)) return plan.route;
  return computeRoute(linkData);
}

function emitRounded(path, pts) {
  path.moveTo(pts[0][0], pts[0][1]);
  for (let i = 1; i < pts.length - 1; i++) {
    const previous = pts[i - 1];
    const corner = pts[i];
    const next = pts[i + 1];
    const radius = Math.min(
      RADIUS,
      dist(previous, corner) / 3,
      dist(corner, next) / 3,
    );
    path.arcTo(
      corner[0],
      corner[1],
      next[0],
      next[1],
      Math.max(0.5, radius),
    );
  }
  const last = pts[pts.length - 1];
  path.lineTo(last[0], last[1]);
}

function pointAt(pts, measured, t) {
  let target = Math.max(0, Math.min(1, t)) * measured.total;
  for (let i = 0; i < measured.seg.length; i++) {
    if (target <= measured.seg[i] || i === measured.seg.length - 1) {
      const f = measured.seg[i] > 0 ? target / measured.seg[i] : 0;
      const a = pts[i];
      const b = pts[i + 1];
      return {
        x: a[0] + (b[0] - a[0]) * f,
        y: a[1] + (b[1] - a[1]) * f,
        angle: Math.atan2(b[1] - a[1], b[0] - a[0]),
      };
    }
    target -= measured.seg[i];
  }
  const last = pts[pts.length - 1];
  return { x: last[0], y: last[1], angle: 0 };
}

function applyCenter(linkData, route) {
  const { pts, measure: measured } = route;
  let best = 0;
  let bestLength = -1;
  for (let i = 0; i < measured.seg.length; i++) {
    if (measured.seg[i] > bestLength) {
      bestLength = measured.seg[i];
      best = i;
    }
  }
  const a = pts[best];
  const b = pts[best + 1] || pts[best];
  linkData.centerPos = {
    x: (a[0] + b[0]) / 2,
    y: (a[1] + b[1]) / 2,
  };
  linkData.centerAngle = Math.atan2(b[1] - a[1], b[0] - a[0]);
}

function withCoreLinkRenderer(callback) {
  const state = document.getElementById("ct-panel")?.__ct_state;
  if (!state) return callback();

  const saved = {
    hoverOnly: state.hoverOnly,
    chainColorEnabled: state.chainColorEnabled,
    effectsEnabled: state.effectsEnabled,
    linkIconEnabled: state.linkIconEnabled,
    lineStyleGlobal: state.lineStyleGlobal,
  };
  state.hoverOnly = false;
  state.chainColorEnabled = false;
  state.effectsEnabled = false;
  state.linkIconEnabled = false;
  state.lineStyleGlobal = "auto";
  try {
    return callback();
  } finally {
    Object.assign(state, saved);
  }
}

function installPatches() {
  const canvas = app.canvas;
  if (!canvas?.linkRenderer?.pathRenderer) return false;

  const rendererProto = Object.getPrototypeOf(canvas.linkRenderer.pathRenderer);
  if (rendererProto.__astralRoundedInstalled) {
    state.patched = true;
    return true;
  }
  rendererProto.__astralRoundedInstalled = true;

  const originalDrawLink = rendererProto.drawLink;
  rendererProto.drawLink = function (ctx, linkData, context) {
    linkData.__astralRounded = null;
    if (
      isActive() &&
      this === app.canvas?.linkRenderer?.pathRenderer &&
      linkData.id !== "temp" &&
      linkData.id !== "dragging"
    ) {
      try {
        linkData.__astralRounded = buildRoute(linkData);
      } catch (error) {
        console.warn("[Astral-Manage] Right-angle curve path calculation failed", error);
      }
    }
    return originalDrawLink.call(this, ctx, linkData, context);
  };

  const originalDrawLinkPath = rendererProto.drawLinkPath;
  rendererProto.drawLinkPath = function (
    ctx,
    path,
    linkData,
    context,
    lineWidth,
    color,
  ) {
    if (!linkData.__astralRounded) {
      return originalDrawLinkPath.call(
        this,
        ctx,
        path,
        linkData,
        context,
        lineWidth,
        color,
      );
    }
    ctx.strokeStyle = color;
    ctx.lineWidth = lineWidth;
    ctx.lineJoin = "round";
    emitRounded(path, linkData.__astralRounded.pts);
    ctx.stroke(path);
  };

  const originalCenter = rendererProto.calculateCenterPoint;
  rendererProto.calculateCenterPoint = function (linkData, context) {
    if (linkData.__astralRounded) {
      applyCenter(linkData, linkData.__astralRounded);
      return;
    }
    return originalCenter.call(this, linkData, context);
  };

  const originalPoint = rendererProto.computeConnectionPoint;
  rendererProto.computeConnectionPoint = function (linkData, t, context) {
    if (linkData.__astralRounded) {
      return pointAt(
        linkData.__astralRounded.pts,
        linkData.__astralRounded.measure,
        t,
      );
    }
    return originalPoint.call(this, linkData, t, context);
  };

  const canvasProto = canvas.constructor.prototype;
  const originalDrawConnections = canvasProto.drawConnections;
  canvasProto.drawConnections = function (ctx, ...args) {
    if (this === app.canvas && isActive()) {
      resetFrameLanes();
      try {
        planFrameRoutes();
      } catch (error) {
        resetFrameLanes();
        console.warn("[Astral-Manage] Right-angle curve route planning failed", error);
      }
      return withCoreLinkRenderer(() =>
        originalDrawConnections.call(this, ctx, ...args),
      );
    }
    return originalDrawConnections.call(this, ctx, ...args);
  };

  state.patched = true;
  return true;
}

function installOption() {
  const vueApp =
    document.querySelector("#vue-app")?.__vue_app__ ??
    document.querySelector("#app")?.__vue_app__;
  const pinia = vueApp?.config?.globalProperties?.$pinia;
  if (!pinia?._s) return false;

  for (const [, store] of pinia._s) {
    const bag = store.settingsById ?? store.settings;
    const definition =
      bag?.["Comfy.LinkRenderMode"] ?? bag?.get?.("Comfy.LinkRenderMode");
    if (!definition || !Array.isArray(definition.options)) continue;
    if (!definition.options.some((option) => Number(option.value) === MODE)) {
      definition.options.push({ value: MODE, text: MODE_TEXT });
    }
    state.option = true;
    return true;
  }
  return false;
}

app.registerExtension({
  name: "ComfyUI-Astral-Manage.RoundedLinkMode",
  setup() {
    let tries = 0;
    const timer = setInterval(() => {
      if (!state.patched) installPatches();
      if (!state.option) installOption();
      if (state.patched && state.option) {
        clearInterval(timer);
        return;
      }
      if (++tries > 120) clearInterval(timer);
    }, 250);
  },
});
