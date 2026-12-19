from __future__ import annotations

import ctypes
import hashlib
import os
import re
import shutil
import stat
from collections.abc import Iterable, Mapping
from typing import Any


NON_MODEL_CATEGORIES = {"custom_nodes", "datasets"}
SKIPPED_DIRECTORIES = {".git", "node_modules", "__pycache__"}
MODEL_EXTENSIONS = {
  ".bin",
  ".ckpt",
  ".gguf",
  ".onnx",
  ".pkl",
  ".pt",
  ".pt2",
  ".pth",
  ".safetensors",
  ".sft",
}
CHENYU_MODEL_ROOTS_ENV = "ASTRAL_CHENYU_MODEL_ROOTS"
DEFAULT_CHENYU_MODEL_ROOTS = (
  "/chenyudata/ComfyUI/models",
  "/poddata/ComfyUI/models",
  "/usrdata/chenyu/ComfyUI/models",
  # Standard Comfy-Org model packages are checked out below this directory.
  # Each package contains its own model category directories, for example
  # /chenyudata/Other/Comfy-Org/Qwen-Image-2.1/text_encoders/*.safetensors.
  "/chenyudata/Other/Comfy-Org",
)
CHENYU_SYMLINK_TARGET_ROOTS_ENV = "ASTRAL_CHENYU_SYMLINK_TARGET_ROOTS"
DEFAULT_CHENYU_SYMLINK_TARGET_ROOTS = (
  "/chenyudata/ComfyUI/models",
  "/poddata/ComfyUI/models",
  "/usrdata/chenyu/ComfyUI/models",
  "/chenyudata/Other/Comfy-Org",
  "/mnt/chenyu-nvme/Other/Comfy-Org",
  "/chenyudata/xxh128",
  "/chenyudata/sha256",
)
FOF_ALLOWUNDO = 0x0040
FOF_NOCONFIRMATION = 0x0010
FOF_NOERRORUI = 0x0400
FOF_SILENT = 0x0004


class ModelPathError(ValueError):
  pass


class RecycleBinError(OSError):
  pass


def _path_inside(root: str, target: str) -> bool:
  try:
    root = os.path.normcase(os.path.realpath(root))
    target = os.path.normcase(os.path.realpath(target))
    return os.path.commonpath((root, target)) == root
  except (OSError, ValueError):
    return False


def _chenyu_symlink_target_roots() -> tuple[str, ...]:
  configured = os.environ.get(CHENYU_SYMLINK_TARGET_ROOTS_ENV, "").strip()
  candidates = (
    configured.split(os.pathsep)
    if configured
    else list(DEFAULT_CHENYU_SYMLINK_TARGET_ROOTS)
  )
  roots: list[str] = []
  for candidate in candidates:
    value = str(candidate or "").strip()
    if not value:
      continue
    roots.append(
      os.path.abspath(os.path.expanduser(value))
    )
  return tuple(roots)


def _trusted_cheny_model_symlink_info(
  path: str,
  target_roots: tuple[str, ...] | None = None,
  allowed_extensions: set[str] | None = None,
) -> os.stat_result | None:
  """Return target stat data for a safe, already-mounted Chenyu model link.

  Only read-only discovery uses this helper. The link must already exist,
  resolve to a regular file below explicitly trusted Chenyu storage, and (when
  supplied) use an allowed model extension. Broken links, directory links,
  and links escaping the trusted storage roots are ignored.
  """

  if allowed_extensions is not None:
    extension = os.path.splitext(path)[1].lower()
    if extension not in allowed_extensions:
      return None
  try:
    link_info = os.lstat(path)
  except OSError:
    return None
  if not stat.S_ISLNK(link_info.st_mode):
    return None
  try:
    info = os.stat(path)
  except OSError:
    return None
  if not stat.S_ISREG(info.st_mode):
    return None
  roots = (
    _chenyu_symlink_target_roots()
    if target_roots is None
    else target_roots
  )
  target = os.path.realpath(path)
  if not any(_path_inside(root, target) for root in roots):
    return None
  return info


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


def native_model_identifier(value: str) -> str:
  """Return a normalized relative model name using the server OS separator."""
  return normalize_relative_path(value).replace("/", os.sep)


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


MODEL_CATEGORY_ALIASES = {
  "checkpoint": ("checkpoints",),
  "checkpoints": ("checkpoints",),
  "clip": ("text_encoders", "clip"),
  "clip_vision": ("clip_vision",),
  "controlnet": ("controlnet",),
  "diffusion_models": ("diffusion_models", "unet"),
  "loras": ("loras",),
  "model_patches": ("model_patches",),
  "style_models": ("style_models",),
  "text_encoders": ("text_encoders", "clip"),
  "unet": ("diffusion_models", "unet"),
  "upscale_models": ("upscale_models",),
  "vae": ("vae",),
  "vae_approx": ("vae_approx",),
}

KNOWN_MODEL_CATEGORY_DIRECTORIES = frozenset(
  alias.casefold()
  for aliases in MODEL_CATEGORY_ALIASES.values()
  for alias in aliases
)


def _related_model_categories(values: Any) -> set[str]:
  related: set[str] = set()
  if not isinstance(values, (list, tuple, set)):
    return related
  for value in values:
    name = str(value or "").strip()
    if not name:
      continue
    key = name.casefold()
    related.add(key)
    related.update(
      alias.casefold()
      for alias in MODEL_CATEGORY_ALIASES.get(key, ())
    )
  return related


def _sha256_hint(value: Any) -> str:
  candidate = str(value or "").strip().lower()
  return candidate if re.fullmatch(r"[0-9a-f]{64}", candidate) else ""


def _public_missing_candidate(item: dict[str, Any]) -> dict[str, Any]:
  return {
    "category": item["category"],
    "rootIndex": item["rootIndex"],
    "rootPath": item["rootPath"],
    "relativePath": item["relativePath"],
    "nativePath": native_model_identifier(item["relativePath"]),
    "absolutePath": item["absolutePath"],
    "name": item["name"],
    "size": item["size"],
    "modified": item["modified"],
  }


def _dedupe_model_candidates(
  items: Iterable[dict[str, Any]],
) -> list[dict[str, Any]]:
  candidates: list[dict[str, Any]] = []
  seen: set[tuple[str, str]] = set()
  for item in items:
    key = (
      str(item["category"]).casefold(),
      str(item["relativePath"]).casefold(),
    )
    if key in seen:
      continue
    seen.add(key)
    candidates.append(_public_missing_candidate(item))
  candidates.sort(
    key=lambda item: (
      item["category"].casefold(),
      item["relativePath"].casefold(),
    )
  )
  return candidates


