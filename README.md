# ComfyUI-Astral-Manage

## 使用教程

- （B 站）：https://space.bilibili.com/176339505
- （YouTube）：https://www.youtube.com/@Astral%E6%98%9F%E8%8A%92

作者：**Astral星芒** · 许可证：**AGPL-3.0** · 原作者署名保留在本 README 与 `NOTICE.md` 中

ComfyUI 节点合集（精简版），包含 `Multi-LoRA Loader`、`String Mode Selector`、`SetGroup` / `GetGroup`、`System Prompt`、`Prompt Processor`、`Prompt Skill Loader`。本版本只保留节点本体，不含侧边栏资产管理器、直角曲线连线样式与快捷键扩展。

自 v0.11.0 起，原 `ComfyUI-Astral-Image`（Image 节点 2 个）与 `ComfyUI-MiniMax-ContextIR`（MiniMax H3 节点 8 个）已并入本包，`main` 与 `lite` 两个分支均包含 Image 与 MiniMax 的全部功能。

## 功能一览

| 模块 | 节点分类 | 功能 |
| --- | --- | --- |
| `Multi-LoRA Loader` | `⭐ Astral/Manage` | 多 LoRA 堆叠加载，每个 LoRA 最多附带 6 个触发词 |
| `String Mode Selector` | `⭐ Astral/Manage` | 单选模式提示词并输出字符串 |
| `SetGroup` / `GetGroup` | `⭐ Astral/Manage` | 用分组保存和读取中间值 |
| `System Prompt` | `⭐ Astral/LLM` | 将已保存的系统提示词模板放到画布并输出 `STRING` |
| `Prompt Processor` | `⭐ Astral/LLM` | 节点内配置 API / 本地 GGUF 的可折叠提示词对话节点 |
| `Prompt Skill Loader` | `⭐ Astral/LLM` | 从节点包或本机文件加载 Skill，供 `Prompt Processor` 使用 |
| 边界框编辑器 | 官方“创建边界框”节点 | 在经典画布中预览、拖画边界框，或打开大窗口编辑类型、文字、字体预设与调色板 |
| `Load Image & Edit` | `⭐ Astral/Image` | 图片加载、裁剪、旋转、缩放与遮罩编辑（并入自 ComfyUI-Astral-Image） |
| `Resolution Select Latent` | `⭐ Astral/Image` | 按宽高比/百万像素计算尺寸并创建空 Latent（并入自 ComfyUI-Astral-Image） |
| `MiniMax H3` 全家桶（8 节点） | `⭐ Astral/Video` | `MiniMaxH3UnifiedToVideo`、`MiniMaxH3AudioSelect`、`MiniMaxH3ContextIR`、`MiniMaxH3MultimodalChat`、`MiniMaxH3MediaLoaderFantastic`、`MiniMaxH3ReferenceSplitter`、`MiniMaxH3TiledSampler`、`MiniMaxH3SigmaRefiner`（并入自 ComfyUI-MiniMax-ContextIR） |

## 安装

### 通过 ComfyUI-Manager（推荐）

在 ComfyUI-Manager 中搜索 **ComfyUI-Astral-Manage**，即可安装或更新。

本包已提供 Comfy Registry 标准元数据。发布到 Comfy Registry 后，ComfyUI-Manager 会检测新版本并提供更新；在此之前可使用下方的 Git URL 安装。

### 通过 Git URL 安装

在 ComfyUI-Manager 中选择“通过 Git URL 安装”，填入：

```text
https://github.com/Astral-xm/ComfyUI-Astral-Manage
```

### 手动安装

将仓库克隆或解压到：

```text
ComfyUI/custom_nodes/ComfyUI-Astral-Manage
```

重启 ComfyUI。`Multi-LoRA Loader` 的部分交互复用了已安装的 `rgthree-comfy` 的对话框和菜单样式。

## 依赖

默认功能不额外安装 pip 包，使用的都是 ComfyUI 自带组件：

