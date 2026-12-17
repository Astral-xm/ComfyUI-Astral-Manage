// Astral 边界框编辑器（给 ComfyUI 官方“创建边界框”节点在经典画布下用）的计算部分：不碰页面，方便单独测试。
// 框的格式和官方一样：{ x, y, width, height（都是像素，以节点上的宽高为准）, metadata: { type: "obj" | "text", text, desc, palette: [颜色] } }

export const MIN_BOX = 8;
export const HANDLE = 8;
export const BOX_COLORS = ["#4f9cff", "#ff8a3d", "#3fcf8e", "#e05ad1", "#f2c94c", "#56ccf2", "#eb5757", "#9b8cff"];

const clamp = (value, min, max) => Math.min(max, Math.max(min, value));

export const newBox = (x, y, width, height) => ({ x, y, width, height, metadata: { type: "obj", text: "", desc: "", palette: [] } });

// 官方节点里存的东西拿出来时整理一遍：缺的补上、数字取整、越界的拉回画布里
export const normalizeBoxes = (value, canvasW, canvasH) => (Array.isArray(value) ? value : [])
    .filter((box) => box && Number.isFinite(Number(box.x)) && Number.isFinite(Number(box.y)))
    .map((box) => {
        const width = clamp(Math.round(Number(box.width) || 0), 1, canvasW);
        const height = clamp(Math.round(Number(box.height) || 0), 1, canvasH);
        const meta = box.metadata || {};
        return {
            x: clamp(Math.round(Number(box.x)), 0, canvasW - width),
            y: clamp(Math.round(Number(box.y)), 0, canvasH - height),
            width,
            height,
            metadata: {
                type: meta.type === "text" ? "text" : "obj",
                text: String(meta.text ?? ""),
                desc: String(meta.desc ?? ""),
                palette: (Array.isArray(meta.palette) ? meta.palette : []).map(String).slice(0, 5)
            }
        };
    });

export const snap = (value, grid) => (grid > 0 ? Math.round(value / grid) * grid : value);

// 两个点拉出来的框（往哪个方向拖都行），限制在画布里；太小返回 null
export const boxFromDrag = (start, end, canvasW, canvasH, grid = 0) => {
    const x1 = clamp(snap(Math.min(start[0], end[0]), grid), 0, canvasW);
    const y1 = clamp(snap(Math.min(start[1], end[1]), grid), 0, canvasH);
    const x2 = clamp(snap(Math.max(start[0], end[0]), grid), 0, canvasW);
    const y2 = clamp(snap(Math.max(start[1], end[1]), grid), 0, canvasH);
    if (x2 - x1 < MIN_BOX || y2 - y1 < MIN_BOX) return null;
    return newBox(Math.round(x1), Math.round(y1), Math.round(x2 - x1), Math.round(y2 - y1));
};

// 鼠标点在哪：某个框的哪个角（缩放）或者框里面（移动）；后画的在上面，倒着找。tolerance 是画布像素
export const hitTest = (boxes, point, tolerance = HANDLE) => {
    const [px, py] = point;
    for (let index = boxes.length - 1; index >= 0; index -= 1) {
        const { x, y, width, height } = boxes[index];
        const corners = { nw: [x, y], ne: [x + width, y], sw: [x, y + height], se: [x + width, y + height] };
        for (const [corner, [cx, cy]] of Object.entries(corners)) {
            if (Math.abs(px - cx) <= tolerance && Math.abs(py - cy) <= tolerance) return { index, mode: corner };
        }
        if (px >= x && px <= x + width && py >= y && py <= y + height) return { index, mode: "move" };
    }
    return null;
};

// 拖动：move 整体挪；nw / ne / sw / se 拖那个角。original 是按下鼠标时框的样子，delta 是鼠标挪了多少
export const dragBox = (original, mode, delta, canvasW, canvasH, grid = 0) => {
    const [dx, dy] = delta;
    if (mode === "move") {
        const x = clamp(snap(original.x + dx, grid), 0, canvasW - original.width);
        const y = clamp(snap(original.y + dy, grid), 0, canvasH - original.height);
        return { ...original, x: Math.round(x), y: Math.round(y) };
    }
    let left = original.x;
    let top = original.y;
    let right = original.x + original.width;
    let bottom = original.y + original.height;
    if (mode.includes("w")) left = clamp(snap(left + dx, grid), 0, right - MIN_BOX);
    if (mode.includes("e")) right = clamp(snap(right + dx, grid), left + MIN_BOX, canvasW);
    if (mode.includes("n")) top = clamp(snap(top + dy, grid), 0, bottom - MIN_BOX);
    if (mode.includes("s")) bottom = clamp(snap(bottom + dy, grid), top + MIN_BOX, canvasH);
    return { ...original, x: Math.round(left), y: Math.round(top), width: Math.round(right - left), height: Math.round(bottom - top) };
};