def resolve_missing_model_files(
  categories: list[dict[str, Any]],
  requests: list[dict[str, Any]],
) -> dict[str, Any]:
  """Resolve missing ComfyUI combo values against files in the local model roots.

  This function is read-only. A request may carry a SHA256 and size copied from
  workflow metadata; when present, the hash is authoritative. Without a hash,
  an exact relative path wins, otherwise same-name files are returned as
  confirmable candidates.
  """

  if not isinstance(requests, list) or not requests:
    raise ModelPathError("Provide at least one missing model")
  if len(requests) > 500:
    raise ModelPathError("At most 500 missing models can be checked at a time")

  local_files = list(_iter_configured_files(categories))
  category_names = {
    str(category["name"]).casefold(): str(category["name"])
    for category in categories
  }
  digest_cache: dict[str, str] = {}
  failed_paths: set[str] = set()
  hashed_paths: set[str] = set()

  def hash_file(item: dict[str, Any]) -> str:
    path = str(item["absolutePath"])
    if path in digest_cache:
      return digest_cache[path]
    if path in failed_paths:
      return ""
    try:
      digest = _sha256(path)
    except OSError:
      failed_paths.add(path)
      return ""
    digest_cache[path] = digest
    hashed_paths.add(path)
    return digest

  results: list[dict[str, Any]] = []
  for index, raw_request in enumerate(requests):
    if not isinstance(raw_request, dict):
      raise ModelPathError("Invalid missing model request item format")
    key = str(raw_request.get("key", index))
    value = str(raw_request.get("value", "")).strip()
    if not value:
      raise ModelPathError("Missing model name cannot be empty")
    try:
      normalized_value = normalize_relative_path(value)
    except ModelPathError:
      normalized_value = ""

    related_categories = _related_model_categories(
      raw_request.get("categories")
    )
    selected_categories = {
      category_names[name]
      for name in related_categories
      if name in category_names
    }
    scope_fallback = bool(related_categories and not selected_categories)
    if selected_categories:
      pool = [
        item
        for item in local_files
        if item["category"] in selected_categories
      ]
    else:
      pool = list(local_files)

    basename = (
      normalized_value.rpartition("/")[2].casefold()
      if normalized_value
      else value.replace("\\", "/").rpartition("/")[2].casefold()
    )
    same_name = [
      item
      for item in pool
      if str(item["name"]).casefold() == basename
    ]
    expected_hash = _sha256_hint(
      raw_request.get("sha256") or raw_request.get("hash")
    )
    expected_size = max(0, int(raw_request.get("size") or 0))

    result: dict[str, Any] = {
      "key": key,
      "value": value,
      "requestedCategories": sorted(related_categories),
      "scopeFallback": scope_fallback,
      "hashHint": expected_hash,
      "sizeHint": expected_size,
      "via": "",
      "state": "missing",
      "candidates": [],
      "rejectedCandidates": [],
    }

    if expected_hash:
      hash_pool = (
        [
          item
          for item in pool
          if int(item["size"]) == expected_size
        ]
        if expected_size > 0
        else pool
      )
      same_name_paths = {
        str(item["absolutePath"]).casefold()
        for item in same_name
      }
      hash_pool.sort(
        key=lambda item: (
          str(item["absolutePath"]).casefold() not in same_name_paths,
          item["category"].casefold(),
          item["relativePath"].casefold(),
        )
      )
      hash_matches: list[dict[str, Any]] = []
      for item in hash_pool:
        if hash_file(item) == expected_hash:
          hash_matches.append(item)
      if hash_matches:
        result["candidates"] = _dedupe_model_candidates(hash_matches)
        result["state"] = "match"
        result["via"] = "sha256"
      else:
        result["state"] = "conflict" if same_name else "missing"
        result["via"] = "sha256"
        result["rejectedCandidates"] = _dedupe_model_candidates(same_name)
      results.append(result)
      continue

    exact_path = []
    if normalized_value:
      wanted_path = normalized_value.casefold()
      exact_path = [
        item
        for item in same_name
        if str(item["relativePath"]).casefold() == wanted_path
      ]
    if exact_path:
      result["candidates"] = _dedupe_model_candidates(exact_path)
      result["state"] = "match"
      result["via"] = "path"
    elif len(same_name) == 1:
      result["candidates"] = _dedupe_model_candidates(same_name)
      result["state"] = "candidate"
      result["via"] = "name"
    elif len(same_name) > 1:
      result["candidates"] = _dedupe_model_candidates(same_name)
      result["state"] = "ambiguous"
      result["via"] = "name"
    results.append(result)

  return {
    "results": results,
    "scannedFiles": len(local_files),
    "hashedFiles": len(hashed_paths),
    "failedHashFiles": len(failed_paths),
  }


def _chenyu_direct_category_directory(
  directory: str,
  entries: Iterable[os.DirEntry[str]] | None = None,
) -> bool:
  """Return whether a directory directly contains a known model category."""
  try:
    scanned = entries if entries is not None else os.scandir(directory)
  except OSError:
    return False
  try:
    for entry in scanned:
      if entry.name.casefold() not in KNOWN_MODEL_CATEGORY_DIRECTORIES:
        continue
      if entry.is_symlink() or not entry.is_dir(follow_symlinks=False):
        continue
      child = os.path.join(directory, entry.name)
      if _path_is_within(directory, child):
        return True
  finally:
    if entries is None:
      scanned.close()
  return False


def _chenyu_package_directories(root: str) -> list[str]:
  """Find one level of Comfy-Org package checkouts below ``root``.

  The real Chenyu image keeps model families under
  ``/chenyudata/Other/Comfy-Org/<package>/<category>/<file>``. Only direct,
  non-symlink package directories that contain a known category directory are
  accepted, so discovery stays bounded and never walks an arbitrary tree.
  """
  packages: list[str] = []
  try:
    entries = sorted(os.scandir(root), key=lambda entry: entry.name.casefold())
  except OSError:
    return packages
  for entry in entries:
    if (
      entry.name in SKIPPED_DIRECTORIES
      or entry.name.startswith(".")
      or entry.is_symlink()
      or not entry.is_dir(follow_symlinks=False)
    ):
      continue
    package_path = _absolute_path(entry.path)
    if not _path_is_within(root, package_path):
      continue
    if _chenyu_direct_category_directory(package_path):
      packages.append(package_path)
  return packages


def _chenyu_canonical_roots(
  roots: Iterable[str] | None = None,
) -> list[dict[str, Any]]:
  if roots is None:
    configured = os.environ.get(CHENYU_MODEL_ROOTS_ENV, "").strip()
    candidates = (
      configured.split(os.pathsep)
      if configured
      else list(DEFAULT_CHENYU_MODEL_ROOTS)
    )
  else:
    candidates = [str(root) for root in roots if str(root or "").strip()]

  result: list[dict[str, Any]] = []
  seen: set[tuple[int, int]] = set()

  def add_pool(configured_root: str, pool_path: str) -> None:
    real_path = os.path.realpath(pool_path)
    try:
      info = os.stat(real_path)
    except OSError:
      return
    if not os.path.isdir(real_path):
      return
    identity = (info.st_dev, info.st_ino)
    if identity in seen:
      return
    seen.add(identity)
    result.append(
      {
        "index": len(result),
        "path": real_path,
        "configuredPath": configured_root,
        "identity": identity,
      }
    )

  for raw_root in candidates:
    root = _absolute_path(str(raw_root).strip())
    if not root or not os.path.isdir(root):
      continue
    real_root = os.path.realpath(root)
    if _chenyu_direct_category_directory(real_root):
      add_pool(root, real_root)
      continue
    packages = _chenyu_package_directories(real_root)
    if packages:
      for package_path in packages:
        add_pool(root, package_path)
    else:
      # Preserve the previous behaviour for an existing but currently empty
      # canonical model root.
      add_pool(root, real_root)
  return result


def _ordered_chenyu_categories(
  categories: list[dict[str, Any]],
  related: set[str],
  raw_order: list[str],
) -> list[dict[str, Any]]:
  selected = (
    [
      category
      for category in categories
      if str(category["name"]).casefold() in related
    ]
    if related
    else list(categories)
  )
  if not selected:
    selected = list(categories)
  raw_rank = {
    name: index
    for index, name in reversed(list(enumerate(raw_order)))
  }

  def rank(category: dict[str, Any]) -> tuple[int, int, str]:
    name = str(category["name"]).casefold()
    if name in raw_rank:
      return (0, raw_rank[name], name)
    return (1, 0, name)

  return sorted(selected, key=rank)


