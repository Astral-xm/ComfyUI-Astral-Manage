// Astral 边界框编辑器：ComfyUI 官方“创建边界框”（CreateBoundingBoxes）节点的编辑器只有“节点 2.0”版本，
// 经典画布下只显示一行“仅限 Node 2.0”。这里在经典画布下把那一行换成框的预览，点一下打开大窗口画框。
// 结果原样写回官方节点的 editor_state（同一种格式），所以运行、输出、在 2.0 里打开、发给没装本节点包的人都和官方一样。
import { app } from "../../scripts/app.js";
import { api } from "../../scripts/api.js";
import {
    FONT_PRESETS,
    HANDLE,
    applyFont,
    boxColor,
    boxFromDrag,
    boxLabel,
    currentFont,
    dragBox,
    fitView,
    hitAll,
    hitTest,
    moveInList,
    nextOverlapped,
    normalizeBoxes,
    snapDimension,
    syncIncoming,
    wrapText
} from "./bounding_box_logic.js";

const NODE_TYPE = "CreateBoundingBoxes";
const WIDGET = "editor_state";
const FEATURE = "边界框编辑器";
const BG_FEATURE = "边界框背景尺寸同步";
const DIALOG_ID = "astral-bbox-dialog";
const PREVIEW_HEIGHT = 240;
const GRID_DIVISIONS = 32;

const h = (tag, props, ...children) => {
    const el = document.createElement(tag);
    for (const [key, value] of Object.entries(props || {})) {
        if (value == null || value === false) continue;
        if (key === "class") el.className = value;
        else if (key === "style") Object.assign(el.style, value);
        else if (key.startsWith("on")) el.addEventListener(key.slice(2).toLowerCase(), value);
        else if (key === "value" && tag === "select") continue;
        else if (key in el && key !== "list") el[key] = value;
        else el.setAttribute(key, value === true ? "" : value);
    }
    for (const child of children.flat(Infinity)) {
        if (child == null || child === false) continue;
        el.append(child.nodeType ? child : document.createTextNode(String(child)));
    }
    if (tag === "select" && props?.value != null) el.value = props.value;
    return el;
};

// 改画布上的东西时包一层，ComfyUI 会把这一步记进撤销（Ctrl+Z）
const withUndo = (change) => {
    const canvas = app.canvas;
    canvas?.emitBeforeChange?.();
    try {
        return change();
    } finally {
        canvas?.emitAfterChange?.();
        canvas?.setDirty?.(true, true);
    }
};

// 跟着 ComfyUI 一起处理画布、鼠标的功能用这个包一层：自己出错就停用自己（这次打开页面期间），
// 退回 ComfyUI 原来的样子，不影响 ComfyUI 其它功能。
const brokenFeatures = new Set();
const runGuarded = (name, run, fallback) => {
    if (brokenFeatures.has(name)) return fallback?.();
    try {
        return run();
    } catch (error) {
        brokenFeatures.add(name);
        console.warn(`[Astral] ${name}出错，已自动停用（不影响 ComfyUI 其它功能）：`, error);
        return fallback?.();
    }
};