| 依赖 | 用途 |
| --- | --- |
| `Pillow` | 图片读取、缩略图与遮罩处理 |
| `aiohttp` | 节点使用的 HTTP 路由（LoRA 信息、模型列表） |
| `requests` | C站 / Hugging Face / 魔搭社区查询 |
| `torch`、`numpy` | 节点运行时 |

仓库根目录的 `requirements.txt` 只包含说明和可选依赖，不会安装额外包。

可选依赖：

- `llama-cpp-python`：本地 GGUF 对话，安装方式见下节。
- `ffmpeg`：聊天附件视频抽帧，需要位于系统 `PATH`。
- `rgthree-comfy`：`Multi-LoRA Loader` 的对话框与菜单样式；未安装时节点仍可正常使用。
- `av>=12.0.0`：MiniMax H3 的 `Media Loader` 用 PyAV 解码视频/音频；ComfyUI 本体已提供 `av>=17.1.0`，系统 `ffmpeg` / `ffprobe` 同样可作为回退。
- `torchaudio`：随 ComfyUI 的 torch 环境安装，用于 MiniMax H3 `Unified to Video` / 音频锁定的重采样。

### 本地 GGUF 对话

本地 LLM 模式需要 `llama-cpp-python`，并把主模型放在 ComfyUI 的 `models/LLM` 目录中。建议按当前 Python、CUDA 和平台安装对应的预编译轮子，而不是在普通 `pip install` 中强制编译：

```powershell
python -m pip install llama-cpp-python
```

也可以使用项目可选依赖：

```powershell
python -m pip install -e ".[local-llm]"
```

若使用 GPU，请优先使用与当前 CUDA 环境匹配的 `llama-cpp-python` 预编译包；首次加载较大的 GGUF 模型可能需要明显更长时间，并占用与模型、上下文长度和卸载层数相应的内存或显存。

## Multi-LoRA Loader

> 节点类型 ID 已从 `LoRA Stack Loader` 改为 `Multi-LoRA Loader`；旧工作流中的 `LoRA Stack Loader` 节点不会被自动迁移，需要重新添加并重新连线。

在 rgthree `Power Lora Loader` 的交互方式基础上，为每个 LoRA 增加最多 6 个触发词，并在加载 LoRA 的同时输出勾选的触发词。

### 输入与输出

- 可选输入：`MODEL`、`CLIP`
- 输出：`MODEL`、`CLIP`、`STRING`

触发词按 LoRA 行顺序和编号顺序输出，只输出勾选项。不同触发词使用英文半角逗号分隔，不使用空格，并且最后一项后也保留一个逗号。

示例：

```text
masterpiece,cinematic,
```

没有勾选有效触发词时输出空字符串。

### 使用

1. 点击 `Add LoRA` 添加 LoRA 行，点击 LoRA 名称选择模型。
2. 点击强度数字输入，或使用左右箭头调整强度。
3. 点击强度右侧的 `+` 添加触发词，每个 LoRA 最多 6 个；触发词固定每行两个。
4. 点击触发词输入区域编辑文字，点击编号或复选框控制是否输出。
5. 右击 LoRA 行或触发词区域会显示与 rgthree 源节点一致的菜单。
6. 将 `STRING` 输出连接到需要字符串输入的节点。

LoRA 开关只控制模型加载；触发词是否输出由各自的勾选框控制。


Hugging Face 和魔搭的候选即使按名称或 Safetensors 元数据找到，只要文件哈希未确认，就不会自动把模型卡参数写入节点，避免把其他变体的推荐值误用到当前 LoRA。

Hugging Face 与魔搭的改名识别按以下顺序进行：

1. 使用本地文件 SHA256，在候选仓库的文件树中核对模型文件。
2. 读取 `.safetensors` 头部 `__metadata__` 中的标题、输出名等字段，并作为搜索别名。
3. 如果 C站已按 SHA256 精确命中，使用 C站的标准模型名引导 Hugging Face / 魔搭搜索。
4. 以上都未命中时，才回退到本地文件名候选。

