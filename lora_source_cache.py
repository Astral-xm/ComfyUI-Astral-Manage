from __future__ import annotations

import copy
import html
import io
import json
import math
import os
import re
import tempfile
import time
from datetime import datetime, timezone
from typing import Any, Callable
from urllib.parse import urlencode

from PIL import Image

from .model_card_info import normalize_trigger_words
from .source_resolver import aggregate_model_info
from .thumbnail_proxy import download_thumbnail_image


PREVIEW_EXTENSIONS = (
  ".png",
  ".jpg",
  ".jpeg",
  ".webp",
  ".gif",
  ".avif",
  ".bmp",
)
PREVIEW_EXTENSION_ORDER = {
  extension: index for index, extension in enumerate(PREVIEW_EXTENSIONS)
}
SIDECAR_KEYS = {
  "triggerWords",
  "recommendedWeight",
  "civitaiUrl",
  "civitaiStatus",
  "previewImage",
  "assetsAstral",
}
LAUNCHER_SIDECAR_KEYS = {
  "sourceSite",
  "previewFile",
  "modelUrl",
  "previewImage",
  "triggerWords",
  "civitaiUrl",
  "source",
}
LAUNCHER_SOURCE_ORDER = ("civitai", "modelscope", "huggingface")
_EXTRA_LORA_DIRS = {"loras", "lora"}
LAUNCHER_PREVIEW_MAX_SIDE = 1024
LAUNCHER_PREVIEW_JPEG_QUALITY = 88
UNAVAILABLE_SOURCE_ERROR = (
  "The local cache does not contain this source. Click Refresh Sources to retrieve it again."
)
_NUMBER = re.compile(r"[+-]?(?:\d+(?:\.\d+)?|\.\d+)")


def _stem(path: str) -> str:
  return os.path.splitext(os.path.abspath(path))[0]


def sidecar_candidates(path: str) -> list[str]:
  stem = _stem(path)
  return [f"{stem}.json", f"{stem}.astral.json"]


def launcher_sidecar_path(path: str) -> str:
  return f"{os.path.abspath(path)}.json"


def _models_root(path: str) -> str | None:
  absolute = os.path.abspath(path)
  parts = absolute.split(os.sep)
  for index in range(len(parts) - 1, -1, -1):
    if parts[index].casefold() == "models":
      root = os.sep.join(parts[: index + 1])
      return root if root else os.sep
  return None


def _is_under(directory: str, target: str) -> bool:
  try:
    base = os.path.realpath(directory)
    candidate = os.path.realpath(target)
    return os.path.commonpath([base, candidate]) == base
  except ValueError:
    return False


def _models_relative(path: str) -> str:
  absolute = os.path.abspath(path)
  root = _models_root(absolute)
  if root:
    try:
      relative = os.path.relpath(absolute, root)
      if not relative.startswith(".."):
        return relative.replace(os.sep, "/")
    except ValueError:
      pass
  parts = absolute.split(os.sep)
  for index in range(len(parts) - 2, 0, -1):
    if parts[index].casefold() in _EXTRA_LORA_DIRS:
      extra_root = os.sep.join(parts[:index]) or os.sep
      return os.path.relpath(absolute, extra_root).replace(os.sep, "/")
  return absolute.replace(os.sep, "/")


def _resolve_preview_reference(path: str, value: Any) -> str | None:
  text = str(value or "").strip()
  if not text or "://" in text:
    return None
  normalized = text.replace("\\", os.sep)
  candidates: list[str] = []
  if os.path.isabs(normalized):
    candidates.append(normalized)
  else:
    root = _models_root(path)
    if root:
      candidates.append(os.path.join(root, normalized))
    candidates.append(os.path.join(os.path.dirname(os.path.abspath(path)), normalized))
  allowed_roots = [os.path.dirname(os.path.abspath(path))]
  root = _models_root(path)
  if root:
    allowed_roots.append(root)
  for candidate in candidates:
    absolute = os.path.abspath(candidate)
    if os.path.splitext(absolute)[1].casefold() not in PREVIEW_EXTENSIONS:
      continue
    if not any(_is_under(allowed, absolute) for allowed in allowed_roots):
      continue
    if os.path.isfile(absolute):
      return absolute
  return None