def _chenyu_exposure_target(
  categories: list[dict[str, Any]],
  extension: str,
) -> tuple[dict[str, Any], dict[str, Any]] | None:
  for category in categories:
    allowed = set(category.get("extensions") or ())
    if allowed and extension not in allowed:
      continue
    for root in category.get("roots") or ():
      if root.get("exists") and root.get("registered") is not False:
        return category, root
  return None


def _build_chenyu_model_index(
  selected_categories: list[dict[str, Any]],
  related: set[str],
  pools: list[dict[str, Any]],
) -> dict[str, Any]:
  visible_by_name: dict[str, list[dict[str, Any]]] = {}
  visible_identities: set[tuple[int, int]] = set()
  seen_visible_paths: set[tuple[str, int, str]] = set()
  visible_count = 0
  trusted_symlink_roots = _chenyu_symlink_target_roots()

  for category in selected_categories:
    allowed_extensions = set(
      category.get("extensions") or MODEL_EXTENSIONS
    )
    for root in category.get("roots") or ():
      if not root.get("exists"):
        continue
      base = os.path.abspath(root["path"])
      if not os.path.isdir(base):
        continue
      for directory, subdirectories, filenames in os.walk(
        base,
        followlinks=False,
      ):
        retained: list[str] = []
        for name in subdirectories:
          full_path = os.path.join(directory, name)
          if name in SKIPPED_DIRECTORIES or os.path.islink(full_path):
            continue
          if not _path_is_within(base, full_path):
            continue
          retained.append(name)
        retained.sort()
        subdirectories[:] = retained
        for filename in sorted(filenames):
          extension = os.path.splitext(filename)[1].lower()
          if extension not in allowed_extensions:
            continue
          full_path = os.path.join(directory, filename)
          info = _trusted_cheny_model_symlink_info(
            full_path,
            trusted_symlink_roots,
            allowed_extensions,
          )
          if info is None:
            continue
          relative_path = os.path.relpath(full_path, base).replace(
            "\\",
            "/",
          )
          relative_key = relative_path.casefold()
          visible_key = (
            str(category["name"]).casefold(),
            int(root["index"]),
            relative_key,
          )
          if visible_key in seen_visible_paths:
            continue
          seen_visible_paths.add(visible_key)
          item = {
            "category": category["name"],
            "rootIndex": root["index"],
            "rootPath": root["path"],
            "relativePath": relative_path,
            "absolutePath": os.path.abspath(full_path),
            "name": filename,
            "size": info.st_size,
            "modified": info.st_mtime,
            "canonicalPath": os.path.realpath(full_path),
            "identity": (info.st_dev, info.st_ino),
            "needsLink": False,
          }
          visible_by_name.setdefault(filename.casefold(), []).append(item)
          visible_identities.add(item["identity"])
          visible_count += 1

  canonical_by_name: dict[str, list[dict[str, Any]]] = {}
  seen_canonical_identities: set[tuple[int, int]] = set()
  canonical_count = 0
  repository_scanned_count = 0
  canonical_names = sorted(
    related
    or {
      str(category["name"]).casefold()
      for category in selected_categories
    }
  )

  for pool in pools:
    try:
      pool_entries = {
        entry.name.casefold(): entry.name
        for entry in os.scandir(pool["path"])
        if entry.is_dir(follow_symlinks=False)
        and not entry.is_symlink()
      }
    except OSError:
      continue
    for wanted_category in canonical_names:
      actual_name = pool_entries.get(wanted_category)
      if not actual_name:
        continue
      base = os.path.join(pool["path"], actual_name)
      for directory, subdirectories, filenames in os.walk(
        base,
        followlinks=False,
      ):
        retained = []
        for name in subdirectories:
          full_path = os.path.join(directory, name)
          if name in SKIPPED_DIRECTORIES or os.path.islink(full_path):
            continue
          if not _path_is_within(base, full_path):
            continue
          retained.append(name)
        retained.sort()
        subdirectories[:] = retained
        for filename in sorted(filenames):
          extension = os.path.splitext(filename)[1].lower()
          if extension not in MODEL_EXTENSIONS:
            continue
          full_path = os.path.join(directory, filename)
          try:
            info = os.stat(full_path, follow_symlinks=False)
          except OSError:
            continue
          if not stat.S_ISREG(info.st_mode):
            continue
          repository_scanned_count += 1
          identity = (info.st_dev, info.st_ino)
          if (
            identity in visible_identities
            or identity in seen_canonical_identities
          ):
            continue
          target = _chenyu_exposure_target(
            selected_categories,
            extension,
          )
          if target is None:
            continue
          exposure_category, exposure_root = target
          seen_canonical_identities.add(identity)
          relative_path = os.path.relpath(full_path, base).replace(
            "\\",
            "/",
          )
          link_path = os.path.join(
            exposure_root["path"],
            *relative_path.split("/"),
          )
          if os.path.lexists(link_path):
            # Never propose or overwrite a path that already exists for a
            # different file. A valid matching link was already indexed above.
            continue
          item = {
            "category": exposure_category["name"],
            "rootIndex": exposure_root["index"],
            "rootPath": exposure_root["path"],
            "relativePath": relative_path,
            "absolutePath": os.path.abspath(full_path),
            "name": filename,
            "size": info.st_size,
            "modified": info.st_mtime,
            "canonicalPath": os.path.abspath(full_path),
            "canonicalCategory": actual_name,
            "canonicalRelativePath": relative_path,
            "sourcePool": pool["index"],
            "linkPath": os.path.abspath(link_path),
            "identity": identity,
            "needsLink": True,
          }
          canonical_by_name.setdefault(filename.casefold(), []).append(item)
          canonical_count += 1

  for items in visible_by_name.values():
    items.sort(
      key=lambda item: (
        str(item["category"]).casefold(),
        str(item["relativePath"]).casefold(),
      )
    )
  for items in canonical_by_name.values():
    items.sort(
      key=lambda item: (
        str(item["relativePath"]).casefold(),
        str(item["canonicalPath"]).casefold(),
      )
    )
  return {
    "visibleByName": visible_by_name,
    "canonicalByName": canonical_by_name,
    "visibleCount": visible_count,
    "canonicalCount": canonical_count,
    "repositoryScannedCount": repository_scanned_count,
  }


def _public_chenyu_candidate(item: dict[str, Any]) -> dict[str, Any]:
  candidate = _public_missing_candidate(item)
  candidate.update(
    {
      "source": "chenyu",
      "needsLink": bool(item.get("needsLink")),
      "canonicalPath": str(item.get("canonicalPath") or ""),
      "linkPath": str(item.get("linkPath") or ""),
    }
  )
  for key in ("sourcePool", "canonicalCategory", "canonicalRelativePath"):
    if key in item:
      candidate[key] = item[key]
  return candidate