## String Mode Selector

用一个单选开关选择当前要输出的模式提示词，不需要连接任何输入节点。

### 输入与输出

- 输入：无。
- 输出：一个 `STRING` 端口。

### 使用

1. 右击节点并选择“属性面板”。
2. 在属性面板的“模式数量（1–20）”中选择模式数量，最多 20 个。
3. 为每个模式填写“模式 N 标题”和“模式 N 提示词”。标题会显示在节点内部。
4. 点击节点中的模式行或其右侧开关，切换当前输出。每次只能启用一个模式，最后选择的模式生效。
5. 节点底部会显示当前输出对应的模式名称，`STRING` 输出内容为当前模式的完整提示词。

模式数量、全部标题、全部提示词和当前选中的模式都会随 ComfyUI 工作流一起保存。

## SetGroup / GetGroup

`SetGroup` / `GetGroup` 通过端口名称在复杂工作流中跨距离传递任意类型的值，不需要拉出很长的连线。

节点在画布上采用 ComfyUI 原生子图输入/输出节点的侧边线样式：`SetGroup` 使用左侧圆角竖线，`GetGroup` 使用右侧圆角竖线；不显示矩形节点框、标题栏或内部文本框。端口圆点、端口名和连线仍可正常操作；移动节点请拖动白色侧边线，节点内部的透明区域会落回画布。

端口排版采用 ComfyUI 子工作流的输入/输出样式：`SetGroup` 的名称位于圆点右侧，`GetGroup` 的名称位于圆点左侧；文字使用与原生插槽一致的 `12px Inter` 字体。

节点的侧边线颜色跟随 ComfyUI 分配给节点的颜色；在节点颜色菜单中修改颜色后，输入/输出侧边线会同步变色。

### SetGroup

- 每个 `SetGroup` 可以同时接入多个不同类型的命名字段，例如同一个节点同时接 `MODEL`、`CLIP`、`IMAGE` 或 `AUDIO`。
- 每接上一个输入后，末尾会自动增加一个 `*` 空输入，可继续连接其他接口；每个节点最多支持 32 个输入端口；断开连线后多余的未连接端口会自动合并，只保留末尾一个空输入；侧边线会随有效端口数量自动纵向收缩或伸展。
- 每个输入首次连接时自动继承上游输出的名称和数据类型，例如 `images` / `IMAGE`。
- 已连接输入圆点继承上游类型颜色，例如 `MODEL` 为蓝色、`CLIP` 为黄色、`IMAGE` 为绿色；未连接的空端口显示为单个灰色圆点，不显示 `+` 或端口名。
- 只有白色侧边线附近约 3px 的区域可以拖动整个节点，节点、端口和所有连线会一起移动；节点内部的透明区域不再形成大块隐形拖动热区。
- 单击端口名只会选中节点；按住端口名上下拖动可以重排端口顺序，端口名、圆点和连线端点会同步移动到新行。
- 双击端口名会打开 ComfyUI 画布原生的 `Slot name` / `OK` 输入条，可直接修改该端口的名称。
- 右键已连接的端口会显示 ComfyUI 子工作流风格的 `Disconnect Links`、`重命名接口`、`Remove Slot` 菜单；空圆点不打开端口菜单。
- 拖动 `SetGroup` / `GetGroup` 时不显示白色吸附边界框。
- `SetGroup` 只有命名输入端口，没有输出端口；`GetGroup` 按名称读取这些输入并生成自己的输出。
- `SetGroup` 默认宽度为 `80`。升级到当前版本后，旧工作流中保存的节点宽度会一次性缩为原来的一半（最低为 `80`），之后可继续手动调整。
- 右键节点并选择“重命名 SetGroup 端口”可分别修改各个通道名称；重名会自动编号，例如 `images_2`。
- 右键菜单还可让所有 `GetGroup` 刷新。

### GetGroup