def _scan_preview_files(path: str) -> list[tuple[int, int, str]]:
  stem = _stem(path)
  absolute_path = os.path.abspath(path)
  directory = os.path.dirname(absolute_path)
  preview_prefix = f"{os.path.basename(stem)}.preview.".casefold()
  launcher_prefix = f"{os.path.basename(absolute_path)}.".casefold()
  candidates: list[tuple[int, int, str]] = []
  try:
    with os.scandir(directory) as entries:
      for entry in entries:
        if not entry.is_file() or entry.is_symlink():
          continue
        name = entry.name.casefold()
        extension = os.path.splitext(name)[1]
        if extension not in PREVIEW_EXTENSION_ORDER:
          continue
        is_preview = name.startswith(preview_prefix)
        is_launcher = name.startswith(launcher_prefix)
        if not is_preview and not is_launcher:
          continue
        try:
          mtime = entry.stat().st_mtime_ns
        except OSError:
          mtime = 0
        priority = PREVIEW_EXTENSION_ORDER[extension] + (0 if is_preview else 100)
        candidates.append((mtime, -priority, entry.path))
  except OSError:
    return []
  candidates.sort(key=lambda item: (item[0], item[1]), reverse=True)
  return candidates


def _read_json(path: str) -> dict[str, Any] | None:
  try:
    with open(path, "r", encoding="utf-8") as handle:
      data = json.load(handle)
  except (OSError, UnicodeDecodeError, json.JSONDecodeError):
    return None
  return data if isinstance(data, dict) else None


def _is_lora_sidecar(data: dict[str, Any] | None) -> bool:
  if not isinstance(data, dict) or not data:
    return False
  if "assetsAstral" in data:
    return True
  matched = sum(1 for key in SIDECAR_KEYS if key in data)
  if matched >= 2:
    return True
  return (
    "civitaiStatus" in data
    and "name" in data
    and ("civitaiCheckedAt" in data or "updatedAt" in data)
  )


def _is_launcher_sidecar(data: dict[str, Any] | None) -> bool:
  if not isinstance(data, dict) or not data or "name" not in data:
    return False
  return (
    sum(1 for key in LAUNCHER_SIDECAR_KEYS if key in data) >= 2
  )


def _read_sidecar(path: str) -> tuple[str | None, dict[str, Any] | None]:
  for candidate in sidecar_candidates(path):
    data = _read_json(candidate)
    if _is_lora_sidecar(data):
      return candidate, data
  return None, None


def _read_launcher_sidecar(
  path: str,
) -> tuple[str | None, dict[str, Any] | None]:
  candidate = launcher_sidecar_path(path)
  data = _read_json(candidate)
  if _is_launcher_sidecar(data):
    return candidate, data
  return None, None


def _sidecar_preview_value(data: dict[str, Any] | None) -> str | None:
  if not isinstance(data, dict):
    return None
  for key in ("previewImage", "previewFile"):
    value = str(data.get(key) or "").strip()
    if value:
      return value
  return None


def find_lora_preview(path: str) -> str | None:
  sidecar_entries: list[tuple[float, dict[str, Any]]] = []
  _canonical_path, canonical_data = _read_sidecar(path)
  if canonical_data:
    timestamp = _timestamp(
      canonical_data.get("updatedAt") or canonical_data.get("civitaiCheckedAt")
    )
    assets = canonical_data.get("assetsAstral")
    if isinstance(assets, dict):
      timestamp = max(timestamp, _timestamp(assets.get("refreshedAt")))
    sidecar_entries.append((timestamp, canonical_data))
  _launcher_path, launcher_data = _read_launcher_sidecar(path)
  if launcher_data:
    sidecar_entries.append((_timestamp(launcher_data.get("updatedAt")), launcher_data))
  for _timestamp_value, data in sorted(
    sidecar_entries,
    key=lambda entry: entry[0],
    reverse=True,
  ):
    resolved = _resolve_preview_reference(path, _sidecar_preview_value(data))
    if resolved:
      return resolved
  scanned = _scan_preview_files(path)
  return scanned[0][2] if scanned else None


def _iso_timestamp(timestamp: float) -> str:
  try:
    if not math.isfinite(timestamp) or timestamp <= 0:
      return ""
    return (
      datetime.fromtimestamp(timestamp, timezone.utc)
      .isoformat(timespec="milliseconds")
      .replace("+00:00", "Z")
    )
  except (OSError, OverflowError, ValueError):
    return ""


def _normalize_timestamp_number(number: float) -> float:
  if not math.isfinite(number) or number <= 0:
    return 0.0
  return number / 1000.0 if number > 1e12 else number


def _timestamp(value: Any) -> float:
  if isinstance(value, bool):
    return 0.0
  if isinstance(value, (int, float)):
    try:
      return _normalize_timestamp_number(float(value))
    except (OverflowError, ValueError):
      return 0.0
  text = str(value or "").strip()
  if not text:
    return 0.0
  try:
    return _normalize_timestamp_number(float(text))
  except (OverflowError, ValueError):
    pass
  try:
    return _normalize_timestamp_number(
      datetime.fromisoformat(text.replace("Z", "+00:00")).timestamp()
    )
  except (OSError, OverflowError, ValueError):
    return 0.0