def _dedupe_chenyu_candidates(
  items: Iterable[dict[str, Any]],
  *,
  prefer_visible: bool = False,
) -> list[dict[str, Any]]:
  candidates: list[dict[str, Any]] = []
  seen: set[tuple[str, str, str]] = set()
  for item in items:
    key = (
      str(item["category"]).casefold(),
      str(item["relativePath"]).casefold(),
      str(item.get("canonicalPath") or item["absolutePath"]).casefold(),
    )
    if key in seen:
      continue
    seen.add(key)
    candidates.append(_public_chenyu_candidate(item))
  candidates.sort(
    key=lambda item: (
      1 if prefer_visible and item["needsLink"] else 0,
      item["category"].casefold(),
      item["relativePath"].casefold(),
      item["canonicalPath"].casefold(),
    )
  )
  return candidates


def resolve_chenyu_missing_model_files(
  categories: list[dict[str, Any]],
  requests: list[dict[str, Any]],
  *,
  canonical_roots: Iterable[str] | None = None,
) -> dict[str, Any]:
  """Resolve missing models after the normal resolver has found nothing.

  Chenyu images expose models through symlinks under ComfyUI/models while the
  complete repository lives under /chenyudata. This read-only fallback indexes
  both exposed links and real files in the repository. A repository-only match
  is returned with ``needsLink=True``; creating a link is a separate explicit
  action handled by :func:`create_chenyu_model_link`.
  """

  if not isinstance(requests, list) or not requests:
    raise ModelPathError("Provide at least one missing model")
  if len(requests) > 500:
    raise ModelPathError("At most 500 missing models can be checked at a time")

  pools = _chenyu_canonical_roots(canonical_roots)
  index_cache: dict[
    tuple[tuple[str, ...], frozenset[str]],
    dict[str, Any],
  ] = {}
  results: list[dict[str, Any]] = []
  max_links = 0
  max_repository_files = 0
  max_repository_candidates = 0
  hash_cache: dict[tuple[int, int], tuple[str, str]] = {}

  def hash_record(item: dict[str, Any]) -> tuple[str, str]:
    identity = item["identity"]
    if identity in hash_cache:
      return hash_cache[identity]
    path = str(
      item.get("canonicalPath")
      if item.get("needsLink")
      else item["absolutePath"]
    )
    try:
      digest = _sha256(path)
      outcome = (digest, "")
    except OSError as error:
      outcome = ("", str(error))
    hash_cache[identity] = outcome
    return outcome

  for index, raw_request in enumerate(requests):
    if not isinstance(raw_request, dict):
      raise ModelPathError("Invalid missing model request item format")
    key = str(raw_request.get("key", index))
    value = str(raw_request.get("value", "")).strip()
    if not value:
      raise ModelPathError("Missing model name cannot be empty")
    try:
      normalized_value = normalize_relative_path(value)
    except ModelPathError:
      normalized_value = ""

    raw_categories = raw_request.get("categories")
    raw_order: list[str] = []
    if isinstance(raw_categories, (list, tuple, set)):
      for raw_name in raw_categories:
        name = str(raw_name or "").strip().casefold()
        if name and name not in raw_order:
          raw_order.append(name)
    related_categories = _related_model_categories(raw_categories)
    selected_categories = _ordered_chenyu_categories(
      categories,
      related_categories,
      raw_order,
    )
    scope_fallback = bool(
      related_categories
      and not any(
        str(category["name"]).casefold() in related_categories
        for category in categories
      )
    )
    expected_hash = _sha256_hint(
      raw_request.get("sha256") or raw_request.get("hash")
    )
    expected_size = max(0, int(raw_request.get("size") or 0))
    result: dict[str, Any] = {
      "key": key,
      "value": value,
      "requestedCategories": sorted(related_categories),
      "scopeFallback": scope_fallback,
      "hashHint": expected_hash,
      "sizeHint": expected_size,
      "via": "chenyu",
      "state": "missing",
      "candidates": [],
      "rejectedCandidates": [],
      "source": "chenyu",
    }

    if not pools:
      results.append(result)
      continue

    cache_key = (
      tuple(
        str(category["name"]).casefold()
        for category in selected_categories
      ),
      frozenset(related_categories),
    )
    if cache_key not in index_cache:
      index_cache[cache_key] = _build_chenyu_model_index(
        selected_categories,
        related_categories,
        pools,
      )
    model_index = index_cache[cache_key]
    max_links = max(max_links, int(model_index["visibleCount"]))
    max_repository_files = max(
      max_repository_files,
      int(model_index["repositoryScannedCount"]),
    )
    max_repository_candidates = max(
      max_repository_candidates,
      int(model_index["canonicalCount"]),
    )

    basename = (
      normalized_value.rpartition("/")[2].casefold()
      if normalized_value
      else value.replace("\\", "/").rpartition("/")[2].casefold()
    )
    visible_matches = list(
      model_index["visibleByName"].get(basename, ())
    )
    canonical_matches = list(
      model_index["canonicalByName"].get(basename, ())
    )

    all_same_name = visible_matches + canonical_matches
    if expected_hash:
      sized = [
        item
        for item in all_same_name
        if expected_size <= 0 or int(item["size"]) == expected_size
      ]
      matched_visible: list[dict[str, Any]] = []
      matched_canonical: list[dict[str, Any]] = []
      for item in sized:
        digest, _error = hash_record(item)
        if digest == expected_hash:
          if item.get("needsLink"):
            matched_canonical.append(item)
          else:
            matched_visible.append(item)
      if matched_visible or matched_canonical:
        result["state"] = "match"
        result["via"] = "sha256"
        result["candidates"] = _dedupe_chenyu_candidates(
          matched_visible + matched_canonical,
          prefer_visible=True,
        )
      elif all_same_name:
        result["state"] = "conflict"
        result["via"] = "sha256"
        result["rejectedCandidates"] = _dedupe_chenyu_candidates(
          all_same_name,
          prefer_visible=True,
        )
      results.append(result)
      continue

    wanted_path = normalized_value.casefold()
    if wanted_path:
      exact_visible = [
        item
        for item in visible_matches
        if str(item["relativePath"]).casefold() == wanted_path
      ]
      exact_canonical = [
        item
        for item in canonical_matches
        if str(item["relativePath"]).casefold() == wanted_path
      ]
    else:
      exact_visible = []
      exact_canonical = []
    exact_matches = exact_visible + exact_canonical
    if exact_matches:
      result["state"] = "match"
      result["via"] = "path"
      result["candidates"] = _dedupe_chenyu_candidates(
        exact_matches,
        prefer_visible=True,
      )
    elif all_same_name:
      result["candidates"] = _dedupe_chenyu_candidates(
        all_same_name,
        prefer_visible=True,
      )
      result["state"] = (
        "candidate" if len(result["candidates"]) == 1 else "ambiguous"
      )
      result["via"] = "name"
    results.append(result)

  return {
    "available": bool(pools),
    "reason": (
      ""
      if pools
      else "No Chenyu canonical model repository was found on this host."
    ),
    "source": "chenyu",
    "canonicalRoots": [pool["path"] for pool in pools],
    "results": results,
    "scannedLinks": max_links,
    "scannedRepositoryFiles": max_repository_files,
    "repositoryCandidates": max_repository_candidates,
    "scannedFiles": max_links + max_repository_files,
  }