- 右键节点并选择“编辑 GetGroup 端口名”，会打开画布原生的 `Slot name` / `OK` 输入条；可输入一个或多个 `SetGroup` 名称，例如 `image, alpha, seed`，并支持中英文逗号、分号和换行分隔。
- 每个名称会生成一个同名、同类型的输出，并自动解析到对应的 `SetGroup` 来源。
- 将某个输出连接到目标节点后，节点会自动增加下一个空输出；也可以直接从末尾的空输出圆点拖出连线，松开时会自动绑定最近的同类型 SetGroup 端口。
- 双击输出端口名会打开端口选择菜单，可选择当前已连接输入的所有 SetGroup 端口；已绑定的端口带 `✓`，已用于其他输出的端口会禁用。
- 右击输出端口名或圆点会显示“断开接线”“移除端口”“跳转到对应 SetGroup”；移除端口会先断开该输出的连线。
- 在同一输出上改选类型兼容的 SetGroup 端口时会保留原有目标连线。
- 右侧圆角竖线会随输出数量自动伸展并包住全部输出端口。
- 名称匹配不区分大小写，但输出会继承 `SetGroup` 中的真实拼写和类型。
- 最多生成 32 个输出；名称重复会自动合并。
- 同名 `SetGroup` 无法确定来源时不会静默接错；已有输出保存了 SetGroup 节点身份时会优先沿用该来源。
- `SetGroup` 新增、改名、删除或更换类型后，`GetGroup` 会自动刷新；输出顺序变化时会尽量恢复原有目标连线。
- 删除 `SetGroup` 时，对没有其他 `SetGroup` 提供同名端口的标签，会把该端口的上游来源直接连到对应 `GetGroup` 输出的下游目标，再移除这个单个输出标签；如果其他 `SetGroup` 仍有同名端口，各 `GetGroup` 会保留该输出标签并重新绑定来源。
- 删除 `GetGroup` 时，会把该节点各个输出的下游目标直接接到对应 `SetGroup` 端口的上游来源；如果还有其他 `GetGroup` 使用同名标签，对应 `SetGroup` 端口保留，否则移除这个被删 `GetGroup` 绑定的端口。多个同名 `SetGroup` 无法确定绑定时会保留原状，避免误删或接错。
- 上述直连恢复与标签清理随节点删除同步执行，可通过撤销/重做恢复；清空工作流或载入工作流时不会触发跨节点清理。
- 从节点输入口松开连线时，原生连线菜单会增加“获取设置节点组”；选择后会创建 `GetGroup`，优先匹配输入类型并接回目标端口。
- 从节点输出口松开连线时，原生连线菜单会增加“添加 设置节点组”；选择后会创建 `SetGroup` 并自动接上来源。
- SetGroup/GetGroup 节点在 ComfyUI 节点信息中归属 `ComfyUI-Astral-Manage`，不会显示为 `frontend_only`。
- 即使先创建空名称或暂未找到来源的 `GetGroup`、之后再创建同名 `SetGroup`，原有目标连线也会尽量保留。
- 旧版 `setGroupId` 和旧输出端口名称会在载入工作流时自动迁移为新的名称列表。
- 旧工作流中保存的 `name` / `ports` 文本框参数会继续保留并用于迁移，但不再显示在节点画布上。

## Prompt Processor

`Prompt Processor` 是多轮对话节点：API / 本地 GGUF 配置全部写在节点上，不读取全局配置。节点始终以对话方式工作，支持多会话与多轮历史。

### 面板结构