def _strength_from_text(value: Any) -> dict[str, Any] | None:
  if isinstance(value, dict):
    text = str(value.get("text") or "").strip()
    if not text:
      return None
    return {
      "text": text,
      "value": value.get("value"),
      "min": value.get("min"),
      "max": value.get("max"),
      "source": str(value.get("source") or "Local cache"),
    }
  text = str(value or "").strip()
  if not text:
    return None
  numbers = [float(number) for number in _NUMBER.findall(text)]
  if not numbers:
    return None
  low = min(numbers)
  high = max(numbers)
  return {
    "text": text,
    "value": round((low + high) / 2, 2),
    "min": low,
    "max": high,
    "source": "Local cache",
  }


def _fallback_result_from_nb_data(
  file: str,
  data: dict[str, Any],
) -> dict[str, Any]:
  civitai_url = str(data.get("civitaiUrl") or "").strip()
  matched = (
    bool(civitai_url)
    and str(data.get("civitaiStatus") or "").strip().casefold()
    in {"matched", "ok", "success"}
  )
  triggers = normalize_trigger_words(data.get("triggerWords"))
  recommendation = _strength_from_text(data.get("recommendedWeight"))
  civitai = {
    "ok": matched,
    "match": "sha256" if matched else None,
    "url": civitai_url or None,
    "name": str(data.get("name") or file),
    "baseModel": data.get("baseModel"),
    "recommendedStrength": recommendation,
    "triggers": triggers,
    "modelId": data.get("civitaiModelId"),
    "modelVersionId": data.get("civitaiVersionId"),
    "versionName": data.get("civitaiVersionName"),
    "description": data.get("description"),
  }
  if not matched:
    civitai["error"] = str(
      data.get("civitaiError")
      or "No usable Civitai match is available in the local cache. Click Refresh Sources to retrieve it again."
    )
  return {
    "file": file,
    "sha256": data.get("sha256"),
    "metadata": {},
    "searchQueries": [],
    "refreshedAt": int(
      _timestamp(data.get("updatedAt") or data.get("civitaiCheckedAt"))
    ),
    "recommendedStrength": recommendation,
    "recommendedStrengthSource": (
      recommendation.get("source") if recommendation else None
    ),
    "triggers": triggers,
    "triggersSource": "NB local cache" if triggers else None,
    "thumbnailUrl": None,
    "thumbnailSource": None,
    "sources": {
      "civitai": civitai,
      "huggingface": {"ok": False, "error": UNAVAILABLE_SOURCE_ERROR},
      "modelscope": {"ok": False, "error": UNAVAILABLE_SOURCE_ERROR},
    },
    "cachedOnly": True,
  }


def _result_from_launcher_data(
  file: str,
  path: str,
  data: dict[str, Any],
) -> dict[str, Any]:
  source_object = data.get("source") if isinstance(data.get("source"), dict) else {}
  site = str(
    data.get("sourceSite") or source_object.get("site") or ""
  ).strip().casefold()
  url = str(data.get("modelUrl") or source_object.get("url") or "").strip()
  title = str(source_object.get("title") or "").strip()
  triggers = normalize_trigger_words(data.get("triggerWords"))
  recommendation = _strength_from_text(data.get("recommendedWeight"))
  civitai_url = str(data.get("civitaiUrl") or "").strip()
  if site == "civitai" and not civitai_url:
    civitai_url = url
  matched = bool(civitai_url)
  updated_at = _timestamp(data.get("updatedAt"))
  base_model = data.get("baseModel")
  description = str(data.get("description") or "")
  civitai = {
    "ok": matched,
    "match": "sha256" if matched else None,
    "url": civitai_url or None,
    "name": title or str(data.get("name") or file),
    "baseModel": base_model,
    "recommendedStrength": recommendation,
    "triggers": triggers if matched else [],
    "modelId": data.get("civitaiModelId"),
    "modelVersionId": data.get("civitaiVersionId"),
    "versionName": data.get("civitaiVersionName"),
    "description": description,
  }
  if not matched:
    civitai["error"] = (
      "No usable Civitai match is available in the local cache. "
      "Click Refresh Sources to retrieve it again."
    )
  sources: dict[str, Any] = {
    "civitai": civitai,
    "huggingface": {"ok": False, "error": UNAVAILABLE_SOURCE_ERROR},
    "modelscope": {"ok": False, "error": UNAVAILABLE_SOURCE_ERROR},
  }
  if site in {"huggingface", "modelscope"} and url:
    candidate_name = title or str(data.get("name") or file)
    sources[site] = {
      "ok": True,
      "match": "launcher-cache",
      "matchLabel": "Local launcher cache",
      "url": url,
      "query": candidate_name,
      "candidates": [
        {
          "id": candidate_name,
          "name": candidate_name,
          "url": url,
          "matchType": "launcher-cache",
          "matchLabel": "Local launcher cache",
          "matchedFile": os.path.basename(path),
        }
      ],
      "triggers": triggers,
      "triggersSource": "Local cache" if triggers else None,
      "recommendedStrength": recommendation,
    }
  return {
    "file": file,
    "sha256": data.get("sha256"),
    "metadata": {},
    "searchQueries": [],
    "refreshedAt": int(updated_at),
    "recommendedStrength": recommendation,
    "recommendedStrengthSource": (
      "Local cache" if recommendation else None
    ),
    "triggers": triggers,
    "triggersSource": "Local cache" if triggers else None,
    "thumbnailUrl": None,
    "thumbnailSource": None,
    "sources": sources,
    "cachedOnly": True,
  }