const STYLE = `
#${DIALOG_ID} { width: min(1040px, 96vw); max-height: 94vh; padding: 0; border-radius: 10px; border: 1px solid var(--border-color, #555);
    background: var(--comfy-menu-bg, #252525); color: var(--input-text, #ddd); }
#${DIALOG_ID} .nbbx-wrap { display: flex; flex-direction: column; max-height: 94vh; }
#${DIALOG_ID} .nbbx-bar { display: flex; align-items: center; gap: 8px; padding: 10px 14px; border-bottom: 1px solid var(--border-color, #444); }
#${DIALOG_ID} .nbbx-bar b { flex: 1; font-size: 15px; }
#${DIALOG_ID} .nbbx-main { display: flex; gap: 12px; padding: 12px 14px; min-height: 0; overflow: auto; }
#${DIALOG_ID} .nbbx-stage { flex: none; display: flex; flex-direction: column; gap: 6px; }
#${DIALOG_ID} canvas { border-radius: 6px; cursor: crosshair; touch-action: none; background: #151515; }
#${DIALOG_ID} .nbbx-tip { font-size: 12px; opacity: 0.7; line-height: 1.6; }
#${DIALOG_ID} .nbbx-side { flex: 1; min-width: 240px; display: flex; flex-direction: column; gap: 10px; }
#${DIALOG_ID} .nbbx-list { display: flex; flex-direction: column; gap: 4px; max-height: 210px; overflow: auto; }
#${DIALOG_ID} .nbbx-item { display: flex; align-items: center; gap: 6px; padding: 5px 8px; border-radius: 6px; border: 1px solid transparent; cursor: pointer; font-size: 12px; text-align: left;
    background: var(--comfy-input-bg, #333); color: inherit; }
#${DIALOG_ID} .nbbx-item.on { border-color: var(--p-primary-color, #6aa1ff); }
#${DIALOG_ID} .nbbx-item i { width: 10px; height: 10px; border-radius: 2px; flex: none; }
#${DIALOG_ID} .nbbx-form { display: flex; flex-direction: column; gap: 8px; padding: 10px; border-radius: 8px; background: rgba(255, 255, 255, 0.04); }
#${DIALOG_ID} .nbbx-form label { display: flex; flex-direction: column; gap: 3px; font-size: 12px; opacity: 0.9; }
#${DIALOG_ID} .nbbx-form textarea, #${DIALOG_ID} .nbbx-form input[type=text] { width: 100%; box-sizing: border-box; background: var(--comfy-input-bg, #222); color: inherit;
    border: 1px solid var(--border-color, #444); border-radius: 5px; padding: 5px 7px; font: inherit; font-size: 13px; }
#${DIALOG_ID} .nbbx-row { display: flex; align-items: center; gap: 6px; flex-wrap: wrap; font-size: 12px; }
#${DIALOG_ID} .nbbx-font { flex: 1; min-width: 0; background: var(--comfy-input-bg, #222); color: inherit; border: 1px solid var(--border-color, #444); border-radius: 5px; padding: 4px 6px; font: inherit; font-size: 13px; }
#${DIALOG_ID} .nbbx-colors input[type=color] { width: 30px; height: 24px; padding: 0; border: none; background: transparent; cursor: pointer; }
#${DIALOG_ID} .nbbx-btn { padding: 4px 10px; border-radius: 6px; border: 1px solid var(--border-color, #444); background: var(--comfy-input-bg, #333); color: inherit; cursor: pointer; font: inherit; font-size: 12px; }
#${DIALOG_ID} .nbbx-btn:hover { border-color: var(--p-primary-color, #6aa1ff); }
#${DIALOG_ID} .nbbx-btn.primary { background: var(--p-primary-color, #3b82f6); border-color: transparent; color: #fff; }
#${DIALOG_ID} .nbbx-btn.on { border-color: var(--p-primary-color, #6aa1ff); box-shadow: 0 0 0 1px var(--p-primary-color, #6aa1ff); }
#${DIALOG_ID} .nbbx-foot { display: flex; justify-content: flex-end; gap: 8px; padding: 10px 14px; border-top: 1px solid var(--border-color, #444); }
`;

export const isBboxNode = (node) => (node?.comfyClass ?? node?.type) === NODE_TYPE;
const widgetOf = (node, name) => node.widgets?.find((widget) => widget.name === name);
const dims = (node) => [Number(widgetOf(node, "width")?.value) || 1024, Number(widgetOf(node, "height")?.value) || 1024];

// ---------- 背景图：接在“背景”上的加载图片节点的图，或者上次运行时节点存下的背景 ----------

const backgrounds = new Map();
export const rememberBackground = (nodeId, output) => {
    const image = output?.background_images?.[0];
    if (!image?.filename) return;
    const params = new URLSearchParams({ filename: image.filename, type: image.type || "temp", subfolder: image.subfolder || "" });
    backgrounds.set(String(nodeId), api.apiURL ? api.apiURL(`/view?${params}`) : `/view?${params}`);
};
const backgroundUrl = (node) => {
    const input = node.inputs?.find((slot) => slot.name === "background");
    const link = input?.link != null ? node.graph?.links?.[input.link] ?? node.graph?.getLink?.(input.link) : null;
    const source = link ? node.graph?.getNodeById?.(link.origin_id) : null;
    return source?.imgs?.[0]?.src || backgrounds.get(String(node.id)) || null;
};

// ---------- 和官方 2.0 编辑器一样的两件“后台”事 ----------

const loadImage = (url) => new Promise((resolve, reject) => {
    const image = new Image();
    image.onload = () => resolve(image);
    image.onerror = reject;
    image.src = url;
});

const setWidget = (widget, value) => {
    if (!widget) return;
    widget.value = value;
    widget.callback?.(value);
};

// 接了背景图：宽高改成背景图的尺寸（按 16 取整），已经画的框按比例跟着缩放（官方内部存的是比例，效果一样）
export const applyDimensions = (node, imageW, imageH) => {
    const width = snapDimension(imageW);
    const height = snapDimension(imageH);
    const [oldW, oldH] = dims(node);
    if (!Number.isFinite(width) || !Number.isFinite(height) || (width === oldW && height === oldH)) return false;
    const state = widgetOf(node, WIDGET);
    if (Array.isArray(state?.value) && state.value.length) {
        setWidget(state, normalizeBoxes(state.value, oldW, oldH).map((box) => ({
            ...box,
            x: Math.round(box.x * width / oldW),
            y: Math.round(box.y * height / oldH),
            width: Math.round(box.width * width / oldW),
            height: Math.round(box.height * height / oldH)
        })));
    }
    setWidget(widgetOf(node, "width"), width);
    setWidget(widgetOf(node, "height"), height);
    fitNodeToPicture(node, width, height);
    node.setDirtyCanvas?.(true, true);
    return true;
};

