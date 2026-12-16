from typing import Any

from nodes import LoraLoader


class AnyType(str):
  def __ne__(self, _value: object) -> bool:
    return False


class FlexibleOptionalInputType(dict):
  def __init__(self, input_type, data: dict | None = None):
    self.input_type = input_type
    self.data = data or {}
    super().__init__(self.data)

  def __getitem__(self, key):
    return self.data[key] if key in self.data else (self.input_type,)

  def __contains__(self, _key):
    return True


def _iter_loras(inputs: dict[str, Any]):
  for name in inputs:
    if not name.lower().startswith("lora_"):
      continue
    value = inputs[name]
    if isinstance(value, dict):
      yield value


def collect_trigger_words(inputs: dict[str, Any]) -> str:
  words = []
  for lora in _iter_loras(inputs):
    triggers = lora.get("triggers", [])
    if not isinstance(triggers, (list, tuple)):
      continue
    for trigger in triggers[:6]:
      if isinstance(trigger, str):
        enabled = True
        text = trigger
      elif isinstance(trigger, dict):
        enabled = bool(trigger.get("enabled", True))
        text = trigger.get("text", "")
      else:
        continue
      text = str(text).strip()
      if enabled and text:
        words.append(text)
  return ",".join(words) + ("," if words else "")


class AstralAssetLoraLoader:
  NAME = "Multi-LoRA Loader"
  CATEGORY = "⭐ Astral/Manage"
  SEARCH_ALIASES = ["astral"]
  DESCRIPTION = (
    "Loads multiple LoRAs and outputs selected trigger words separated by commas, "
    "with a trailing comma."
  )

  @classmethod
  def INPUT_TYPES(cls):
    return {
      "required": {},
      "optional": FlexibleOptionalInputType(
        input_type=AnyType("*"),
        data={
          "model": ("MODEL",),
          "clip": ("CLIP",),
        },
      ),
    }

  RETURN_TYPES = ("MODEL", "CLIP", "STRING")
  RETURN_NAMES = ("MODEL", "CLIP", "STRING")
  FUNCTION = "load_loras"

  def load_loras(self, model=None, clip=None, **kwargs):
    trigger_words = collect_trigger_words(kwargs)
    lora_loader = LoraLoader()

    for lora in _iter_loras(kwargs):
      if not lora.get("on") or not lora.get("lora"):
        continue

      strength_model = float(lora.get("strength", 1.0))
      raw_strength_clip = lora.get("strengthTwo")
      strength_clip = strength_model if raw_strength_clip is None else float(raw_strength_clip)
      if clip is None:
        strength_clip = 0.0

      if model is None or (strength_model == 0 and strength_clip == 0):
        continue

      model, clip = lora_loader.load_lora(
        model,
        clip,
        lora["lora"],
        strength_model,
        strength_clip,
      )

    return (model, clip, trigger_words)


NODE_CLASS_MAPPINGS = {
  "Multi-LoRA Loader": AstralAssetLoraLoader,
}

NODE_DISPLAY_NAME_MAPPINGS = {
  "Multi-LoRA Loader": AstralAssetLoraLoader.NAME,
}