def _merge_results(
  primary: dict[str, Any],
  secondary: dict[str, Any],
) -> dict[str, Any]:
  merged = copy.deepcopy(primary)
  primary_sources = (
    primary.get("sources") if isinstance(primary.get("sources"), dict) else {}
  )
  secondary_sources = (
    secondary.get("sources") if isinstance(secondary.get("sources"), dict) else {}
  )
  merged_sources = copy.deepcopy(primary_sources)
  for source_name in ("civitai", "huggingface", "modelscope"):
    current = primary_sources.get(source_name)
    previous = secondary_sources.get(source_name)
    if isinstance(previous, dict) and previous.get("ok") and not (
      isinstance(current, dict) and current.get("ok")
    ):
      merged_sources[source_name] = copy.deepcopy(previous)
      continue
    if not (
      isinstance(previous, dict)
      and previous.get("ok")
      and isinstance(current, dict)
      and current.get("ok")
    ):
      continue
    if (
      source_name != "civitai"
      and current.get("match") == "launcher-cache"
      and previous.get("match") != "launcher-cache"
    ):
      merged_sources[source_name] = copy.deepcopy(previous)
      continue
    combined = copy.deepcopy(current)
    for key, value in previous.items():
      if combined.get(key) in (None, "", [], {}):
        combined[key] = copy.deepcopy(value)
    if (
      combined.get("matchLabel") == "Local launcher cache"
      and previous.get("matchLabel")
    ):
      combined["matchLabel"] = previous["matchLabel"]
    merged_sources[source_name] = combined
  merged["sources"] = merged_sources
  civitai = merged_sources.get("civitai")
  if isinstance(civitai, dict):
    for key in ("baseModel", "description", "name"):
      if civitai.get(key):
        continue
      for source_group in (primary_sources, secondary_sources):
        alt = source_group.get("civitai")
        if isinstance(alt, dict) and alt.get(key):
          civitai[key] = copy.deepcopy(alt[key])
          break
  for key in (
    "recommendedStrength",
    "recommendedStrengthSource",
    "triggers",
    "triggersSource",
    "thumbnailUrl",
    "thumbnailSource",
    "sha256",
    "metadata",
    "searchQueries",
  ):
    value = primary.get(key)
    if value not in (None, "", [], {}):
      continue
    alternative = secondary.get(key)
    if alternative not in (None, "", [], {}):
      merged[key] = copy.deepcopy(alternative)
  merged["refreshedAt"] = int(
    max(
      _timestamp(primary.get("refreshedAt")),
      _timestamp(secondary.get("refreshedAt")),
    )
  )
  return merged


def _preview_url(file: str, preview: str) -> str:
  try:
    version = str(os.stat(preview).st_mtime_ns)
  except OSError:
    version = str(int(time.time()))
  return (
    "/assets-astral/loras/thumbnail?"
    + urlencode({"file": file, "v": version})
  )


def _attach_cache_metadata(
  result: dict[str, Any],
  *,
  file: str,
  sidecar_path: str,
  preview: str | None,
  updated_at: str,
) -> dict[str, Any]:
  result["file"] = file
  result["cachedAt"] = updated_at
  result["cache"] = {
    "persisted": True,
    "sidecar": os.path.basename(sidecar_path),
    "updatedAt": updated_at,
    **(
      {"preview": os.path.basename(preview)}
      if preview
      else {}
    ),
  }
  if preview:
    result["thumbnailLocalUrl"] = _preview_url(file, preview)
    result["thumbnailLocalFile"] = os.path.basename(preview)
    if not result.get("thumbnailSource"):
      result["thumbnailSource"] = "Local thumbnail"
  return result