- **原生控件**（与 ComfyUI 其它节点一致）：`mode`（`api` / `local`）、`multi_turn`、`seed` 直接以普通控件行显示。
- **系统提示词**：使用 ComfyUI 原生多行文本控件，位于节点顶部、`mode`（服务）上方，独立于折叠区，始终可见。留空表示不附加；旧工作流连到原 `system_prompt` 端口的文本会在加载时自动迁入输入框并断开旧链接。
- 内部参数控件（`prompt_text`、`chat_history`、API / 本地 LLM 全部参数等）在节点定义中标记为 advanced + hidden，因此 ComfyUI 的节点搜索预览和右侧属性栏只显示系统提示词、`mode` / `multi_turn` / `seed` 等原生行，不再罗列内部参数；画布上仍由节点面板统一渲染。
- **API 配置**（可折叠）：最多 5 组 API 配置，每组包含名称、基础地址、API 密钥、模型；用下拉框切换当前启用组，选中组保存在 `api_active`。每组的“拉取模型”按钮会调用 `/models` 列出可用模型并填入候选列表。通用生成参数包括温度、Top P、最大输出 Token、携带历史轮数、频率/存在惩罚、响应格式、推理强度；随机种子统一使用节点上的原生随机种子控件（API 与本地模式共用）。密钥会随工作流明文保存，分享工作流前请先清空；密钥可以留空，供不需要鉴权的本地兼容接口使用。
- **本地 LLM 配置**（可折叠）：模型与 mmproj 下拉框（来自 `ComfyUI/models/LLM`）、`n_ctx`、`n_batch`、`n_ubatch`、最大生成长度、携带历史轮数、温度、Top P、Top K、Min P、重复/频率/存在惩罚、GPU 层数、CPU 线程、图片最大边、JPEG 质量、Context Checkpoints、Flash Attention、KV Cache K/V、推理强度、启用思考、mmap、清理显存。节点始终不输出思考内容。
- **对话**（可折叠）：左侧会话列表（新建/删除会话、切换会话，随工作流保存；双击会话可重命名，手动命名的标题不会被首条消息覆盖），右侧消息列表、输入框、发送/清空、状态行，布局参考 MiniMax H3 Multimodal Chat（不显示 API Key）。每条消息显示角色、时间，并提供“复制”“删除”。面板中开启“多轮对话”后输入框和发送按钮才可用；Skill 端口可选，未连接时只使用系统提示词与内置指令。
- 自定义面板里的每个参数都可以悬浮查看说明。
- 节点可纵向拉伸：多出来的高度主要分给对话消息区；系统提示词使用 ComfyUI 原生控件，高度固定；折叠或展开区域时下边线跟随内容变化，不会留下空白。
- 两个折叠区的开合状态、多轮历史与全部配置都随工作流保存；折叠后节点按内容收缩，不再保留大片空白。

### 输入端口与输出

- 端口位于输入端最上方，顺序为 `skill`（`QWEN_TE_SKILL`）、`user_prompt`（STRING）。
  - 系统提示词直接在节点顶部（`mode` / 服务上方）的输入框填写，留空表示不附加；旧工作流连到原 `system_prompt` 端口的文本会在加载时自动复制进输入框，并断开旧链接。
  - `skill` 接 `Qwen llama TE Skill加载器`（可从该插件 `skills` 目录选择 Skill，也可加载本机任意 `.md` / `.txt`），其正文与系统提示词一起放在消息最前面，之后才是用户提示词。
  - `user_prompt` 连接后覆盖对话面板中输入的消息；未连接时使用面板内容。
  - 加载器选“自动选择”时本节点不会自行匹配，请固定选择 Skill 或直接加载文件。
- 其余输入：`chat_history`（面板维护）、上述配置项，以及最多 9 张图片、3 个视频、3 个音频；媒体会作为附件随当前用户消息一起发送。
- 输出：`prompt`（从回复中清洗出的提示词，优先取代码块）、`reply`（模型原始回复）、`chat_history`（更新后的历史 JSON）、`report`（模式、启用配置组、Skill、历史轮数等摘要 JSON）。

### 行为

