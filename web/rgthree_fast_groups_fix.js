import { app } from "../../scripts/app.js";

/** Keep rgthree's canvas-drawn Fast Groups rows inside the node bounds.
 *
 *  ComfyUI's layout store can report a content width larger than the node's
 *  own size (for example after the node is resized narrower). The widget
 *  renderer passes that inflated width to custom widgets, so the toggle rows
 *  are painted past the node background and over neighbouring nodes. Clamp
 *  the width to the node's real size for these two node types.
 */

const FAST_GROUP_TYPES = new Set([
  "Fast Groups Bypasser (rgthree)",
  "Fast Groups Muter (rgthree)",
]);

function clampWidgetDraw(widget) {
  if (!widget || typeof widget.draw !== "function" || widget.__astralClampedWidth) {
    return;
  }
  const originalDraw = widget.draw;
  widget.__astralClampedWidth = true;
  widget.draw = function drawClampedWidget(
    ctx,
    target,
    width,
    posY,
    height,
    ...rest
  ) {
    const nodeWidth = Math.max(
      0,
      Number(target?.size?.[0]) || Number(width) || 0,
    );
    return originalDraw.call(
      this,
      ctx,
      target,
      nodeWidth,
      posY,
      height,
      ...rest,
    );
  };
}

function clampWidgetWidths(node) {
  if (!node || node.__astralClampInstalled) return;
  node.__astralClampInstalled = true;

  for (const widget of node.widgets || []) clampWidgetDraw(widget);

  // Fast Groups rows are created later by the rgthree service, so wrap the
  // widget factories instead of only clamping the widgets present at load.
  for (const method of ["addCustomWidget", "addWidget"]) {
    const original = node[method];
    if (typeof original !== "function") continue;
    node[method] = function addClampedWidget(...args) {
      const widget = original.apply(this, args);
      clampWidgetDraw(widget);
      return widget;
    };
  }
}

app.registerExtension({
  name: "ComfyUI-Astral-Manage.RgthreeFastGroupsSizeFix",
  nodeCreated(node) {
    if (FAST_GROUP_TYPES.has(node?.type)) clampWidgetWidths(node);
  },
  loadedGraphNode(node) {
    if (FAST_GROUP_TYPES.has(node?.type)) clampWidgetWidths(node);
  },
  afterConfigureGraph() {
    for (const node of app.graph?._nodes || []) {
      if (FAST_GROUP_TYPES.has(node?.type)) clampWidgetWidths(node);
    }
  },
});