def load_lora_source_cache(file: str, path: str) -> dict[str, Any] | None:
  canonical_path, canonical_data = _read_sidecar(path)
  launcher_path, launcher_data = _read_launcher_sidecar(path)
  if not canonical_data and not launcher_data:
    return None

  candidates: list[tuple[float, dict[str, Any], str]] = []
  if canonical_data is not None and canonical_path:
    full_result = canonical_data.get("assetsAstral")
    top_ts = _timestamp(
      canonical_data.get("updatedAt") or canonical_data.get("civitaiCheckedAt")
    )
    if isinstance(full_result, dict):
      result = copy.deepcopy(full_result)
      result["file"] = file
      base_ts = _timestamp(result.get("refreshedAt") or result.get("cachedAt"))
      if top_ts > base_ts + 0.0005:
        fallback = _fallback_result_from_nb_data(file, canonical_data)
        fallback["refreshedAt"] = int(top_ts)
        result = _merge_results(fallback, result)
        timestamp = top_ts
      else:
        timestamp = max(base_ts, top_ts)
      candidates.append((timestamp, result, canonical_path))
    else:
      fallback = _fallback_result_from_nb_data(file, canonical_data)
      timestamp = top_ts or _timestamp(fallback.get("refreshedAt"))
      if timestamp:
        fallback["refreshedAt"] = int(timestamp)
      candidates.append((timestamp, fallback, canonical_path))
  if launcher_data is not None and launcher_path:
    launcher_result = _result_from_launcher_data(file, path, launcher_data)
    launcher_ts = _timestamp(launcher_data.get("updatedAt")) or _timestamp(
      launcher_result.get("refreshedAt")
    )
    candidates.append((launcher_ts, launcher_result, launcher_path))

  candidates.sort(key=lambda item: item[0], reverse=True)
  _primary_ts, result, primary_path = candidates[0]
  for _timestamp_value, older, _older_path in candidates[1:]:
    result = _merge_results(result, older)
  newest_ts = max(candidate[0] for candidate in candidates)
  updated_at = _iso_timestamp(newest_ts) if newest_ts else ""
  if not updated_at:
    updated_at = str(
      (canonical_data or {}).get("updatedAt")
      or (canonical_data or {}).get("civitaiCheckedAt")
      or ""
    )
  preview = find_lora_preview(path)
  return _attach_cache_metadata(
    result,
    file=file,
    sidecar_path=primary_path,
    preview=preview,
    updated_at=updated_at,
  )


def _write_bytes_atomic(path: str, payload: bytes) -> None:
  directory = os.path.dirname(path)
  os.makedirs(directory, exist_ok=True)
  descriptor, temporary = tempfile.mkstemp(
    prefix=f".{os.path.basename(path)}.",
    suffix=".tmp",
    dir=directory,
  )
  try:
    with os.fdopen(descriptor, "wb") as handle:
      handle.write(payload)
      handle.flush()
      os.fsync(handle.fileno())
    os.replace(temporary, path)
  finally:
    if os.path.exists(temporary):
      os.remove(temporary)


def _write_json_atomic(path: str, payload: dict[str, Any]) -> None:
  directory = os.path.dirname(path)
  os.makedirs(directory, exist_ok=True)
  descriptor, temporary = tempfile.mkstemp(
    prefix=f".{os.path.basename(path)}.",
    suffix=".tmp",
    dir=directory,
  )
  try:
    with os.fdopen(descriptor, "w", encoding="utf-8", newline="\n") as handle:
      json.dump(
        payload,
        handle,
        ensure_ascii=False,
        indent=2,
        sort_keys=True,
      )
      handle.write("\n")
      handle.flush()
      os.fsync(handle.fileno())
    os.replace(temporary, path)
  finally:
    if os.path.exists(temporary):
      os.remove(temporary)


def _sidecar_for_write(path: str) -> tuple[str, dict[str, Any]]:
  existing_path, existing_data = _read_sidecar(path)
  if existing_path and existing_data is not None:
    return existing_path, existing_data
  standard_path = sidecar_candidates(path)[0]
  if not os.path.exists(standard_path):
    return standard_path, {}
  return sidecar_candidates(path)[1], {}


def _flatten_for_jpeg(image: Image.Image) -> Image.Image:
  if image.mode in {"RGBA", "LA", "P"}:
    rgba = image.convert("RGBA")
    background = Image.new("RGB", rgba.size, (255, 255, 255))
    background.paste(rgba, mask=rgba.getchannel("A"))
    return background
  return image.convert("RGB")


def _store_launcher_cover(path: str, data: bytes, extension: str) -> str:
  target = f"{os.path.abspath(path)}.jpeg"
  if extension in {".jpg", ".jpeg"}:
    _write_bytes_atomic(target, data)
    return target
  try:
    with Image.open(io.BytesIO(data)) as image:
      converted = _flatten_for_jpeg(image)
      converted.thumbnail(
        (LAUNCHER_PREVIEW_MAX_SIDE, LAUNCHER_PREVIEW_MAX_SIDE)
      )
      buffer = io.BytesIO()
      converted.save(
        buffer,
        format="JPEG",
        quality=LAUNCHER_PREVIEW_JPEG_QUALITY,
        optimize=True,
      )
    _write_bytes_atomic(target, buffer.getvalue())
    return target
  except Exception as error:
    print(
      "[ComfyUI-Astral-Manage] Unable to convert Launcher cover to JPEG: "
      f"{error}"
    )
    raise