1. Skill 输入是可选的：未连接时只使用系统提示词与内置指令，连接后其正文会加入系统提示词。面板中需要开启“多轮对话”才能发送消息；作为工作流的一部分排队执行时，关闭“多轮对话”表示单次请求，不携带历史。API 模式携带的历史轮数由“携带历史轮数”控制，本地模式沿用本地配置里的轮数。
2. 更换 Skill（端口给出不同的 Skill 文件）会清空当前对话并重新开始。
3. 对话区“发送”会把本节点及其上游节点排队执行一次，回复到达后自动刷新消息列表。
4. API 模式使用当前启用组的基础地址、密钥和模型；本地模式使用节点内选择的 GGUF 与上述参数，参数覆盖仅作用于本次运行，不会写入磁盘配置。
5. 新拖入的节点使用推荐默认参数且 API 为空；复制节点或整个工作流会把已填写的 API / LLM 配置一并复制过去。
6. 节点被忽略（Bypass）或屏蔽（Mute）时，`prompt` 输出会把已连接的 `user_prompt` 直接传给下游，下游仍能拿到用户提示词；经 `SetGroup` / `GetGroup` 或 `Reroute` 转接的下游同样生效；`user_prompt` 上游来源节点本身被忽略时也会按 ComfyUI 忽略规则继续向上解析；未连接 `user_prompt` 时不替换。

## Prompt Skill Loader

`Prompt Skill Loader` 负责把 Skill 送进 `Prompt Processor`（也可接 Qwen llama TE 节点）：

- `skill` 下拉框只列出本插件 `skills/` 目录中的 Skill（默认该目录为空，放入 `my-skill/SKILL.cn.md` 或 `SKILL.md` 后即出现在下拉框）。其他位置的 Skill 请用节点上的“加载 Skill 文件”按钮选择。
- 节点下方按钮“加载 Skill 文件”可从本机任意位置读取 `.md` / `.txt`；“清除文件”会同时清掉临时文件与固定路径，回到下拉框选择。
- 输出类型为 `QWEN_TE_SKILL`，与 Qwen llama TE 的加载器完全兼容；Skill 正文会随输出同时提供，因此跨节点包使用时不依赖文件路径。
- 加载文件时会校验扩展名与 4 MB 上限；路径被固定后，节点状态显示“已固定：文件名”。

## 经典画布：创建边界框编辑器

ComfyUI 官方 `CreateBoundingBoxes`（创建边界框）节点的编辑器只在 Nodes 2.0 画布中提供，经典画布上只显示一行 `Bounding Boxes: 仅限 Node 2.0`。本包在经典画布下接管这个节点：

- 节点里的那一行会变成边界框预览；接了背景图会直接显示在预览里，并按背景图尺寸（16 的倍数）同步节点宽高与已有框。
- 在预览上按住拖动可画新框，拖动框可移动，拖四角可改大小，选中后可点红色 × 或按 Delete 删除；点击预览下方那行文字打开大窗口。
- 大窗口里可设置每个框的类型（物体 / 文字）、文本、描述、字体预设和最多 5 个调色板颜色，可调整叠放顺序、全部清除，并可开关网格吸附。
- 结果写回官方节点的 `editor_state`，格式与 Nodes 2.0 编辑器完全一致；`bboxes` 上游输入、`last_incoming` 同步和背景尺寸联动与官方行为一致。
- 切回 Nodes 2.0 画布时仍由官方编辑器接管，两套编辑器的数据互通。

## HTTP 接口

```text
GET  /assets-astral/local-llm/models
POST /assets-astral/prompt-processor/models
GET  /minimax_h3_astral/capabilities
POST /minimax_h3_astral/probe
GET  /minimax_h3_astral/presets
POST /minimax_h3_astral/presets/save
POST /minimax_h3_astral/presets/load
POST /minimax_h3_astral/presets/delete
POST /minimax_h3_astral/upload
```

### UI language

The node definitions use English as their source language. Chinese node names,
descriptions, input labels and combo options come from
`locales/zh/nodeDefs.json` through ComfyUI's native translation; other canvas
panel text is left to DD-Translation. The Prompt Processor panel carries its own
EN/中 toggle and an independent dictionary (`web/prompt_processor_i18n.js`). The
lite build ships no other dictionary.