// 列表顺序就是叠放顺序：越靠前越在后面（官方说先画背景、最后画前景）
export const moveInList = (boxes, index, step) => {
    const target = index + step;
    if (target < 0 || target >= boxes.length) return { boxes, index };
    const next = [...boxes];
    [next[index], next[target]] = [next[target], next[index]];
    return { boxes: next, index: target };
};

// 编辑窗口里画布的大小：按节点的宽高比例，塞进 maxW × maxH 里
export const fitView = (canvasW, canvasH, maxW, maxH) => {
    const scale = Math.min(maxW / canvasW, maxH / canvasH);
    return { width: Math.round(canvasW * scale), height: Math.round(canvasH * scale), scale };
};

export const boxColor = (box, index) => box.metadata?.palette?.[0] || BOX_COLORS[index % BOX_COLORS.length];

// 框在列表里显示的名字
export const boxLabel = (box, index) => {
    const kind = box.metadata?.type === "text" ? "文字" : "物体";
    const name = (box.metadata?.text || box.metadata?.desc || "").trim();
    return `${index + 1}. ${kind}${name ? `：${name.length > 14 ? `${name.slice(0, 14)}…` : name}` : ""}`;
};

// 点中的所有框（从上往下），几个框叠在一起时用来轮流选
export const hitAll = (boxes, point) => {
    const [px, py] = point;
    const hits = [];
    for (let index = boxes.length - 1; index >= 0; index -= 1) {
        const { x, y, width, height } = boxes[index];
        if (px >= x && px <= x + width && py >= y && py <= y + height) hits.push(index);
    }
    return hits;
};

// 叠在一起时再点一下：换到当前选中的下面那个；当前没选中这里的框就选最上面的
export const nextOverlapped = (hits, current) => {
    if (!hits.length) return -1;
    const at = hits.indexOf(current);
    return at < 0 ? hits[0] : hits[(at + 1) % hits.length];
};

// 和官方一样：背景图的宽高按 16 取整（至少 16）
export const DIM_STEP = 16;
export const snapDimension = (value) => Math.max(DIM_STEP, Math.round(Number(value) / DIM_STEP) * DIM_STEP);

const sameBoxes = (a, b) => JSON.stringify(a) === JSON.stringify(b);

// 和官方 2.0 编辑器一样处理接在“bboxes”上的上游框：
// 上游这次给的和“上次载入的”（last_incoming）不一样 → 画布换成上游的框，并记下这批已载入；一样 → 保持你改过的。
// 刚打开（initial）时如果你已经画过框、还没记过载入，只记下不覆盖。
// 返回 { editor, last } 表示要写回的新值；不用改返回 null
export const syncIncoming = (incoming, lastIncoming, editorState, initial = false) => {
    if (!Array.isArray(incoming) || !incoming.length) return null;
    const last = Array.isArray(lastIncoming) ? lastIncoming : [];
    if (sameBoxes(incoming, last)) return null;
    if (initial) return !last.length && Array.isArray(editorState) && editorState.length ? { editor: null, last: incoming } : null;
    return { editor: incoming, last: incoming };
};

// 框里的字按宽度折行（measure(text) 返回宽度），最多 maxLines 行，放不下的最后一行加省略号
export const wrapText = (text, width, measure, maxLines = 4) => {
    const lines = [];
    for (const paragraph of String(text ?? "").split("\n")) {
        let line = "";
        for (const char of paragraph) {
            if (line && measure(line + char) > width) {
                lines.push(line);
                line = char;
            } else {
                line += char;
            }
        }
        lines.push(line);
    }
    if (lines.length > maxLines) {
        const kept = lines.slice(0, maxLines);
        kept[maxLines - 1] = `${kept[maxLines - 1].slice(0, -1)}…`;
        return kept;
    }
    return lines.filter((line, index) => line || index < lines.length - 1);
};