def _ensure_launcher_cover(path: str, preview: str | None) -> str | None:
  if not preview:
    return None
  absolute_path = os.path.abspath(path)
  absolute_preview = os.path.abspath(preview)
  existing = f"{absolute_path}.jpeg"
  try:
    preview_mtime = os.stat(absolute_preview).st_mtime_ns
  except OSError:
    preview_mtime = 0
  if os.path.isfile(existing):
    if absolute_preview == existing:
      return existing
    try:
      if os.stat(existing).st_mtime_ns >= preview_mtime:
        return existing
    except OSError:
      pass
  extension = os.path.splitext(absolute_preview)[1].casefold()
  if extension not in PREVIEW_EXTENSIONS:
    return preview
  try:
    with open(absolute_preview, "rb") as handle:
      data = handle.read()
    return _store_launcher_cover(path, data, extension)
  except Exception as error:
    print(
      "[ComfyUI-Astral-Manage] Unable to mirror the preview for the Launcher: "
      f"{error}"
    )
    return preview


def _download_preview(
  path: str,
  url: str,
  downloader: Callable[[str], tuple[bytes, str]] | None,
) -> tuple[str, str | None]:
  value = str(url or "").strip()
  if not value:
    return None, None
  download = downloader or download_thumbnail_image
  data, extension = download(value)
  extension = extension.casefold()
  if extension not in PREVIEW_EXTENSIONS:
    raise ValueError("Downloaded thumbnail format is not supported")
  target = f"{_stem(path)}.preview{extension}"
  _write_bytes_atomic(target, data)
  for other_extension in PREVIEW_EXTENSIONS:
    if other_extension == extension:
      continue
    stale = f"{_stem(path)}.preview{other_extension}"
    if os.path.isfile(stale):
      try:
        os.remove(stale)
      except OSError:
        pass
  launcher_cover = None
  try:
    launcher_cover = _store_launcher_cover(path, data, extension)
  except Exception as error:
    print(
      "[ComfyUI-Astral-Manage] Unable to save Launcher cover locally: "
      f"{error}"
    )
  return target, launcher_cover


def _plain_description(value: Any) -> str:
  text = html.unescape(str(value or ""))
  text = re.sub(r"(?i)<br\s*/?>", "\n", text)
  text = re.sub(r"(?i)</(?:p|div|li|h[1-6]|tr)>", "\n", text)
  text = re.sub(r"<[^>]+>", " ", text)
  text = text.replace("\xa0", " ").replace("\r\n", "\n").replace("\r", "\n")
  lines = [" ".join(line.split()) for line in text.split("\n")]
  return "\n".join(line for line in lines if line)


def _primary_source_info(
  sources: dict[str, Any],
  file: str,
  path: str,
  existing_launcher: dict[str, Any],
) -> tuple[str, str, str]:
  for source_name in LAUNCHER_SOURCE_ORDER:
    source = sources.get(source_name)
    if not isinstance(source, dict) or not source.get("ok"):
      continue
    url = str(source.get("url") or "").strip()
    candidates = (
      source.get("candidates")
      if isinstance(source.get("candidates"), list)
      else []
    )
    if not url and candidates and isinstance(candidates[0], dict):
      url = str(candidates[0].get("url") or "").strip()
    if not url:
      continue
    title = ""
    if source_name == "civitai":
      title = str(source.get("name") or "").strip()
    elif candidates:
      primary = next(
        (
          candidate
          for candidate in candidates
          if isinstance(candidate, dict)
          and candidate.get("matchType") == "sha256"
        ),
        None,
      )
      if not isinstance(primary, dict):
        primary = candidates[0] if isinstance(candidates[0], dict) else {}
      title = str(primary.get("name") or primary.get("id") or "").strip()
    if not title:
      title = os.path.basename(_stem(path)) or file
    return source_name, url, title
  if isinstance(existing_launcher, dict) and existing_launcher.get("sourceSite"):
    source_object = (
      existing_launcher.get("source")
      if isinstance(existing_launcher.get("source"), dict)
      else {}
    )
    return (
      str(existing_launcher.get("sourceSite") or "").strip().casefold(),
      str(
        existing_launcher.get("modelUrl") or source_object.get("url") or ""
      ).strip(),
      str(source_object.get("title") or "").strip(),
    )
  return "", "", ""