// 背景图改了宽高比以后，节点高度跟着图的比例调一次，预览下面不空一大块（之后你手动拉的大小不会被改）
const MAX_FIT_PREVIEW = 600;
const fitNodeToPicture = (node, width, height) => {
    const widget = widgetOf(node, WIDGET);
    if (!widget?.y || !(node.size?.length >= 2) || typeof node.setSize !== "function") return;
    const previewW = node.size[0] - 30;
    const previewH = Math.min(MAX_FIT_PREVIEW, Math.max(PREVIEW_HEIGHT - 34, previewW * height / width));
    const wanted = Math.round(widget.y + previewH + 34 + 8);
    const minimum = node.computeSize?.()[1] ?? 0;
    const next = Math.max(minimum, wanted);
    if (Math.abs(next - node.size[1]) > 2) node.setSize([node.size[0], next]);
};

// 接在“bboxes”上的上游框：上游变了就载入画布并记下（last_incoming），没变就保持你改过的
export const applyIncoming = (node, incoming, initial = false) => {
    const input = node.inputs?.find((slot) => slot.name === "bboxes");
    if (input?.link == null) return false;
    const state = widgetOf(node, WIDGET);
    const last = widgetOf(node, "last_incoming");
    const change = syncIncoming(incoming, last?.value, state?.value, initial);
    if (!change) return false;
    if (change.editor) setWidget(state, change.editor);
    setWidget(last, change.last);
    node.setDirtyCanvas?.(true, true);
    return true;
};

// ---------- 编辑窗口 ----------

// 有背景图时先把图读进来：这张图还没调过宽高就先调好（调过了就尊重你手动改的），再打开窗口
export const openBboxEditor = async (node, options = {}) => {
    const url = backgroundUrl(node);
    const image = url ? await loadImage(url).catch(() => null) : null;
    if (image && node.astralBgUrlApplied !== url) {
        node.astralBgUrlApplied = url;
        applyDimensions(node, image.naturalWidth, image.naturalHeight);
    }
    const saved = await showEditor(node, image, options.select);
    node.astralBboxSelected = -1;
    return saved;
};

