// Independent English-to-Chinese translation for the Prompt Processor node panel.
// Source strings stay English; this file is the only translation layer for this node.

import { app } from "../../scripts/app.js";

const EN_TO_ZH = {
  "(linked user prompt)": "（已连接的用户提示词）",
  "API Configuration": "API配置",
  "API Key": "API 密钥",
  "Active API profile used in API mode.": "API 模式下使用哪一组配置。",
  "Assistant": "助手",
  "Base URL": "基础地址",
  "Batch n_batch": "批大小 n_batch",
  "CPU threads; 0 lets llama.cpp decide.": "CPU 线程数；0 表示由 llama.cpp 决定。",
  "Clear": "清空",
  "Clear VRAM": "清理显存",
  "Context checkpoints": "Context Checkpoints",
  "Context length n_ctx": "上下文长度 n_ctx",
  "Conversation": "对话",
  "Conversation cleared.": "对话已清空。",
  "Conversation rounds sent with each request.": "每次请求携带的对话轮数。",
  "Copied.": "已复制。",
  "Copy": "复制",
  "Copy failed": "复制失败",
  "Delete": "删除",
  "Delete chat": "删除会话",
  "Display name for this API profile.": "这组 API 配置的显示名称。",
  "Enable Multi-turn to chat.": "开启多轮对话后才能输入消息。",
  "Enable Multi-turn to start chatting.": "开启多轮对话后才能开始对话。",
  "Enable thinking": "启用思考",
  "Enter the API base URL and model first.": "请先填写 API 基础地址和模型。",
  "Enter the API base URL first.": "请先填写 API 基础地址。",
  "Failed to fetch models": "拉取模型失败",
  "Failed to load configuration": "读取配置失败",
  "Failed to send": "发送失败",
  "Fetch models": "拉取模型",
  "Fetching models...": "正在拉取模型...",
  "Flash attention": "Flash Attention",
  "Frequency penalty": "频率惩罚",
  "GGUF file under ComfyUI/models/LLM.": "ComfyUI/models/LLM 下的 GGUF 文件。",
  "GPU layers": "GPU 层数",
  "History rounds": "携带历史轮数",
  "JPEG quality": "JPEG 质量",
  "JPEG quality for local image attachments.": "本地图片附件的 JPEG 质量。",
  "K cache type.": "K 缓存类型。",
  "KV cache K": "KV Cache K",
  "KV cache V": "KV Cache V",
  "Layers offloaded to the GPU; -1 offloads all.": "卸载到 GPU 的层数；-1 表示全部卸载。",
  "Loading local models...": "正在加载本地模型...",
  "Local LLM Configuration": "本地 LLM 配置",
  "Local context window size.": "本地上下文窗口大小。",
  "Local history rounds kept by the model.": "本地模型保留的历史轮数。",
  "Local model": "本地模型",
  "Local sampling temperature.": "本地采样温度。",
  "Longest edge for local image attachments.": "本地图片附件的最长边。",
  "Max image edge": "图片最大边",
  "Max rounds": "携带历史轮数",
  "Max tokens": "最大生成长度",
  "Max tokens (local)": "最大生成长度（本地）",
  "Maximum reply length for local mode.": "本地模式的最大回复长度。",
  "Maximum reply length.": "最大回复长度。",
  "Memory-map the GGUF file.": "对 GGUF 文件使用内存映射。",
  "Messages come from the linked user prompt input.": "消息来自已连接的用户提示词输入。",
  "Micro-batch n_ubatch": "微批 n_ubatch",
  "Micro-batch size.": "微批大小。",
  "Min P": "Min P",
  "Min-p sampling.": "min-p 采样。",
  "Model": "模型",
  "Model name sent with the request.": "请求使用的模型名称。",
  "Name": "名称",
  "New chat": "新建会话",
  "No messages yet.": "还没有对话。",
  "No vision model": "不使用视觉模型",
  "Not configured": "尚未配置",
  "Nucleus sampling probability.": "核采样概率。",
  "OpenAI-compatible base URL.": "OpenAI 兼容接口的基础地址。",
  "Optional mmproj for image inputs.": "图像输入可选使用的 mmproj。",
  "Optional reasoning_effort field.": "可选的 reasoning_effort 字段。",
  "Optional response_format field.": "可选的 response_format 字段。",
  "Penalize tokens already present.": "对已出现过的词施加惩罚。",
  "Penalize tokens by frequency.": "按出现频率施加惩罚。",
  "Presence penalty": "存在惩罚",
  "Profile": "配置",
  "Prompt Processor": "提示词处理器",
  "Prompt batch size.": "提示词批处理大小。",
  "Query this endpoint's /models list.": "查询该接口的模型列表。",
  "Reasoning effort": "推理强度",
  "Refresh local models": "刷新本地模型",
  "Release the local GGUF after the task.": "任务完成后释放本地 GGUF。",
  "Repeat penalty": "重复惩罚",
  "Repetition penalty.": "重复惩罚。",
  "Reply received.": "已收到回复。",
  "Request thinking from the local model.": "请求本地模型输出思考内容。",
  "Response format": "响应格式",
  "Sampling temperature.": "采样温度。",
  "Saved with this workflow; leave empty for endpoints without auth.": "随本工作流保存；不需要鉴权的接口可留空。",
  "Select a local GGUF model first.": "请先选择本地 GGUF 模型。",
  "Select a local model": "选择本地模型",
  "Send": "发送",
  "Sending...": "正在发送...",
  "Sent. Waiting for the reply...": "已发送，等待回复...",
  "Shared by text, image, and multimodal API modes; optional fields the endpoint rejects are dropped and retried.": "纯文本、图片和多模态三种外部 API 模式共用；接口不支持的可选字段会自动移除后重试。",
  "Skill is optional; connect a loader to add Skill instructions.": "Skill 可选；连接加载器即可加入 Skill 指令。",
  "Skill comes from the linked Skill input.": "Skill 来自已连接的 Skill 输入。",
  "System prompt": "系统提示词",
  "System prompt is above Service.": "系统提示词在“服务”上方。",
  "Optional text placed before the built-in instructions; Skill text follows it.": "放在内置指令之前的可选文本；Skill 正文排在其后。",
  "Temperature": "温度",
  "Temperature (local)": "温度（本地）",
  "The node is not part of the executable prompt.": "该节点不在可执行的提示词中。",
  "Threads": "线程数",
  "Top K": "Top K",
  "Top P": "Top P",
  "Top-k sampling.": "top-k 采样。",
  "Type a message first.": "请先输入消息。",
  "Type a message...": "输入消息...",
  "Use mmap": "使用 mmap",
  "Using the linked user prompt input.": "正在使用已连接的用户提示词输入。",
  "V cache type.": "V 缓存类型。",
  "Vision model (mmproj)": "视觉模型（mmproj）",
  "You": "你",
  "default": "默认",
  "disabled": "禁用",
  "enabled": "启用",
  "execution error": "执行出错",
  "llama.cpp context checkpoints.": "llama.cpp 上下文检查点。",
  "llama.cpp flash attention mode.": "llama.cpp Flash Attention 模式。",
  "low": "低",
  "medium": "中等",
  "xhigh": "极高"
};