### API host policy

`POST /assets-astral/prompt-processor/models` forwards the base URL and key typed
in the Prompt Processor node to that address; upstream failures are reported by
HTTP status only, and redirects are not followed.

Operators can pin the allowed API hosts with the
`ASTRAL_MANAGE_API_ALLOWED_HOSTS` environment variable, a comma-separated list
of `host`, `host:port` or `*.domain` entries. When it is unset, any public host
is allowed except reserved and link-local addresses. URLs with an embedded
username or password are always rejected.

## 已知限制

- 改名识别依赖本地 `.safetensors` 元数据、C站精确命中或候选仓库可被公开检索。本地文件被重命名、元数据被移除且 C站无记录时，只能返回名称候选，无法保证找到原模型。
- Hugging Face 与魔搭的搜索或文件哈希接口若要求登录、限流或返回异常，会在对应网址行显示失败原因；其他来源仍可正常显示。
- C站网络访问、登录限制、区域限制和 API 频率限制都可能造成查询失败，界面会显示原因。
- API 模型必须兼容 OpenAI Chat Completions 请求格式；图片、音频和视频理解还要求所选模型支持对应的多模态输入。
- 本地模式的主模型当前要求 GGUF。图片和视频需要手动选择匹配的 mmproj；音频仅支持 Gemma4，并同样需要 mmproj。
- 本地模型的上下文长度、最大输出和历史轮数会共同影响内存/显存占用；参数过高时可能加载失败或推理显著变慢。
- 翻译模式按设计不继承会话历史、系统提示词、Skill 或素材，因此需要依赖上下文才能理解的段落应先补全为独立文本。
- `Prompt Processor` 是多轮对话节点，支持会话切换、消息复制与删除；历史轮数由节点上的“携带历史轮数”控制。
- 视频附件抽帧需要系统可用的 `ffmpeg`；音频附件受所配置 API 的音频格式支持情况限制。
- Skill 与节点内的会话历史属于本机数据，不会自动同步到其他 ComfyUI 实例。

## Image 节点（并入自 ComfyUI-Astral-Image）