const showEditor = (node, backgroundImage, select) => new Promise((resolve) => {
    if (!document.getElementById("astral-bbox-style")) document.head.append(h("style", { id: "astral-bbox-style", textContent: STYLE }));
    document.getElementById(DIALOG_ID)?.remove();
    const widget = widgetOf(node, WIDGET);
    const [canvasW, canvasH] = dims(node);
    let boxes = normalizeBoxes(widget?.value, canvasW, canvasH);
    let selected = Number.isInteger(select) && boxes[select] ? select : boxes.length ? boxes.length - 1 : -1;
    // 网格默认关：开着时起点会跳到最近的格子上，画起来不跟手
    let useGrid = false;
    const grid = () => (useGrid ? Math.max(1, Math.round(Math.max(canvasW, canvasH) / GRID_DIVISIONS)) : 0);

    const view = fitView(canvasW, canvasH, Math.min(640, window.innerWidth * 0.62), Math.min(600, window.innerHeight * 0.66));
    // 高分屏按实际像素画，字和线不发虚
    const dpr = Math.max(1, Math.min(3, window.devicePixelRatio || 1));
    const canvas = h("canvas", { width: Math.round(view.width * dpr), height: Math.round(view.height * dpr), style: { width: `${view.width}px`, height: `${view.height}px` } });
    const ctx = canvas.getContext?.("2d");
    const background = backgroundImage;
    // 按画布在屏幕上实际显示的大小换算（窗口被挤小时也不会错位）
    const toCanvas = (event) => {
        const rect = canvas.getBoundingClientRect();
        const ratioX = rect.width ? view.width / rect.width : 1;
        const ratioY = rect.height ? view.height / rect.height : 1;
        return [(event.clientX - rect.left) * ratioX / view.scale, (event.clientY - rect.top) * ratioY / view.scale];
    };

    const draw = () => {
        if (!ctx) return;
        const s = view.scale;
        ctx.setTransform?.(dpr, 0, 0, dpr, 0, 0);
        ctx.clearRect(0, 0, view.width, view.height);
        ctx.fillStyle = "#151515";
        ctx.fillRect(0, 0, view.width, view.height);
        if (background?.complete && background.naturalWidth) ctx.drawImage(background, 0, 0, view.width, view.height);
        if (useGrid) {
            ctx.fillStyle = "rgba(255, 255, 255, 0.12)";
            const step = grid() * s;
            for (let x = step; x < view.width; x += step) for (let y = step; y < view.height; y += step) ctx.fillRect(x - 0.5, y - 0.5, 1, 1);
        }
        boxes.forEach((box, index) => {
            const color = boxColor(box, index);
            const [x, y, w, bh] = [box.x * s, box.y * s, box.width * s, box.height * s];
            ctx.fillStyle = `${color}33`;
            ctx.fillRect(x, y, w, bh);
            ctx.lineWidth = index === selected ? 2.5 : 1.5;
            ctx.strokeStyle = color;
            ctx.setLineDash?.(box.metadata.type === "text" ? [6, 4] : []);
            ctx.strokeRect(x, y, w, bh);
            ctx.setLineDash?.([]);
            ctx.fillStyle = color;
            ctx.font = "bold 12px \"Microsoft YaHei\", sans-serif";
            ctx.textBaseline = "top";
            const label = boxLabel(box, index);
            const labelW = ctx.measureText(label).width + 8;
            ctx.fillRect(x, y, Math.min(labelW, Math.max(w, 24)), 18);
            ctx.fillStyle = "#111";
            ctx.save();
            ctx.beginPath();
            ctx.rect(x, y, Math.max(w, 24), 18);
            ctx.clip();
            ctx.fillText(label, x + 4, y + 3);
            ctx.restore();
            // 框里写上内容（和官方一样：文字框显示“文本” — 描述，物体框显示描述）
            const quoted = box.metadata.text ? `“${box.metadata.text}”${box.metadata.desc ? ` — ${box.metadata.desc}` : ""}` : box.metadata.desc;
            const body = box.metadata.type === "text" ? quoted : box.metadata.desc;
            const room = Math.floor((bh - 24) / 15);
            if (body && w > 30 && room > 0) {
                ctx.save();
                ctx.beginPath();
                ctx.rect(x, y + 18, w, bh - 18);
                ctx.clip();
                ctx.font = "12px \"Microsoft YaHei\", sans-serif";
                ctx.fillStyle = "#f0f0f0";
                ctx.shadowColor = "rgba(0, 0, 0, 0.8)";
                ctx.shadowBlur = 3;
                wrapText(body, w - 10, (line) => ctx.measureText(line).width, room).forEach((line, row) => ctx.fillText(line, x + 5, y + 22 + row * 15));
                ctx.restore();
            }
            if (index === selected) {
                ctx.fillStyle = "#fff";
                for (const [cx, cy] of [[x, y], [x + w, y], [x, y + bh], [x + w, y + bh]]) ctx.fillRect(cx - 4, cy - 4, 8, 8);
            }
        });
        if (dragging?.preview) {
            const b = dragging.preview;
            ctx.strokeStyle = "#fff";
            ctx.setLineDash?.([4, 4]);
            ctx.strokeRect(b.x * s, b.y * s, b.width * s, b.height * s);
            ctx.setLineDash?.([]);
        }
    };

    // 鼠标：点空白处拖 = 画新框；点框里 = 选中并拖动；拖四个角 = 改大小
    let dragging = null;
    canvas.addEventListener("pointerdown", (event) => {
        const point = toCanvas(event);
        let hit = hitTest(boxes, point, HANDLE / view.scale);
        const hits = hitAll(boxes, point);
        // 已经选中的框在鼠标下面时优先拖它（叠在一起时不会抢成上面那个）
        if (hit?.mode === "move" && hits.includes(selected)) hit = { index: selected, mode: "move" };
        canvas.setPointerCapture?.(event.pointerId);
        if (hit) {
            const previous = selected;
            selected = hit.index;
            dragging = { mode: hit.mode, start: point, original: { ...boxes[hit.index] }, hits, previous, moved: false };
        } else {
            dragging = { mode: "new", start: point };
        }
        refresh();
    });
    canvas.addEventListener("pointermove", (event) => {
        if (!dragging) {
            const hit = hitTest(boxes, toCanvas(event), HANDLE / view.scale);
            canvas.style.cursor = !hit ? "crosshair" : hit.mode === "move" ? "move" : (hit.mode === "nw" || hit.mode === "se" ? "nwse-resize" : "nesw-resize");
            return;
        }
        const point = toCanvas(event);
        if (Math.hypot(point[0] - dragging.start[0], point[1] - dragging.start[1]) * view.scale > 3) dragging.moved = true;
        if (dragging.mode !== "new" && !dragging.moved) return;
        if (dragging.mode === "new") {
            dragging.preview = boxFromDrag(dragging.start, point, canvasW, canvasH, grid());
        } else {
            boxes[selected] = dragBox(dragging.original, dragging.mode, [point[0] - dragging.start[0], point[1] - dragging.start[1]], canvasW, canvasH, grid());
        }
        draw();
    });
    const endDrag = () => {
        // 没拖动、只是在叠着的框上又点了一下：换到下面那个
        if (dragging && dragging.mode === "move" && !dragging.moved && dragging.hits.length > 1 && dragging.hits.includes(dragging.previous)) {
            selected = nextOverlapped(dragging.hits, dragging.previous);
        }
        if (dragging?.mode === "new") {
            if (dragging.preview) {
                boxes.push(dragging.preview);
                selected = boxes.length - 1;
            } else {
                selected = -1;
            }
        }
        dragging = null;
        refresh();
    };
    canvas.addEventListener("pointerup", endDrag);
    // 双击框：选中它，光标直接放进文本 / 描述框（官方是双击在框上直接改字）
    canvas.addEventListener("dblclick", (event) => {
        const hit = hitTest(boxes, toCanvas(event), HANDLE / view.scale);
        if (!hit) return;
        selected = hit.index;
        refresh();
        const field = boxes[selected].metadata.type === "text" ? form.querySelector("input[type=text]") : form.querySelector("textarea");
        field?.focus();
        field?.select?.();
    });
    canvas.addEventListener("pointercancel", endDrag);

    // 右边：框的列表 + 选中框的设置
    const list = h("div", { class: "nbbx-list" });
    const form = h("div", { class: "nbbx-form" });
    const update = (patch) => {
        if (selected < 0) return;
        boxes[selected] = { ...boxes[selected], metadata: { ...boxes[selected].metadata, ...patch } };
        draw();
        renderList();
    };
    const renderList = () => {
        list.replaceChildren(...(boxes.length
            ? boxes.map((box, index) => h("button", {
                type: "button",
                class: `nbbx-item${index === selected ? " on" : ""}`,
                onClick: () => { selected = index; refresh(); }
            }, h("i", { style: { background: boxColor(box, index) } }), boxLabel(box, index)))
            : [h("div", { class: "nbbx-tip" }, "还没有框：在左边画布上按住鼠标拖一下就画出一个。")]));
    };
    const renderForm = () => {
        if (selected < 0 || !boxes[selected]) {
            form.replaceChildren(h("div", { class: "nbbx-tip" }, "点一个框可以设置它的类型、文本、描述和调色板。"));
            return;
        }
        const box = boxes[selected];
        const kind = (value, label) => h("button", {
            type: "button",
            class: `nbbx-btn${box.metadata.type === value ? " on" : ""}`,
            onClick: () => { update({ type: value }); renderForm(); }
        }, label);
        const isText = box.metadata.type === "text";
        const text = h("input", { type: "text", value: box.metadata.text, placeholder: "要出现在图上的字（原文照写）" });
        text.addEventListener("input", () => update({ text: text.value }));
        // 文字框的描述只写字的外观：写了“靠左、居中、竖排”这类位置词，模型容易把这些词也画到图上（位置和方向由框决定）
        const desc = h("textarea", {
            rows: isText ? 4 : 3,
            value: box.metadata.desc,
            placeholder: isText
                ? "写字的样子：颜色、字体、粗细，比如“深棕色毛笔字”。\n不要写靠左、居中、竖排：位置和方向看框，写了容易被画到图上。"
                : "这里画什么，比如“一杯冒着热气的拿铁，白色陶瓷杯”"
        });
        desc.addEventListener("input", () => update({ desc: desc.value }));
        // 字体预设：选一个把“字长什么样”填进描述；换别的会替换掉上一个，自己写的颜色等保留
        const font = h("select", { class: "nbbx-font", title: "选一种字体，自动写进描述" },
            h("option", { value: "" }, "不指定（自己写）"),
            FONT_PRESETS.map((group) => h("optgroup", { label: group.group },
                group.items.map(([label, phrase]) => h("option", { value: phrase }, label)))));
        font.value = currentFont(box.metadata.desc);
        font.addEventListener("change", () => {
            const next = applyFont(desc.value, font.value);
            desc.value = next;
            update({ desc: next });
        });
        const palette = box.metadata.palette;
        const colors = h("div", { class: "nbbx-row nbbx-colors" },
            palette.map((color, index) => {
                const input = h("input", { type: "color", value: /^#[0-9a-f]{6}$/i.test(color) ? color : "#ffffff", title: "点开换颜色" });
                input.addEventListener("input", () => update({ palette: palette.map((c, i) => (i === index ? input.value : c)) }));
                const remove = h("button", { type: "button", class: "nbbx-btn", title: "去掉这个颜色", onClick: () => { update({ palette: palette.filter((_, i) => i !== index) }); renderForm(); } }, "×");
                return h("span", { class: "nbbx-row" }, input, remove);
            }),
            palette.length < 5 ? h("button", { type: "button", class: "nbbx-btn", onClick: () => { update({ palette: [...palette, "#ffffff"] }); renderForm(); } }, "+ 加颜色") : null);
        const order = (step, label, title) => h("button", { type: "button", class: "nbbx-btn", title, onClick: () => {
            const moved = moveInList(boxes, selected, step);
            boxes = moved.boxes;
            selected = moved.index;
            refresh();
        } }, label);
        form.replaceChildren(...[
            h("div", { class: "nbbx-row" }, "类型：", kind("obj", "物体"), kind("text", "文字")),
            box.metadata.type === "text" ? h("label", {}, "文本", text) : null,
            isText ? h("div", { class: "nbbx-row" }, "字体：", font) : null,
            h("label", {}, isText ? "描述（只写字的样子）" : "描述", desc),
            h("label", {}, "调色板（最多 5 个颜色）", colors),
            h("div", { class: "nbbx-row" },
                order(-1, "↑ 往后放", "在列表里往上：叠放时在更后面（背景先画）"),
                order(1, "↓ 往前放", "在列表里往下：叠放时在更前面"),
                h("button", { type: "button", class: "nbbx-btn", onClick: () => { boxes.splice(selected, 1); selected = Math.min(selected, boxes.length - 1); refresh(); } }, "删除这个框"))
        ].filter(Boolean));
    };
    const refresh = () => {
        draw();
        renderList();
        renderForm();
        gridButton.classList.toggle("on", useGrid);
    };

    const gridButton = h("button", { type: "button", class: "nbbx-btn", title: "画框和拖动时对齐到网格", onClick: () => { useGrid = !useGrid; refresh(); } }, "网格");
    let saved = false;
    const dialog = h("dialog", { id: DIALOG_ID });
    const close = () => dialog.close();
    dialog.append(h("div", { class: "nbbx-wrap" },
        h("div", { class: "nbbx-bar" },
            h("b", {}, `编辑边界框（${canvasW} × ${canvasH}）`),
            gridButton,
            h("button", { type: "button", class: "nbbx-btn", onClick: () => { boxes = []; selected = -1; refresh(); } }, "全部清除")),
        h("div", { class: "nbbx-main" },
            h("div", { class: "nbbx-stage" }, canvas,
                h("div", { class: "nbbx-tip" }, "空白处按住拖动 = 画新框；拖框 = 移动；拖四个角 = 改大小；选中后按 Delete 删除。实线框是物体，虚线框是文字。")),
            h("div", { class: "nbbx-side" },
                h("div", { class: "nbbx-tip" }, "列表越靠上越在后面：先放背景，最后放前景。"),
                list, form)),
        h("div", { class: "nbbx-foot" },
            h("button", { type: "button", class: "nbbx-btn", onClick: close }, "取消"),
            h("button", { type: "button", class: "nbbx-btn primary", onClick: () => {
                withUndo(() => {
                    if (widget) {
                        widget.value = boxes;
                        widget.callback?.(boxes);
                    }
                });
                saved = true;
                close();
            } }, "确定"))));
    dialog.addEventListener("keydown", (event) => {
        const typing = /^(INPUT|TEXTAREA)$/.test(event.target?.tagName || "");
        if (!typing && (event.key === "Delete" || event.key === "Backspace") && selected >= 0) {
            event.preventDefault();
            boxes.splice(selected, 1);
            selected = Math.min(selected, boxes.length - 1);
            refresh();
        }
    });
    dialog.addEventListener("close", () => {
        dialog.remove();
        node.setDirtyCanvas?.(true, true);
        resolve(saved);
    }, { once: true });
    document.body.append(dialog);
    dialog.showModal();
    refresh();
});

// ---------- 节点里的预览（经典模式） ----------

// 预览用的背景图：读好了就返回，没读好就开始读、读完重画
const previewImages = new Map();
const previewImage = (url, node) => {
    const cached = previewImages.get(url);
    if (cached) return cached.naturalWidth ? cached : null;
    const image = new Image();
    image.onload = () => node.setDirtyCanvas?.(true, true);
    image.src = url;
    previewImages.set(url, image);
    return null;
};

// 和官方一样：一接上（或换了）背景图就按图的尺寸改宽高，不用等运行；同一张图只改一次，之后你手动改的宽高不会被抢回去
const syncBackground = (node) => {
    const url = backgroundUrl(node);
    const image = url ? previewImage(url, node) : null;
    if (image && node.astralBgUrlApplied !== url) {
        node.astralBgUrlApplied = url;
        applyDimensions(node, image.naturalWidth, image.naturalHeight);
    }
    return image;
};

const drawPreview = (node, widget, ctx, options = {}) => {
    const width = options.width ?? node.size[0];
    const margin = 15;
    const top = widget.y ?? 0;
    // 背景同步单独兜底：它出错只停掉这一项，预览和编辑照常
    const background = runGuarded(BG_FEATURE, () => syncBackground(node), () => null);
    const [canvasW, canvasH] = dims(node);
    // 正在节点里拖的时候画拖动中的样子
    const boxes = normalizeBoxes(node.astralBboxDraft || widget.value, canvasW, canvasH);
    // 预览区撑满节点剩下的高度（节点拉大，预览跟着变大）
    const height = Math.max(PREVIEW_HEIGHT, widget.computedHeight || 0);
    const area = fitView(canvasW, canvasH, width - margin * 2, height - 34);
    const left = (width - area.width) / 2;
    // 记下图在节点里的位置，鼠标按下时换算用
    node.astralBboxView = { left, top: top + 4, width: area.width, height: area.height, scale: area.scale, canvasW, canvasH };
    const selected = boxes[node.astralBboxSelected] ? node.astralBboxSelected : -1;
    ctx.save();
    ctx.fillStyle = "rgba(0, 0, 0, 0.35)";
    ctx.fillRect(left, top + 4, area.width, area.height);
    if (background) {
        ctx.globalAlpha = 0.85;
        ctx.drawImage(background, left, top + 4, area.width, area.height);
        ctx.globalAlpha = 1;
    }
    ctx.strokeStyle = "rgba(255, 255, 255, 0.25)";
    ctx.strokeRect(left + 0.5, top + 4.5, area.width - 1, area.height - 1);
    ctx.save();
    ctx.beginPath();
    ctx.rect(left, top + 4, area.width, area.height);
    ctx.clip();
    boxes.forEach((box, index) => {
        const color = boxColor(box, index);
        const [x, y, w, bh] = [left + box.x * area.scale, top + 4 + box.y * area.scale, box.width * area.scale, box.height * area.scale];
        ctx.fillStyle = `${color}40`;
        ctx.strokeStyle = color;
        ctx.lineWidth = index === selected ? 2.5 : 1.5;
        ctx.fillRect(x, y, w, bh);
        ctx.setLineDash?.(box.metadata.type === "text" ? [4, 3] : []);
        ctx.strokeRect(x, y, w, bh);
        ctx.setLineDash?.([]);
        // 左上角编号 + 内容第一行
        const name = String((box.metadata.type === "text" ? box.metadata.text || box.metadata.desc : box.metadata.desc) || "").trim();
        ctx.font = "11px \"Microsoft YaHei\", sans-serif";
        ctx.textBaseline = "top";
        ctx.textAlign = "left";
        const tag = `${index + 1}`;
        const tagW = ctx.measureText(tag).width + 8;
        ctx.fillStyle = color;
        ctx.fillRect(x, y, tagW, 15);
        ctx.fillStyle = "#111";
        ctx.fillText(tag, x + 4, y + 2);
        if (name && w > tagW + 20) {
            const [line] = wrapText(name, w - tagW - 10, (text) => ctx.measureText(text).width, 1);
            ctx.fillStyle = "#f2f2f2";
            ctx.shadowColor = "rgba(0, 0, 0, 0.9)";
            ctx.shadowBlur = 3;
            ctx.fillText(line, x + tagW + 4, y + 2);
            ctx.shadowBlur = 0;
        }
        if (index === selected) {
            ctx.fillStyle = "#fff";
            for (const [cx, cy] of [[x, y], [x + w, y], [x, y + bh], [x + w, y + bh]]) ctx.fillRect(cx - 3.5, cy - 3.5, 7, 7);
            const del = deleteSpot(node.astralBboxView, box);
            if (del) {
                ctx.beginPath();
                ctx.arc(del[0], del[1], DELETE_RADIUS, 0, Math.PI * 2);
                ctx.fillStyle = "rgba(220, 60, 60, 0.95)";
                ctx.fill();
                ctx.strokeStyle = "#fff";
                ctx.lineWidth = 1.6;
                ctx.beginPath();
                ctx.moveTo(del[0] - 3.5, del[1] - 3.5);
                ctx.lineTo(del[0] + 3.5, del[1] + 3.5);
                ctx.moveTo(del[0] + 3.5, del[1] - 3.5);
                ctx.lineTo(del[0] - 3.5, del[1] + 3.5);
                ctx.stroke();
            }
        }
    });
    if (node.astralBboxNew) {
        const b = node.astralBboxNew;
        ctx.strokeStyle = "#fff";
        ctx.lineWidth = 1.5;
        ctx.setLineDash?.([4, 4]);
        ctx.strokeRect(left + b.x * area.scale, top + 4 + b.y * area.scale, b.width * area.scale, b.height * area.scale);
        ctx.setLineDash?.([]);
    }
    ctx.restore();
    ctx.fillStyle = "#ddd";
    ctx.font = "12px \"Microsoft YaHei\", sans-serif";
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillText(boxes.length ? `拖动画框、改框，双击框写文字 · 点这一行开大窗口（${boxes.length} 个框）` : "在图上按住拖动就能画框 · 点这一行开大窗口", width / 2, top + area.height + 19);
    ctx.restore();
};

// ---------- 直接在节点里画框、挪框、拉角、删框 ----------

const DELETE_RADIUS = 7;
// 选中框的删除钮：放在框里靠右上角，框太小就不放（大窗口里也能删）
const deleteSpot = (view, box) => {
    if (!view) return null;
    const w = box.width * view.scale;
    const bh = box.height * view.scale;
    if (w < 34 || bh < 34) return null;
    return [view.left + (box.x + box.width) * view.scale - 12, view.top + box.y * view.scale + 12];
};

const commitBoxes = (node, boxes) => {
    withUndo(() => setWidget(widgetOf(node, WIDGET), boxes));
    node.setDirtyCanvas?.(true, true);
};

const redraw = (node) => node.setDirtyCanvas?.(true, false);

export const onPreviewPointerDown = (node, widget, pointer, canvas) => {
    const view = node.astralBboxView;
    const down = pointer?.eDown;
    if (!view || !down) return false;
    const localOf = (event) => [event.canvasX - node.pos[0], event.canvasY - node.pos[1]];
    const local = localOf(down);
    const inside = local[0] >= view.left && local[0] <= view.left + view.width && local[1] >= view.top && local[1] <= view.top + view.height;
    // 图下面那一行：打开大窗口
    if (!inside) {
        pointer.onClick = () => void openBboxEditor(node, { select: node.astralBboxSelected });
        return true;
    }
    const { canvasW, canvasH } = view;
    const toImage = (point) => [(point[0] - view.left) / view.scale, (point[1] - view.top) / view.scale];
    const point = toImage(local);
    const pointAt = (event) => toImage(localOf(event));
    const boxes = normalizeBoxes(widget.value, canvasW, canvasH);
    const current = boxes[node.astralBboxSelected] ? node.astralBboxSelected : -1;
    pointer.finally = () => {
        node.astralBboxDraft = null;
        node.astralBboxNew = null;
        redraw(node);
    };
    // 点选中框上的红色 ×：删掉这个框
    const del = current >= 0 ? deleteSpot(view, boxes[current]) : null;
    if (del && Math.hypot(local[0] - del[0], local[1] - del[1]) <= DELETE_RADIUS + 2) {
        pointer.onClick = () => {
            node.astralBboxSelected = -1;
            commitBoxes(node, boxes.filter((_, index) => index !== current));
        };
        return true;
    }
    const zoom = canvas?.ds?.scale || 1;
    let hit = hitTest(boxes, point, HANDLE / (view.scale * zoom));
    const hits = hitAll(boxes, point);
    // 已经选中的框在鼠标下面时优先拖它（叠在一起时不会抢成上面那个）
    if (hit?.mode === "move" && hits.includes(current)) hit = { index: current, mode: "move" };
    if (hit) {
        node.astralBboxSelected = hit.index;
        const original = { ...boxes[hit.index] };
        pointer.onDrag = (event) => {
            const now = pointAt(event);
            const next = [...boxes];
            next[hit.index] = dragBox(original, hit.mode, [now[0] - point[0], now[1] - point[1]], canvasW, canvasH);
            node.astralBboxDraft = next;
            redraw(node);
        };
        pointer.onDragEnd = () => {
            const draft = node.astralBboxDraft;
            node.astralBboxDraft = null;
            if (draft) commitBoxes(node, draft);
        };
        // 没拖动、在叠着的框上又点一下：换到下面那个
        pointer.onClick = () => {
            if (hits.length > 1 && hits.includes(current)) node.astralBboxSelected = nextOverlapped(hits, current);
            redraw(node);
        };
        pointer.onDoubleClick = () => void openBboxEditor(node, { select: hit.index });
    } else {
        // 空白处：从按下的那一点开始拉出新框
        pointer.onDrag = (event) => {
            node.astralBboxNew = boxFromDrag(point, pointAt(event), canvasW, canvasH);
            redraw(node);
        };
        pointer.onDragEnd = () => {
            const box = node.astralBboxNew;
            node.astralBboxNew = null;
            if (!box) return;
            node.astralBboxSelected = boxes.length;
            commitBoxes(node, [...boxes, box]);
        };
        pointer.onClick = () => {
            node.astralBboxSelected = -1;
            redraw(node);
        };
        pointer.onDoubleClick = () => void openBboxEditor(node);
    }
    redraw(node);
    return true;
};

const enhance = (node) => {
    if (!isBboxNode(node) || node.astralBboxReady) return;
    const widget = widgetOf(node, WIDGET);
    if (!widget || typeof widget.drawWidget !== "function") return;
    node.astralBboxReady = true;
    const originalDraw = widget.drawWidget;
    const originalClick = widget.onClick;
    widget.drawWidget = function (ctx, options) {
        return runGuarded(FEATURE, () => drawPreview(node, this, ctx, options), () => originalDraw.call(this, ctx, options));
    };
    // 在节点里直接画（返回 true 表示这次按下归我们处理，不会拖动节点）
    widget.onPointerDown = function (pointer, target, canvas) {
        return runGuarded(FEATURE, () => onPreviewPointerDown(node, this, pointer, canvas), () => false);
    };
    widget.onClick = function (event) {
        const opened = runGuarded(FEATURE, () => {
            void openBboxEditor(node);
            return true;
        }, () => false);
        return opened ? undefined : originalClick?.call(this, event);
    };
    // 和 ComfyUI 自带的图片预览一样：给个最小高度，节点剩下的空间都分给它（不写死高度，否则节点下面空一大块）
    widget.computeSize = undefined;
    widget.computeLayoutSize = () => ({ minHeight: PREVIEW_HEIGHT, minWidth: 1 });
    widget.computedHeight = Math.max(PREVIEW_HEIGHT, widget.computedHeight || 0);
    // 节点太矮时撑开一点，让预览放得下
    const minHeight = (node.computeSize?.()[1] ?? 0);
    if (node.size[1] < minHeight) node.setSize?.([node.size[0], minHeight]);
};

app.registerExtension({
    name: "Astral.BoundingBoxEditor",
    nodeCreated(node) {
        runGuarded(FEATURE, () => enhance(node));
    },
    loadedGraphNode(node) {
        runGuarded(FEATURE, () => enhance(node));
    },
    setup() {
        api.addEventListener?.("executed", (event) => runGuarded(FEATURE, () => {
            const detail = event?.detail;
            const id = detail?.node ?? detail?.display_node;
            const output = detail?.output;
            if (!output) return;
            const node = app.graph?.getNodeById?.(Number(id)) ?? app.graph?.getNodeById?.(id);
            if (output.background_images) {
                rememberBackground(id, output);
                const url = backgrounds.get(String(id));
                if (node && isBboxNode(node) && url) {
                    void loadImage(url).then((image) => runGuarded(FEATURE, () => applyDimensions(node, image.naturalWidth, image.naturalHeight))).catch(() => {});
                }
            }
            if (node && isBboxNode(node) && Array.isArray(output.input_bboxes)) applyIncoming(node, output.input_bboxes);
        }));
    }
});