const DYNAMIC_RULES = [
  [/^(\d+) messages$/, (m) => m[1] + " 条消息"],
  [/^Loaded (\d+) local models\.$/, (m) => "已加载 " + m[1] + " 个本地模型。"],
  [/^Fetched (\d+) models\.$/, (m) => "已获取 " + m[1] + " 个模型。"],
  [/^Missing: ([\s\S]*)$/, (m) => "缺失：" + m[1]],
  [/^Failed to load configuration: ([\s\S]*)$/, (m) => "读取配置失败：" + m[1]],
  [/^Failed to fetch models: ([\s\S]*)$/, (m) => "拉取模型失败：" + m[1]],
  [/^Failed to send: ([\s\S]*)$/, (m) => "发送失败：" + m[1]],
  [/^Reply received\. \(([\s\S]*)\)$/, (m) => "已收到回复。（" + m[1] + "）"],
  [/^Profile (\d+)$/, (m) => "配置 " + m[1]],
  [/^([\s\S]+) · (\d+) rounds$/, (m) => m[1] + " · " + m[2] + " 轮"],
];

const STORAGE_KEY = "astral.promptProcessor.language";
const roots = new Set();
const textOriginals = new WeakMap();
const attrOriginals = new WeakMap();
let observer = null;

function readStoredLanguage() {
  try {
    const value = localStorage.getItem(STORAGE_KEY);
    return value === "zh" || value === "en" ? value : "";
  } catch {
    return "";
  }
}