原仓库 [ComfyUI-Astral-Image](https://github.com/Astral-xm/ComfyUI-Astral-Image)（v0.4.3，作者 xm）的全部节点已并入本包，节点 ID 与显示名保持不变，旧工作流可直接加载：

- `Load Image & Edit`（`ImageLoadEditor`，分类 `⭐ Astral/Image`）：在节点内上传、预览、裁剪、旋转、遮罩并缩放图片；支持按分辨率、倍率、宽度或高度缩放，以及对齐、裁切与补边。
- `Resolution Select Latent`（`ResolutionSelectLatent`，分类 `⭐ Astral/Image`）：按宽高比与百万像素计算输出尺寸并创建空 Latent；也支持自定义宽高、复用接入图像的比例或精确宽高。

## MiniMax H3 节点（并入自 ComfyUI-MiniMax-ContextIR）

原仓库 [ComfyUI-MiniMax-ContextIR](https://github.com/Astral-xm/ComfyUI-MiniMax-ContextIR)（作者 oufeixinxinren）的全部 8 个节点与内置官方 Skills 已并入本包，节点 ID 与显示名保持不变：

- `MiniMaxH3UnifiedToVideo`：本地 H3 Conditioning（t2va / i2va / fl2va / l2va / ref2va / hybrid），内置音频锁定。
- `MiniMaxH3ContextIR`：调用 H3-Context-IR API 把普通提示词 + 媒体优化为结构化 H3 提示词。
- `MiniMaxH3MultimodalChat`：多轮多模态对话节点，可加载内置 MiniMax 官方 Skill（本包 `skills/` 目录）。
- `MiniMaxH3AudioSelect`：采样后按 `audio_mode` 在源音频与 VAE 解码音频之间切换。
- `MiniMaxH3MediaLoaderFantastic`（显示名 `Media Loader`）：拖拽上传、预览、排序、音轨拆分、裁剪/抽帧、预设（路由 `/minimax_h3_astral/*`）。
- `MiniMaxH3ReferenceSplitter`（显示名 `Reference Splitter`）：把 `references` 素材包拆成固定图/视频/视频音轨/音频/字符串槽位。
- `MiniMaxH3TiledSampler`：分块采样器（MultiDiffusion / independent 融合、R2V 参考裁切、全局草稿、接缝精修）。
- `MiniMaxH3SigmaRefiner`：Sigma 精修调度。

媒体解码优先使用 PyAV（`av>=12.0.0`，ComfyUI 本体已自带），系统 `ffmpeg` / `ffprobe` 可作为回退；上传文件保存在 `ComfyUI/input/minimax_h3/`，预设保存在用户目录（或输出目录）下的 `minimax_h3_presets/`。

## 发布新版本（维护者）

1. 修改 `pyproject.toml` 中的 `version`；确认 `PublisherId` 与 registry.comfy.org 上的发布者 ID 一致。
2. 在 registry.comfy.org 创建发布者并生成 API Key。
3. 安装 comfy-cli：`python -m pip install comfy-cli`
4. 在仓库根目录运行 `comfy node publish`，按提示输入 API Key。
5. 发布成功后，ComfyUI-Manager 会通过 Comfy Registry 检测新版本并提供更新。

## 许可与署名

本项目以 **GNU Affero General Public License v3.0（AGPL-3.0）** 发布。你可以在遵守许可证的前提下使用、修改和分发；通过网络提供服务时也必须提供完整源代码。

依据 AGPL-3.0 第 7(b) 条，作者附加要求：复制、修改或分发本项目（含修改版），或通过网络向用户提供本项目时，**必须在 `README.md` 与 `NOTICE.md` 中完整保留原作者署名“Astral星芒”、项目名称及相关版权声明**，不得删除、隐藏、弱化、遮挡或以他人名义替换；节点与界面中不再强制显示作者信息。完整条款见 [NOTICE.md](NOTICE.md)，许可证全文见 [LICENSE](LICENSE)。

### 并入的第三方来源与许可

本包含并入的两个原独立节点包，其版权与许可声明一并保留：

- **ComfyUI-Astral-Image**（Copyright (C) 2026 xm，AGPL-3.0）：`image_nodes/`、`web/astral.js` 及 `locales/zh/nodeDefs.json` 中的 Image 条目。完整声明见 [NOTICE-ComfyUI-Astral-Image.md](NOTICE-ComfyUI-Astral-Image.md)；节点描述中的“Author: xm (ComfyUI-Astral-Image)”署名按原作者要求保留，不得移除。
- **ComfyUI-MiniMax-ContextIR**（Copyright (C) 2026 oufeixinxinren，GPL-3.0）：`h3_*.py`、`minimax_api.py`、`minimax_h3_nodes.py`、`web/chat_ui.js`、`web/fant_medialoader.js`、`web/unified_ui.js`、`skills/` 下的 MiniMax 官方技能，以及 [LICENSES/](LICENSES/) 中的第三方许可证文本。完整声明见 [NOTICE-ComfyUI-MiniMax-ContextIR.md](NOTICE-ComfyUI-MiniMax-ContextIR.md)。GPL-3.0 代码并入本项目后整体仍按 AGPL-3.0 发布。
- 合并与修改说明（修改日期：2026-12-16）：Image 节点子包由 `nodes/` 重命名为 `image_nodes/`，代码逐字节保留；MiniMax 模块移至包顶层，节点注册方式由 V3 `ComfyExtension` 改为 `NODE_CLASS_MAPPINGS`（节点 ID、显示名与 schema 不变），技能目录并入 `skills/`；两包原有的 NOTICE 与许可文本以独立副本原样保留（`NOTICE-ComfyUI-Astral-Image.md`、`NOTICE-ComfyUI-MiniMax-ContextIR.md`、`LICENSES/`）。