def create_chenyu_model_link(
  categories: list[dict[str, Any]],
  request: dict[str, Any],
  *,
  canonical_roots: Iterable[str] | None = None,
) -> dict[str, Any]:
  """Expose one verified Chenyu repository file through a new symlink.

  The operation is deliberately narrow: the source must be a regular file in
  an allow-listed Chenyu repository, the category must match, and the target
  must not already exist. Existing files and links are never overwritten.
  """

  if not isinstance(request, dict):
    raise ModelPathError("Invalid Chenyu model link request")
  category_name = str(request.get("category") or "").strip()
  canonical_category = str(request.get("canonicalCategory") or "").strip()
  relative_value = str(
    request.get("canonicalRelativePath") or request.get("relativePath") or ""
  ).strip()
  if not category_name or not canonical_category or not relative_value:
    raise ModelPathError("Chenyu link request is missing required fields")
  if not re.fullmatch(r"[A-Za-z0-9_.-]+", canonical_category) or (
    canonical_category.startswith(".")
  ):
    raise ModelPathError("Invalid Chenyu canonical model category")
  relative_path = normalize_relative_path(relative_value)
  extension = os.path.splitext(relative_path)[1].lower()
  if extension not in MODEL_EXTENSIONS:
    raise ModelPathError("Chenyu link target must be a model file")

  try:
    source_pool_index = int(request.get("sourcePool"))
  except (TypeError, ValueError) as error:
    raise ModelPathError("Invalid Chenyu repository index") from error
  pools = _chenyu_canonical_roots(canonical_roots)
  pool = next(
    (item for item in pools if item["index"] == source_pool_index),
    None,
  )
  if pool is None:
    raise ModelPathError("The Chenyu model repository is not available")

  related = _related_model_categories([category_name])
  if canonical_category.casefold() not in related:
    raise ModelPathError("Chenyu model category does not match this widget")

  matching_categories = [
    category
    for category in categories
    if str(category["name"]).casefold() == category_name.casefold()
  ]
  if not matching_categories:
    raise ModelPathError("Unknown model category for Chenyu link")
  category = matching_categories[0]
  allowed_extensions = set(category.get("extensions") or MODEL_EXTENSIONS)
  if extension not in allowed_extensions:
    raise ModelPathError("Model extension is not allowed for this category")
  roots = [
    root
    for root in category.get("roots") or ()
    if root.get("exists") and root.get("registered") is not False
  ]
  if not roots:
    raise FileNotFoundError(
      "No registered ComfyUI model directory exists for this category"
    )
  root = roots[0]
  if request.get("rootIndex") is not None:
    try:
      wanted_root_index = int(request.get("rootIndex"))
    except (TypeError, ValueError) as error:
      raise ModelPathError("Invalid model root index") from error
    selected_root = next(
      (
        candidate
        for candidate in roots
        if int(candidate.get("index", -1)) == wanted_root_index
      ),
      None,
    )
    if selected_root is None:
      raise ModelPathError("Model root index is out of range")
    root = selected_root

  canonical_base = os.path.join(pool["path"], canonical_category)
  if (
    os.path.islink(canonical_base)
    or not os.path.isdir(canonical_base)
    or not _path_is_within(pool["path"], canonical_base)
  ):
    raise ModelPathError("Chenyu canonical category is unavailable")
  source_path = os.path.abspath(
    os.path.join(canonical_base, *relative_path.split("/"))
  )
  if not _path_is_within(canonical_base, source_path):
    raise ModelPathError("Chenyu source path escapes its model category")
  if os.path.realpath(source_path) != os.path.normpath(source_path):
    raise ModelPathError("Chenyu source path contains a symbolic link")
  try:
    source_info = os.stat(source_path, follow_symlinks=False)
  except FileNotFoundError as error:
    raise FileNotFoundError("The Chenyu model file no longer exists") from error
  if not stat.S_ISREG(source_info.st_mode):
    raise ModelPathError("Chenyu source must be a regular model file")
  source_identity = (source_info.st_dev, source_info.st_ino)

  exposed_root = os.path.abspath(root["path"])
  exposed_real_root = os.path.realpath(exposed_root)
  if not os.path.isdir(exposed_root):
    raise FileNotFoundError("The exposed model directory does not exist")
  parts = relative_path.split("/")
  link_path = os.path.abspath(os.path.join(exposed_root, *parts))
  if not _path_is_within(exposed_root, link_path):
    raise ModelPathError("Chenyu link path escapes the model directory")

  cursor = exposed_root
  for part in parts[:-1]:
    cursor = os.path.join(cursor, part)
    if os.path.lexists(cursor):
      cursor_info = os.lstat(cursor)
      if stat.S_ISLNK(cursor_info.st_mode):
        raise ModelPathError(
          "Refusing to create a model link below a symbolic-link directory"
        )
      if not stat.S_ISDIR(cursor_info.st_mode):
        raise FileExistsError(
          "A file blocks the Chenyu model link directory"
        )
    else:
      os.makedirs(cursor, exist_ok=True)
      break
  parent = os.path.dirname(link_path)
  os.makedirs(parent, exist_ok=True)
  cursor = exposed_root
  for part in parts[:-1]:
    cursor = os.path.join(cursor, part)
    cursor_info = os.lstat(cursor)
    if stat.S_ISLNK(cursor_info.st_mode) or not stat.S_ISDIR(
      cursor_info.st_mode
    ):
      raise ModelPathError(
        "Refusing to use an unsafe Chenyu model link directory"
      )
  if not _path_is_within(exposed_real_root, os.path.realpath(parent)):
    raise ModelPathError("Chenyu link parent escapes the model directory")

  created = False
  if os.path.lexists(link_path):
    try:
      existing_info = os.stat(link_path)
    except OSError as error:
      raise FileExistsError(
        "An invalid file already exists at the Chenyu model link path"
      ) from error
    if (existing_info.st_dev, existing_info.st_ino) != source_identity:
      raise FileExistsError(
        "A different model already exists at the Chenyu model link path"
      )
  else:
    os.symlink(source_path, link_path)
    created = True

  try:
    linked_info = os.stat(link_path)
  except OSError as error:
    raise ModelPathError("The Chenyu model link could not be verified") from error
  if (linked_info.st_dev, linked_info.st_ino) != source_identity:
    raise ModelPathError("The Chenyu model link points to an unexpected file")
  return {
    "created": created,
    "alreadyLinked": not created,
    "source": "chenyu",
    "category": category["name"],
    "rootIndex": int(root["index"]),
    "rootPath": root["path"],
    "relativePath": relative_path,
    "nativePath": native_model_identifier(relative_path),
    "absolutePath": os.path.abspath(link_path),
    "canonicalPath": source_path,
    "size": linked_info.st_size,
    "modified": linked_info.st_mtime,
  }


def _normalized_extensions(values: Iterable[str] | None) -> set[str]:
  result: set[str] = set()
  for value in values or ():
    extension = str(value or "").strip().lower()
    if extension in {"", "folder"}:
      continue
    if not extension.startswith("."):
      extension = f".{extension}"
    result.add(extension)
  return result or set(MODEL_EXTENSIONS)


def _absolute_path(value: str) -> str:
  return os.path.abspath(os.path.expanduser(str(value)))


def _canonical_path(value: str) -> str:
  return os.path.normcase(os.path.realpath(_absolute_path(value)))


def _path_is_within(root: str, target: str) -> bool:
  try:
    root = os.path.normcase(os.path.abspath(root))
    target = os.path.normcase(os.path.abspath(target))
    return os.path.commonpath((root, target)) == root
  except (OSError, ValueError):
    return False


def _root_link_type(path: str) -> str:
  if os.path.islink(path):
    return "symlink"
  is_junction = getattr(os.path, "isjunction", None)
  if callable(is_junction) and is_junction(path):
    return "junction"
  return "directory"