def _persist_launcher_sidecar(
  *,
  file: str,
  path: str,
  existing_launcher: dict[str, Any],
  sources: dict[str, Any],
  triggers: list[str],
  recommendation: dict[str, Any] | None,
  recommendation_text: str,
  base_model: Any,
  description: str,
  preview: str | None,
  civitai_url: str,
  refreshed_at: float,
) -> None:
  has_successful_source = any(
    isinstance(source, dict) and source.get("ok")
    for source in sources.values()
  )
  if not (
    has_successful_source
    or triggers
    or recommendation
    or preview
    or existing_launcher
  ):
    return
  site, url, title = _primary_source_info(
    sources,
    file,
    path,
    existing_launcher,
  )
  preview_relative = _models_relative(preview) if preview else ""
  existing_preview = (
    str(existing_launcher.get("previewImage") or "").strip()
    or str(existing_launcher.get("previewFile") or "").strip()
  )
  if not preview_relative:
    preview_relative = existing_preview
  existing_source = (
    existing_launcher.get("source")
    if isinstance(existing_launcher.get("source"), dict)
    else {}
  )
  if not site:
    site = str(existing_launcher.get("sourceSite") or "").strip().casefold()
  if not url:
    url = str(
      existing_launcher.get("modelUrl") or existing_source.get("url") or ""
    ).strip()
  if not title:
    title = str(existing_source.get("title") or "").strip()
  launcher_civitai_url = civitai_url or str(
    existing_launcher.get("civitaiUrl") or ""
  ).strip()
  payload = dict(existing_launcher)
  payload.update(
    {
      "name": os.path.basename(path),
      "triggerWords": ", ".join(triggers),
      "recommendedWeight": (
        recommendation_text
        or str(existing_launcher.get("recommendedWeight") or "").strip()
        or ""
      ),
      "baseModel": base_model or "",
      "description": _plain_description(description),
      "favorite": bool(existing_launcher.get("favorite", False)),
      "tags": (
        list(existing_launcher.get("tags"))
        if isinstance(existing_launcher.get("tags"), list)
        else []
      ),
      "previewFile": preview_relative,
      "previewImage": preview_relative,
      "civitaiUrl": launcher_civitai_url,
      "modelUrl": url,
      "sourceSite": site,
      "source": (
        {"site": site, "url": url, "title": title}
        if site and url
        else existing_source
      ),
      "updatedAt": int(refreshed_at * 1000),
    }
  )
  _write_json_atomic(launcher_sidecar_path(path), payload)