// 文字框的字体预设：选一个就把这句“字长什么样”填进描述（只写外观，不写位置）。
// 模型没有真的字体文件可选，靠这些描述去画，所以写看得见的：笔画、质感。
// 不写“潇洒、古朴、可爱”这类气质词：实测书法字会配印章，模型把“潇洒”刻进了印章里。
export const FONT_PRESETS = [
    { group: "常用中文", items: [
        ["粗黑体", "粗黑体，笔画粗壮均匀"],
        ["细黑体", "纤细的黑体，笔画细而均匀"],
        ["宋体", "经典宋体，横细竖粗，带小衬线"],
        ["粗宋标题", "粗宋体标题字，衬线明显"],
        ["圆体", "圆体字，笔画末端圆润"],
        ["楷体", "端正的楷体，笔画清楚，像印刷楷书"],
        ["仿宋", "仿宋体，字形清秀细长"],
        ["综艺粗体", "综艺体，字形方正厚重，笔画极粗"]
    ] },
    { group: "书法", items: [
        ["毛笔行书", "毛笔行书，笔画连贯，带飞白"],
        ["狂草", "狂草书法，笔画连绵，墨色浓淡变化"],
        ["隶书", "隶书，字形扁宽，蚕头燕尾"],
        ["篆书", "篆书，线条圆转均匀"],
        ["魏碑", "魏碑体，笔画方折，棱角分明"],
        ["瘦金体", "瘦金体，笔画瘦挺锋利，转折处带顿点"],
        ["国潮大字", "国潮风毛笔大字，笔画粗重，墨迹飞溅"]
    ] },
    { group: "手写和可爱", items: [
        ["手写体", "自然的钢笔手写字，笔画粗细不一"],
        ["卡通字", "卡通字体，胖乎乎的圆润造型"],
        ["粉笔字", "黑板粉笔字，有粉笔颗粒和擦痕质感"],
        ["马克笔", "马克笔手写字，笔触粗，笔画交叠处颜色更深"],
        ["蜡笔童趣", "儿童蜡笔字，笔画歪歪扭扭，有蜡笔纹理"],
        ["涂鸦", "街头喷漆涂鸦字，夸张变形，边缘有喷溅"]
    ] },
    { group: "艺术特效", items: [
        ["霓虹灯", "霓虹灯管字，发出明亮的光，外圈有光晕"],
        ["3D 立体", "3D 立体字，有厚度、侧面和投影"],
        ["粗描边", "字外圈有粗描边"],
        ["渐变", "渐变色字，颜色从上到下过渡"],
        ["像素", "像素风点阵字，方块颗粒清晰"],
        ["科技感", "科技感字体，棱角锐利，带切割线条"],
        ["故障风", "故障艺术字，红蓝错位重影，有扫描线"],
        ["复古招牌", "复古招牌字，带立体阴影，略有做旧"],
        ["火焰", "火焰字，笔画边缘燃烧着火苗"],
        ["冰霜", "冰霜字，透明冰晶质感，表面结霜"]
    ] },
    { group: "材质", items: [
        ["金属", "金属质感立体字，有高光和反射"],
        ["鎏金", "鎏金字，金箔表面，带浮雕感"],
        ["烫金", "烫金字，金色光泽，压印在纸面上"],
        ["木刻", "木刻雕字，有木纹和刻痕"],
        ["石刻", "石碑刻字，笔画凹陷，有风化痕迹"],
        ["印章", "红色印章篆刻字，方形印框，印泥质感"],
        ["刺绣", "刺绣字，丝线纹理清晰"],
        ["气球", "充气气球字，表面光滑反光"],
        ["奶油", "奶油裱花字，像蛋糕上的奶油"],
        ["玻璃", "透明玻璃字，有折射和高光"]
    ] },
    { group: "英文", items: [
        ["无衬线", "无衬线英文字体，笔画粗细一致"],
        ["衬线", "衬线英文字体，笔画有粗细对比"],
        ["花体", "英文花体手写，字母连笔"],
        ["哥特", "哥特式黑体字母，笔画尖角密集"],
        ["打字机", "打字机等宽字体，有轻微墨迹"],
        ["复古美式", "复古美式海报字，粗壮带阴影"]
    ] }
];

const fontPhrases = () => FONT_PRESETS.flatMap((group) => group.items.map(([, phrase]) => phrase));

// 描述里现在用的是哪个预设（没有就返回空）
export const currentFont = (desc) => fontPhrases().find((phrase) => String(desc ?? "").includes(phrase)) || "";

// 换字体：去掉旧的预设那句，把新的放在最前面，你自己写的其他内容（颜色等）保留；phrase 为空就只去掉
export const applyFont = (desc, phrase) => {
    let rest = String(desc ?? "");
    for (const old of fontPhrases()) rest = rest.split(old).join("");
    rest = rest.replace(/^[，,、\s]+|[，,、\s]+$/g, "").replace(/[，,]\s*[，,]/g, "，");
    if (!phrase) return rest;
    return rest ? `${phrase}，${rest}` : phrase;
};
