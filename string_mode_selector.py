class AstralStringModeSelector:
  NAME = "String Mode Selector"
  CATEGORY = "Astral/Utilities"
  SEARCH_ALIASES = ["astral"]
  DESCRIPTION = (
    "Selects one titled prompt mode in the node UI and returns its prompt as "
    "a STRING without exposing an input port."
  )

  @classmethod
  def INPUT_TYPES(cls):
    return {
      "required": {
        "selected_string": (
          "STRING",
          {
            "default": "",
            "multiline": False,
            "tooltip": (
              "Managed by the frontend from the active mode's prompt. "
              "The editor widget is hidden because this node has no input ports."
            ),
          },
        ),
      },
    }

  RETURN_TYPES = ("STRING",)
  RETURN_NAMES = ("STRING",)
  FUNCTION = "select_string"

  def select_string(self, selected_string=""):
    return ("" if selected_string is None else str(selected_string),)


NODE_CLASS_MAPPINGS = {
  "String Mode Selector": AstralStringModeSelector,
}

NODE_DISPLAY_NAME_MAPPINGS = {
  "String Mode Selector": AstralStringModeSelector.NAME,
}