def persist_lora_source_result(
  file: str,
  path: str,
  result: dict[str, Any],
  *,
  downloader: Callable[[str], tuple[bytes, str]] | None = None,
) -> dict[str, Any]:
  sidecar_path, existing = _sidecar_for_write(path)
  _launcher_path, existing_launcher = _read_launcher_sidecar(path)
  existing_launcher = existing_launcher or {}
  previous_full = load_lora_source_cache(file, path) or {}
  current_sources = (
    result.get("sources")
    if isinstance(result.get("sources"), dict)
    else {}
  )
  previous_sources = (
    previous_full.get("sources")
    if isinstance(previous_full.get("sources"), dict)
    else {}
  )
  if not previous_sources:
    previous_result = existing.get("assetsAstral")
    if isinstance(previous_result, dict) and isinstance(
      previous_result.get("sources"), dict
    ):
      previous_sources = previous_result["sources"]

  merged_sources = dict(current_sources)
  preserved_sources: list[str] = []
  for source_name in ("civitai", "huggingface", "modelscope"):
    current_source = (
      current_sources.get(source_name)
      if isinstance(current_sources.get(source_name), dict)
      else {}
    )
    previous_source = (
      previous_sources.get(source_name)
      if isinstance(previous_sources.get(source_name), dict)
      else {}
    )
    if not current_source.get("ok") and previous_source.get("ok"):
      merged_sources[source_name] = copy.deepcopy(previous_source)
      preserved_sources.append(source_name)

  refreshed_at = float(result.get("refreshedAt") or time.time())
  updated_at = _iso_timestamp(refreshed_at)
  storage_result = copy.deepcopy(result)
  storage_result["sources"] = merged_sources
  aggregate = aggregate_model_info(merged_sources)
  for key in (
    "recommendedStrength",
    "recommendedStrengthSource",
    "triggers",
    "triggersSource",
    "thumbnailUrl",
    "thumbnailSource",
  ):
    storage_result[key] = copy.deepcopy(aggregate.get(key))
  storage_result["lastRefreshAttempt"] = {
    "refreshedAt": int(refreshed_at),
    "sources": {
      source_name: {
        "ok": bool(source.get("ok")),
        "error": source.get("error"),
      }
      for source_name, source in current_sources.items()
      if isinstance(source, dict)
    },
  }
  if preserved_sources:
    result["preservedCachedSources"] = preserved_sources
    storage_result["preservedCachedSources"] = preserved_sources
  if not any(
    isinstance(source, dict) and source.get("ok")
    for source in current_sources.values()
  ) and previous_full:
    for key in (
      "recommendedStrength",
      "recommendedStrengthSource",
      "triggers",
      "triggersSource",
      "thumbnailUrl",
      "thumbnailSource",
    ):
      if previous_full.get(key) and not storage_result.get(key):
        storage_result[key] = copy.deepcopy(previous_full[key])

  previous_result = (
    existing.get("assetsAstral")
    if isinstance(existing.get("assetsAstral"), dict)
    else {}
  )
  previous_thumbnail_url = str(
    previous_result.get("thumbnailUrl")
    or previous_full.get("thumbnailUrl")
    or ""
  ).strip()
  thumbnail_url = str(storage_result.get("thumbnailUrl") or "").strip()
  preview_source_url = str(existing.get("previewSourceUrl") or "").strip()
  existing_preview = find_lora_preview(path)
  preview = existing_preview
  launcher_cover: str | None = None
  downloaded_url = ""
  if thumbnail_url and (
    not existing_preview
    or thumbnail_url != previous_thumbnail_url
    or thumbnail_url != preview_source_url
  ):
    try:
      preview, launcher_cover = _download_preview(
        path,
        thumbnail_url,
        downloader,
      )
      downloaded_url = thumbnail_url
    except Exception as error:
      print(
        "[ComfyUI-Astral-Manage] Unable to save LoRA preview locally: "
        f"{error}"
      )
      preview = find_lora_preview(path) or existing_preview
  if preview and not launcher_cover:
    try:
      launcher_cover = _ensure_launcher_cover(path, preview)
    except Exception as error:
      print(
        "[ComfyUI-Astral-Manage] Unable to prepare Launcher cover: "
        f"{error}"
      )
  launcher_preview = launcher_cover or preview

  merged_sources = storage_result["sources"]
  civitai = (
    merged_sources.get("civitai")
    if isinstance(merged_sources.get("civitai"), dict)
    else {}
  )
  civitai_ok = bool(civitai.get("ok"))
  triggers = normalize_trigger_words(storage_result.get("triggers"))
  recommendation = (
    storage_result.get("recommendedStrength")
    if isinstance(storage_result.get("recommendedStrength"), dict)
    else None
  )
  recommendation_text = (
    str(recommendation.get("text") or "").strip() if recommendation else ""
  )
  base_model = (
    civitai.get("baseModel")
    or existing.get("baseModel")
    or existing_launcher.get("baseModel")
    or None
  )
  description = (
    str(civitai.get("description") or "").strip()
    or str(existing.get("description") or "").strip()
    or str(existing_launcher.get("description") or "").strip()
  )
  source_urls = {
    name: source.get("url")
    for name, source in merged_sources.items()
    if isinstance(source, dict) and source.get("url")
  }

  full_result = copy.deepcopy(storage_result)
  for ephemeral_key in (
    "cache",
    "cachedAt",
    "thumbnailLocalUrl",
    "thumbnailLocalFile",
  ):
    full_result.pop(ephemeral_key, None)
  payload = dict(existing)
  payload.update(
    {
      "name": os.path.basename(path),
      "triggerWords": ", ".join(triggers),
      "recommendedWeight": (
        recommendation_text
        or str(existing.get("recommendedWeight") or "").strip()
        or str(existing_launcher.get("recommendedWeight") or "").strip()
      ),
      "baseModel": base_model,
      "description": description,
      "previewImage": preview or "",
      "previewType": "image" if preview else "",
      "previewVideo": existing.get("previewVideo") or "",
      "civitaiUrl": civitai.get("url") or "",
      "civitaiModelId": civitai.get("modelId"),
      "civitaiVersionId": civitai.get("modelVersionId"),
      "civitaiVersionName": civitai.get("versionName") or "",
      "civitaiStatus": "matched" if civitai_ok else "failed",
      "civitaiCheckedAt": updated_at,
      "civitaiError": (
        ""
        if civitai_ok
        else str(civitai.get("error") or "")
      ),
      "sourceUrls": source_urls,
      "updatedAt": updated_at,
      "assetsAstral": full_result,
    }
  )
  if downloaded_url:
    payload["previewSourceUrl"] = downloaded_url
  _write_json_atomic(sidecar_path, payload)
  _persist_launcher_sidecar(
    file=file,
    path=path,
    existing_launcher=existing_launcher,
    sources=merged_sources,
    triggers=triggers,
    recommendation=recommendation,
    recommendation_text=recommendation_text,
    base_model=base_model,
    description=description,
    preview=launcher_preview,
    civitai_url=str(civitai.get("url") or "") if civitai_ok else "",
    refreshed_at=refreshed_at,
  )
  return _attach_cache_metadata(
    storage_result,
    file=file,
    sidecar_path=sidecar_path,
    preview=preview,
    updated_at=updated_at,
  )