def _make_root(index: int, path: str) -> dict[str, Any]:
  path = _absolute_path(path)
  exists = os.path.isdir(path)
  root = {
    "index": index,
    "path": path,
    "exists": exists,
    "linkType": _root_link_type(path),
  }
  if exists:
    root["resolvedPath"] = os.path.realpath(path)
  return root


def _registered_categories(
  mapping: Mapping[str, tuple[list[str], Iterable[str]]],
) -> list[dict[str, Any]]:
  categories: list[dict[str, Any]] = []
  for raw_name, raw_value in mapping.items():
    name = str(raw_name)
    if name in NON_MODEL_CATEGORIES:
      continue
    try:
      raw_roots, raw_extensions = raw_value
    except (TypeError, ValueError):
      continue
    roots = [
      _make_root(index, raw_root)
      for index, raw_root in enumerate(raw_roots or [])
    ]
    if not roots:
      continue
    categories.append(
      {
        "name": name,
        "roots": roots,
        "extensions": sorted(_normalized_extensions(raw_extensions)),
        "source": "configured",
      }
    )
  return categories


def _discover_models_directory_categories(
  mapping: Mapping[str, tuple[list[str], Iterable[str]]],
  model_roots: Iterable[str],
) -> list[dict[str, Any]]:
  registered = _registered_categories(mapping)
  registered_roots: dict[str, set[str]] = {}
  for category in registered:
    for root in category["roots"]:
      key = _canonical_path(root["path"])
      registered_roots.setdefault(key, set()).update(category["extensions"])

  discovered: dict[str, dict[str, Any]] = {}
  for raw_model_root in model_roots:
    model_root = _absolute_path(raw_model_root)
    if not os.path.isdir(model_root):
      continue
    try:
      with os.scandir(model_root) as entries:
        for entry in entries:
          try:
            if not entry.is_dir(follow_symlinks=True):
              continue
          except OSError:
            continue
          key = entry.name.casefold()
          category = discovered.get(key)
          if category is None:
            category = {
              "name": entry.name,
              "roots": [],
              "extensions": [],
              "source": "models",
            }
            discovered[key] = category
          path = _absolute_path(entry.path)
          canonical = _canonical_path(path)
          if any(
            _canonical_path(root["path"]) == canonical
            for root in category["roots"]
          ):
            continue
          root = _make_root(len(category["roots"]), path)
          root["registered"] = canonical in registered_roots
          category["roots"].append(root)
          category["extensions"] = sorted(
            set(category["extensions"])
            | registered_roots.get(
              canonical,
              _normalized_extensions(None),
            )
          )
    except OSError:
      continue

  # Model management mirrors the physical top-level folders inside
  # ``ComfyUI/models``. External roots that are merely registered in
  # folder_names_and_paths (LUTs, fonts, etc.) are intentionally excluded.
  return list(discovered.values())


def configured_model_categories(
  mapping: Mapping[str, tuple[list[str], Iterable[str]]],
  *,
  model_roots: Iterable[str] | None = None,
) -> list[dict[str, Any]]:
  model_roots = [
    _absolute_path(root)
    for root in (model_roots or [])
    if str(root or "").strip()
  ]
  if model_roots:
    categories = _discover_models_directory_categories(mapping, model_roots)
  else:
    categories = _registered_categories(mapping)
  categories.sort(key=lambda item: item["name"].casefold())
  return categories


def _category(
  categories: list[dict[str, Any]],
  category_name: str,
) -> dict[str, Any]:
  for category in categories:
    if category["name"] == category_name:
      return category
  raise ModelPathError("Unknown model category")


def _root(
  category: dict[str, Any],
  root_index: int,
) -> dict[str, Any]:
  try:
    root_index = int(root_index)
  except (TypeError, ValueError) as error:
    raise ModelPathError("Invalid model root index") from error
  roots = category["roots"]
  if root_index < 0 or root_index >= len(roots):
    raise ModelPathError("Model root index is out of range")
  return roots[root_index]


def resolve_model_path(
  categories: list[dict[str, Any]],
  category_name: str,
  root_index: int,
  relative_path: str,
  *,
  expect: str = "file",
) -> tuple[dict[str, Any], dict[str, Any], str]:
  category = _category(categories, category_name)
  root = _root(category, root_index)
  if not root.get("exists"):
    raise FileNotFoundError("Model root does not exist")
  relative_path = normalize_relative_path(
    relative_path,
    allow_empty=expect == "directory",
  )
  base = os.path.realpath(root["path"])
  target = os.path.realpath(
    os.path.join(base, *relative_path.split("/")) if relative_path else base
  )
  if not _path_inside(base, target):
    raise ModelPathError("Model path is outside the configured root directory")
  if expect == "file":
    if not os.path.isfile(target):
      raise FileNotFoundError("Model file does not exist")
  elif expect == "directory":
    if not os.path.isdir(target):
      raise FileNotFoundError("Model directory does not exist")
  else:
    raise ValueError(f"Unknown path expectation: {expect}")
  return category, root, target


def _is_link_like_path(path: str) -> bool:
  if os.path.islink(path):
    return True
  is_junction = getattr(os.path, "isjunction", None)
  return bool(callable(is_junction) and is_junction(path))


def _path_has_link_component(base: str, target: str) -> bool:
  base = os.path.abspath(base)
  target = os.path.abspath(target)
  if not _path_is_within(base, target):
    return True
  if _is_link_like_path(base):
    return True
  relative = os.path.relpath(target, base)
  if relative == ".":
    return False
  current = base
  for part in relative.split(os.sep):
    current = os.path.join(current, part)
    if _is_link_like_path(current):
      return True
  return False


def _resolve_operable_model_path(
  categories: list[dict[str, Any]],
  category_name: str,
  root_index: int,
  relative_path: str,
  *,
  expect: str,
) -> tuple[dict[str, Any], dict[str, Any], str]:
  """Resolve a path for move/recycle without ever following symbolic links."""

  category = _category(categories, category_name)
  root = _root(category, root_index)
  if not root.get("exists"):
    raise FileNotFoundError("Model root does not exist")
  relative_path = normalize_relative_path(
    relative_path,
    allow_empty=expect == "directory",
  )
  base = os.path.abspath(os.path.expanduser(str(root["path"])))
  target = os.path.abspath(
    os.path.join(base, *relative_path.split("/")) if relative_path else base
  )
  if not _path_is_within(base, target):
    raise ModelPathError("Model path is outside the configured root directory")
  if _path_has_link_component(base, target):
    if expect == "directory":
      raise ModelPathError(
        "Not moving into a symbolic-link directory for safety reasons"
      )
    raise ModelPathError(
      "Symbolic-link models are not operated on for safety reasons"
    )
  try:
    info = os.lstat(target)
  except FileNotFoundError as error:
    if expect == "file":
      raise FileNotFoundError("Model file does not exist") from error
    raise FileNotFoundError("Model directory does not exist") from error
  if expect == "file":
    if not stat.S_ISREG(info.st_mode):
      raise FileNotFoundError("Model file does not exist")
  elif expect == "directory":
    if not stat.S_ISDIR(info.st_mode):
      raise FileNotFoundError("Model directory does not exist")
  else:
    raise ValueError(f"Unknown path expectation: {expect}")
  return category, root, target