function localeIsZh() {
  try {
    const value = app?.ui?.settings?.getSettingValue?.("Comfy.Locale");
    if (typeof value === "string" && value) {
      return value.toLowerCase().startsWith("zh");
    }
  } catch {
    // Settings are not ready yet; fall back to the document language.
  }
  return String(document?.documentElement?.lang || "").toLowerCase().startsWith("zh");
}

let language = readStoredLanguage() || (localeIsZh() ? "zh" : "en");

export function getLanguage() {
  return language;
}

export function languageButtonLabel() {
  return language === "zh" ? "EN" : "中";
}

export function languageButtonTitle() {
  return language === "zh" ? "Switch to English" : "切换到中文";
}

export function translateText(text) {
  const key = String(text ?? "");
  if (!key) return key;
  if (Object.prototype.hasOwnProperty.call(EN_TO_ZH, key)) return EN_TO_ZH[key];
  for (const [pattern, replacer] of DYNAMIC_RULES) {
    const match = key.match(pattern);
    if (match) return replacer(match);
  }
  return key;
}

function skipTextNode(node) {
  const element = node.nodeType === 1 ? node : node.parentElement;
  if (!element) return true;
  if (element.closest("[translate=\"no\"], .notranslate")) return true;
  return ["SCRIPT", "STYLE", "INPUT", "TEXTAREA", "SELECT", "OPTION"].includes(element.tagName);
}

function skipAttributeElement(element) {
  return Boolean(element.closest("[translate=\"no\"], .notranslate")) || ["SCRIPT", "STYLE"].includes(element.tagName);
}

function applyTextNode(node) {
  const current = node.nodeValue;
  if (!current || !current.trim() || skipTextNode(node)) return;
  let english = textOriginals.get(node);
  if (english === undefined) {
    english = current;
    textOriginals.set(node, english);
  } else if (current !== english && current !== translateText(english)) {
    english = current;
    textOriginals.set(node, english);
  }
  const target = language === "zh" ? translateText(english) : english;
  if (target !== current) node.nodeValue = target;
}

function applyAttributes(element) {
  if (!element || !element.getAttribute || skipAttributeElement(element)) return;
  for (const name of ["placeholder", "title", "aria-label"]) {
    if (!element.hasAttribute(name)) continue;
    const current = element.getAttribute(name);
    if (!current) continue;
    let map = attrOriginals.get(element);
    if (!map) {
      map = new Map();
      attrOriginals.set(element, map);
    }
    let english = map.get(name);
    if (english === undefined) {
      english = current;
      map.set(name, english);
    } else if (current !== english && current !== translateText(english)) {
      english = current;
      map.set(name, english);
    }
    const target = language === "zh" ? translateText(english) : english;
    if (target !== current) element.setAttribute(name, target);
  }
}

function applyRoot(root) {
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  let node = walker.nextNode();
  while (node) {
    applyTextNode(node);
    node = walker.nextNode();
  }
  if (root.querySelectorAll) {
    applyAttributes(root);
    for (const element of root.querySelectorAll("*")) applyAttributes(element);
  }
}

function ensureObserver() {
  if (observer) return observer;
  observer = new MutationObserver((mutations) => {
    const touched = new Set();
    for (const mutation of mutations) {
      const target = mutation.target;
      const element = target.nodeType === 1 ? target : target.parentElement;
      const root = element?.closest?.(".astral-pe");
      if (root && roots.has(root)) touched.add(root);
    }
    for (const root of touched) applyRoot(root);
  });
  return observer;
}

export function localizeRoot(root) {
  if (!root || roots.has(root)) return;
  roots.add(root);
  ensureObserver().observe(root, {
    subtree: true,
    childList: true,
    characterData: true,
    attributes: true,
    attributeFilter: ["placeholder", "title", "aria-label"],
  });
  applyRoot(root);
}

export function forgetRoot(root) {
  if (!root) return;
  roots.delete(root);
  if (roots.size === 0 && observer) {
    observer.disconnect();
    observer = null;
  }
}

export function toggleLanguage() {
  language = language === "zh" ? "en" : "zh";
  try {
    localStorage.setItem(STORAGE_KEY, language);
  } catch {
    // Ignore private-mode storage failures.
  }
  for (const root of roots) applyRoot(root);
  return language;
}
