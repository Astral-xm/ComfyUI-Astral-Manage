from __future__ import annotations

import os
import re
from typing import Iterable


class ModelPathError(ValueError):
  pass


def normalize_relative_path(value: str, *, allow_empty: bool = False) -> str:
  value = str(value or "").replace("\\", "/").strip()
  if not value:
    if allow_empty:
      return ""
    raise ModelPathError("Model path cannot be empty")
  if value.startswith("/") or "\x00" in value:
    raise ModelPathError("Model path must be a relative path")
  if re.match(r"^[A-Za-z]:", value):
    raise ModelPathError("Model path cannot use an absolute path")
  parts = [part for part in value.split("/") if part not in ("", ".")]
  if any(part == ".." for part in parts):
    raise ModelPathError("Model path must not escape the configured model directory")
  return "/".join(parts)


def normalized_model_name_lookup(names: Iterable[str]) -> dict[str, str]:
  lookup: dict[str, str] = {}
  for name in names:
    registered_name = str(name or "")
    try:
      normalized_name = normalize_relative_path(registered_name)
    except ModelPathError:
      continue
    lookup.setdefault(normalized_name, registered_name)
  return lookup
