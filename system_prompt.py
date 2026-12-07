class AstralPrompt:
  NAME = "System Prompt"
  CATEGORY = "Astral/Prompt"
  SEARCH_ALIASES = ["astral"]
  DESCRIPTION = (
    "A saved system prompt placed on the canvas. The title and prompt widgets "
    "are filled by the frontend, and the prompt is returned as STRING."
  )

  @classmethod
  def INPUT_TYPES(cls):
    return {
      "required": {
        "title": (
          "STRING",
          {
            "default": "Prompt",
            "multiline": False,
          },
        ),
        "prompt": (
          "STRING",
          {
            "default": "",
            "multiline": True,
          },
        ),
      },
    }

  RETURN_TYPES = ("STRING",)
  RETURN_NAMES = ("STRING",)
  FUNCTION = "get_prompt"

  def get_prompt(self, title="", prompt=""):
    _ = title
    return ("" if prompt is None else str(prompt),)


NODE_CLASS_MAPPINGS = {
  "System Prompt": AstralPrompt,
}

NODE_DISPLAY_NAME_MAPPINGS = {
  "System Prompt": AstralPrompt.NAME,
}
