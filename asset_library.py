from __future__ import annotations

import os
import re


IMAGE_EXTENSIONS = {
  ".png",
  ".jpg",
  ".jpeg",
  ".webp",
  ".gif",
  ".bmp",
  ".avif",
  ".tif",
  ".tiff",
}
VIDEO_EXTENSIONS = {
  ".mp4",
  ".webm",
  ".mov",
  ".mkv",
  ".avi",
  ".m4v",
  ".mpeg",
  ".mpg",
}
AUDIO_EXTENSIONS = {
  ".aac",
  ".flac",
  ".m4a",
  ".mp3",
  ".oga",
  ".ogg",
  ".opus",
  ".wav",
  ".wma",
}


class AssetPathError(ValueError):
  pass


def _path_inside(directory: str, target: str) -> bool:
  try:
    directory = os.path.normcase(os.path.realpath(directory))
    target = os.path.normcase(os.path.realpath(target))
    return os.path.commonpath((directory, target)) == directory
  except ValueError:
    return False


def normalize_relative_path(value: str) -> str:
  value = str(value or "").replace("\\", "/").strip()
  if not value or value.startswith("/") or "\x00" in value:
    raise AssetPathError("Asset path is empty or not a relative path")
  if re.match(r"^[A-Za-z]:", value):
    raise AssetPathError("Asset path must be a relative path inside input/output")
  parts = [part for part in value.split("/") if part not in ("", ".")]
  if not parts or any(part == ".." for part in parts):
    raise AssetPathError("Asset path must not escape the input/output directory")
  return "/".join(parts)


def media_kind(path: str) -> str | None:
  extension = os.path.splitext(path)[1].lower()
  if extension in IMAGE_EXTENSIONS:
    return "image"
  if extension in VIDEO_EXTENSIONS:
    return "video"
  if extension in AUDIO_EXTENSIONS:
    return "audio"
  return None


def resolve_asset_path(
  root: str,
  relative_path: str,
  input_root: str,
  output_root: str,
) -> str:
  roots = {"input": input_root, "output": output_root}
  if root not in roots:
    raise AssetPathError("Asset root must be input or output")
  base = os.path.realpath(roots[root])
  relative_path = normalize_relative_path(relative_path)
  target = os.path.realpath(os.path.join(base, *relative_path.split("/")))
  if not _path_inside(base, target):
    raise AssetPathError("Asset path is outside the allowed directory")
  if not os.path.isfile(target):
    raise FileNotFoundError("Asset file does not exist")
  if media_kind(target) is None:
    raise AssetPathError("Only image or video assets are allowed")
  return target