def _safe_directory_entries(path: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
  directories: list[dict[str, Any]] = []
  files: list[dict[str, Any]] = []
  trusted_symlink_roots = _chenyu_symlink_target_roots()
  try:
    with os.scandir(path) as entries:
      for entry in entries:
        try:
          if entry.is_symlink():
            info = _trusted_cheny_model_symlink_info(
              entry.path,
              trusted_symlink_roots,
            )
            if info is not None:
              files.append(
                {
                  "name": entry.name,
                  "path": entry.name,
                  "type": "file",
                  "size": info.st_size,
                  "modified": info.st_mtime,
                }
              )
            continue
          if entry.is_dir(follow_symlinks=False):
            directories.append(
              {
                "name": entry.name,
                "path": entry.name,
                "type": "directory",
              }
            )
          elif entry.is_file(follow_symlinks=False):
            stat = entry.stat(follow_symlinks=False)
            files.append(
              {
                "name": entry.name,
                "path": entry.name,
                "type": "file",
                "size": stat.st_size,
                "modified": stat.st_mtime,
              }
            )
        except OSError:
          continue
  except OSError as error:
    raise ModelPathError(f"Unable to read model directory: {error}") from error
  directories.sort(key=lambda item: item["name"].casefold())
  files.sort(key=lambda item: item["name"].casefold())
  return directories, files


def _directory_contains_model_files(
  path: str,
  allowed_extensions: set[str],
  *,
  _target_roots: tuple[str, ...] | None = None,
) -> bool:
  target_roots = (
    _chenyu_symlink_target_roots()
    if _target_roots is None
    else _target_roots
  )
  try:
    with os.scandir(path) as entries:
      for entry in entries:
        try:
          if entry.is_symlink():
            if (
              os.path.splitext(entry.name)[1].lower() in allowed_extensions
              and _trusted_cheny_model_symlink_info(
                entry.path,
                target_roots,
              )
              is not None
            ):
              return True
            continue
          if entry.is_file(follow_symlinks=False):
            if os.path.splitext(entry.name)[1].lower() in allowed_extensions:
              return True
            continue
          if (
            entry.is_dir(follow_symlinks=False)
            and entry.name not in SKIPPED_DIRECTORIES
            and _directory_contains_model_files(
              entry.path,
              allowed_extensions,
              _target_roots=target_roots,
            )
          ):
            return True
        except OSError:
          continue
  except OSError:
    return False
  return False


def list_model_tree(
  categories: list[dict[str, Any]],
  category_name: str,
  root_index: int,
  relative_path: str = "",
) -> dict[str, Any]:
  category, root, target = resolve_model_path(
    categories,
    category_name,
    root_index,
    relative_path,
    expect="directory",
  )
  normalized_path = normalize_relative_path(relative_path, allow_empty=True)
  directories, files = _safe_directory_entries(target)
  allowed_extensions = set(category["extensions"])
  visible_directories: list[dict[str, Any]] = []
  for directory in directories:
    child_path = os.path.join(target, directory["name"])
    if not _directory_contains_model_files(child_path, allowed_extensions):
      continue
    directory["path"] = (
      f"{normalized_path}/{directory['name']}" if normalized_path else directory["name"]
    )
    visible_directories.append(directory)
  allowed_files: list[dict[str, Any]] = []
  for file in files:
    if os.path.splitext(file["name"])[1].lower() not in allowed_extensions:
      continue
    file["path"] = f"{normalized_path}/{file['name']}" if normalized_path else file["name"]
    allowed_files.append(file)
  return {
    "category": category_name,
    "rootIndex": root["index"],
    "rootPath": root["path"],
    "path": normalized_path,
    "directories": visible_directories,
    "files": allowed_files,
  }


def _iter_configured_files(
  categories: list[dict[str, Any]],
  *,
  category_filter: str = "",
) -> Iterable[dict[str, Any]]:
  selected = (
    [_category(categories, category_filter)]
    if category_filter
    else categories
  )
  seen_paths: set[str] = set()
  seen_aliases: set[tuple[str, int, str]] = set()
  trusted_symlink_roots = _chenyu_symlink_target_roots()
  for category in selected:
    allowed_extensions = set(category["extensions"])
    for root in category["roots"]:
      if not root.get("exists"):
        continue
      base = os.path.realpath(root["path"])
      for directory, subdirectories, filenames in os.walk(base, followlinks=False):
        retained: list[str] = []
        for name in subdirectories:
          full_path = os.path.join(directory, name)
          if name in SKIPPED_DIRECTORIES or os.path.islink(full_path):
            continue
          if not _path_inside(base, full_path):
            continue
          retained.append(name)
        subdirectories[:] = retained
        for filename in filenames:
          extension = os.path.splitext(filename)[1].lower()
          if extension not in allowed_extensions:
            continue
          full_path = os.path.join(directory, filename)
          if os.path.islink(full_path):
            file_stat = _trusted_cheny_model_symlink_info(
              full_path,
              trusted_symlink_roots,
              allowed_extensions,
            )
            if file_stat is None:
              continue
            alias_key = (
              str(category["name"]).casefold(),
              int(root["index"]),
              os.path.normcase(os.path.abspath(full_path)),
            )
            if alias_key in seen_aliases:
              continue
            seen_aliases.add(alias_key)
          else:
            if not _path_inside(base, full_path):
              continue
            try:
              file_stat = os.stat(full_path, follow_symlinks=False)
            except OSError:
              continue
            if not stat.S_ISREG(file_stat.st_mode):
              continue
            canonical = os.path.normcase(os.path.realpath(full_path))
            if canonical in seen_paths:
              continue
            seen_paths.add(canonical)
          relative_path = os.path.relpath(full_path, base).replace("\\", "/")
          yield {
            "category": category["name"],
            "rootIndex": root["index"],
            "rootPath": root["path"],
            "relativePath": relative_path,
            "absolutePath": os.path.abspath(full_path),
            "name": filename,
            "size": file_stat.st_size,
            "modified": file_stat.st_mtime,
          }


def list_model_files(
  categories: list[dict[str, Any]],
  *,
  category_filter: str = "",
  root_index: int | None = None,
  relative_path: str = "",
  exact: bool = False,
  query: str = "",
  offset: int = 0,
  limit: int = 120,
) -> dict[str, Any]:
  query = " ".join(str(query or "").split()).casefold()
  prefix = normalize_relative_path(relative_path, allow_empty=True)
  files: list[dict[str, Any]] = []
  for item in _iter_configured_files(categories, category_filter=category_filter):
    if root_index is not None and item["rootIndex"] != int(root_index):
      continue
    if prefix or exact:
      item_path = item["relativePath"].casefold()
      if exact:
        if item_path.rpartition("/")[0] != prefix.casefold():
          continue
      elif prefix and not (
        item_path == prefix.casefold()
        or item_path.startswith(f"{prefix.casefold()}/")
      ):
        continue
    if query and query not in item["relativePath"].casefold():
      continue
    files.append(item)
  files.sort(
    key=lambda item: (
      item["category"].casefold(),
      item["relativePath"].casefold(),
    )
  )
  offset = max(0, int(offset))
  limit = min(500, max(1, int(limit)))
  page = files[offset : offset + limit]
  return {
    "items": page,
    "total": len(files),
    "offset": offset,
    "limit": limit,
    "hasMore": offset + len(page) < len(files),
  }


def list_model_directories(
  categories: list[dict[str, Any]],
  *,
  category_filter: str = "",
) -> dict[str, Any]:
  selected = (
    [_category(categories, category_filter)]
    if category_filter
    else list(categories)
  )
  directories: list[dict[str, Any]] = []
  seen: set[str] = set()
  for category in selected:
    for root in category["roots"]:
      if not root.get("exists"):
        continue
      base = os.path.realpath(root["path"])
      if base in seen:
        continue
      seen.add(base)
      directories.append(
        {
          "category": category["name"],
          "rootIndex": root["index"],
          "rootPath": root["path"],
          "relativePath": "",
          "absolutePath": os.path.abspath(root["path"]),
          "name": os.path.basename(os.path.normpath(root["path"])),
        }
      )
      for directory, subdirectories, _filenames in os.walk(
        base,
        followlinks=False,
      ):
        retained: list[str] = []
        for name in subdirectories:
          full_path = os.path.join(directory, name)
          if name in SKIPPED_DIRECTORIES or os.path.islink(full_path):
            continue
          if not _path_inside(base, full_path):
            continue
          retained.append(name)
        subdirectories[:] = retained
        for name in retained:
          full_path = os.path.join(directory, name)
          canonical = os.path.normcase(os.path.realpath(full_path))
          if canonical in seen:
            continue
          seen.add(canonical)
          relative_path = os.path.relpath(full_path, base).replace("\\", "/")
          directories.append(
            {
              "category": category["name"],
              "rootIndex": root["index"],
              "rootPath": root["path"],
              "relativePath": relative_path,
              "absolutePath": os.path.abspath(full_path),
              "name": name,
            }
          )
  directories.sort(
    key=lambda item: (
      item["category"].casefold(),
      int(item["rootIndex"]),
      item["relativePath"].casefold(),
    )
  )
  return {
    "directories": directories,
    "total": len(directories),
  }


def _sha256(path: str) -> str:
  digest = hashlib.sha256()
  with open(path, "rb") as source:
    while True:
      chunk = source.read(4 * 1024 * 1024)
      if not chunk:
        break
      digest.update(chunk)
  return digest.hexdigest()


class _SHFILEOPSTRUCTW(ctypes.Structure):
  _fields_ = [
    ("hwnd", ctypes.c_void_p),
    ("wFunc", ctypes.c_uint),
    ("pFrom", ctypes.c_wchar_p),
    ("pTo", ctypes.c_wchar_p),
    ("fFlags", ctypes.c_ushort),
    ("fAnyOperationsAborted", ctypes.c_int),
    ("hNameMappings", ctypes.c_void_p),
    ("lpszProgressTitle", ctypes.c_wchar_p),
  ]


def recycle_bin_paths(paths: list[str]) -> None:
  if os.name != "nt":
    raise RecycleBinError("The current system does not support the Windows Recycle Bin")
  if not paths:
    return
  operation = _SHFILEOPSTRUCTW()
  operation.wFunc = 3  # FO_DELETE
  operation.pFrom = "\0".join(os.path.abspath(path) for path in paths) + "\0\0"
  operation.pTo = None
  operation.fFlags = (
    FOF_ALLOWUNDO
    | FOF_NOCONFIRMATION
    | FOF_NOERRORUI
    | FOF_SILENT
  )
  shell32 = ctypes.windll.shell32
  shell32.SHFileOperationW.argtypes = [
    ctypes.POINTER(_SHFILEOPSTRUCTW)
  ]
  shell32.SHFileOperationW.restype = ctypes.c_int
  result = shell32.SHFileOperationW(ctypes.byref(operation))
  if result != 0:
    raise RecycleBinError(f"Windows Recycle Bin operation failed, error code {result}")
  if operation.fAnyOperationsAborted:
    raise RecycleBinError("The user or system cancelled the Recycle Bin operation")


def _selected_model_files(
  categories: list[dict[str, Any]],
  category_name: str,
  items: Any,
) -> list[dict[str, Any]]:
  if not isinstance(items, list) or not items:
    raise ModelPathError("Select at least one model")
  selected: list[dict[str, Any]] = []
  seen: set[tuple[int, str]] = set()
  for raw_item in items:
    if not isinstance(raw_item, dict):
      raise ModelPathError("Invalid model selection item format")
    relative_path = normalize_relative_path(
      str(raw_item.get("relativePath", "")),
    )
    try:
      root_index = int(raw_item.get("rootIndex"))
    except (TypeError, ValueError) as error:
      raise ModelPathError("Invalid model root index") from error
    key = (root_index, relative_path.casefold())
    if key in seen:
      continue
    seen.add(key)
    category, root, target = _resolve_operable_model_path(
      categories,
      category_name,
      root_index,
      relative_path,
      expect="file",
    )
    allowed_extensions = {
      str(extension).casefold()
      for extension in category.get("extensions", [])
      if str(extension).strip()
    }
    extension = os.path.splitext(target)[1].casefold()
    if allowed_extensions and extension not in allowed_extensions:
      raise ModelPathError(
        f'Selected file is not a model file supported by the "{category_name}" category'
      )
    selected.append(
      {
        "rootIndex": root_index,
        "rootPath": root["path"],
        "relativePath": relative_path,
        "absolutePath": target,
        "name": os.path.basename(target),
      }
    )
  if not selected:
    raise ModelPathError("Select at least one model")
  return selected


def move_model_files(
  categories: list[dict[str, Any]],
  category_name: str,
  items: Any,
  target_root_index: int,
  target_relative_path: str,
  *,
  move_function: Any = None,
) -> dict[str, Any]:
  selected = _selected_model_files(categories, category_name, items)
  _category_data, target_root, target_directory = _resolve_operable_model_path(
    categories,
    category_name,
    target_root_index,
    target_relative_path,
    expect="directory",
  )

  destinations: set[str] = set()
  operations: list[tuple[dict[str, Any], str]] = []
  for item in selected:
    if os.path.normcase(
      os.path.realpath(os.path.dirname(item["absolutePath"]))
    ) == os.path.normcase(os.path.realpath(target_directory)):
      raise ModelPathError("The model is already in the target directory")
    destination = os.path.join(target_directory, item["name"])
    destination_key = os.path.normcase(os.path.abspath(destination))
    if destination_key in destinations:
      raise FileExistsError("Multiple models would share a name after moving; move them in batches")
    if os.path.lexists(destination):
      raise FileExistsError(f"A file with the same name already exists in the target directory: {item['name']}")
    if not _path_inside(target_root["path"], destination):
      raise ModelPathError("Model target path is outside the configured root directory")
    destinations.add(destination_key)
    operations.append((item, destination))

  move = move_function or shutil.move
  moved: list[tuple[str, str]] = []
  try:
    for item, destination in operations:
      move(item["absolutePath"], destination)
      moved.append((item["absolutePath"], destination))
  except Exception:
    for source, destination in reversed(moved):
      try:
        move(destination, source)
      except Exception:
        pass
    raise

  return {
    "ok": True,
    "category": category_name,
    "targetRootIndex": int(target_root_index),
    "targetPath": normalize_relative_path(
      target_relative_path,
      allow_empty=True,
    ),
    "items": [
      {
        **item,
        "destination": destination,
      }
      for item, destination in operations
    ],
    "count": len(operations),
  }


def recycle_model_files(
  categories: list[dict[str, Any]],
  category_name: str,
  items: Any,
  *,
  confirm: bool,
  recycle_function: Any = None,
) -> dict[str, Any]:
  if confirm is not True:
    raise PermissionError("Deleting models requires explicit confirmation")
  selected = _selected_model_files(categories, category_name, items)
  recycle = recycle_function or recycle_bin_paths
  recycle([item["absolutePath"] for item in selected])
  return {
    "ok": True,
    "category": category_name,
    "items": selected,
    "count": len(selected),
    "recycled": True,
  }
