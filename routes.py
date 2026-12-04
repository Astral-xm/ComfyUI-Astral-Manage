from __future__ import annotations

import asyncio
import json
import mimetypes
import os
from typing import Any

import folder_paths
from aiohttp import web
from server import PromptServer

from .chat_service import (
  ChatAPIError,
  ChatCancelled,
  ChatServiceError,
  list_api_models,
)
from .local_llm_service import (
  LocalLLMError,
  list_local_llm_models,
  list_local_llm_vision_models,
  local_llm_models_root,
)
from .lora_source_cache import (
  find_lora_preview,
  load_lora_source_cache,
  persist_lora_source_result,
)
from .model_library import (
  ModelPathError,
  normalized_model_name_lookup,
  normalize_relative_path,
)
from .prompt_library import PromptDataError, _api_base_url
from .skill_library import SkillLibraryError
from .source_resolver import resolve_lora_sources
from .thumbnail_proxy import ThumbnailError, cache_thumbnail


ROUTES = PromptServer.instance.routes
NO_STORE_HEADERS = {"Cache-Control": "no-store, no-cache, must-revalidate, max-age=0"}


def _error(message: str, status: int) -> web.Response:
  return web.json_response(
    {"error": message},
    status=status,
    headers=NO_STORE_HEADERS,
  )


async def _resolve_lora_sources_cached(
  file: str,
  full_path: str,
  *,
  refresh: bool,
) -> dict[str, Any]:
  if not refresh:
    cached = await asyncio.to_thread(
      load_lora_source_cache,
      file,
      full_path,
    )
    if cached:
      return cached
  result = await resolve_lora_sources(
    file,
    full_path,
    refresh=refresh,
  )
  try:
    return await asyncio.to_thread(
      persist_lora_source_result,
      file,
      full_path,
      result,
    )
  except Exception as error:
    print(
      "[ComfyUI-Astral-Manage] Unable to persist LoRA source cache for "
      f"{file}: {error}"
    )
    result["cacheWarning"] = (
      "Query succeeded, but the local cache file could not be written"
    )
    return result


@ROUTES.get("/assets-astral/loras/info")
async def get_lora_info(request: web.Request) -> web.Response:
  file = str(request.query.get("file", "")).strip()
  if not file:
    return _error("Missing LoRA file parameter", 400)

  try:
    available_files = await asyncio.to_thread(
      folder_paths.get_filename_list,
      "loras",
    )
  except Exception as error:
    print(f"[ComfyUI-Astral-Manage] Unable to list LoRAs: {error}")
    return _error("Unable to read the local LoRA list", 500)
  try:
    normalized_file = normalize_relative_path(file)
  except ModelPathError as error:
    return _error(str(error), 400)
  registered_file = normalized_model_name_lookup(available_files).get(
    normalized_file
  )
  if not registered_file:
    return _error("This LoRA file was not found locally", 404)

  file_path = await asyncio.to_thread(
    folder_paths.get_full_path,
    "loras",
    registered_file,
  )
  if not file_path or not os.path.isfile(file_path):
    return _error("The local LoRA file does not exist or cannot be accessed", 404)

  refresh_value = str(request.query.get("refresh", "")).strip().lower()
  refresh = bool(refresh_value) and refresh_value not in {"0", "false", "no"}

  try:
    result = await _resolve_lora_sources_cached(
      normalized_file,
      file_path,
      refresh=refresh,
    )
  except Exception as error:
    print(f"[ComfyUI-Astral-Manage] Unexpected LoRA detail error: {error}")
    return _error("Internal error while fetching LoRA model details", 500)

  sources = result.get("sources", {})
  civitai = sources.get("civitai", {}) if isinstance(sources, dict) else {}
  info = {
    "file": file,
    "name": civitai.get("name") or file,
    "url": civitai.get("url"),
    "sha256": result.get("sha256"),
    "baseModel": civitai.get("baseModel"),
    "recommendedStrength": result.get("recommendedStrength"),
    "recommendedStrengthSource": result.get("recommendedStrengthSource"),
    "triggers": result.get("triggers", []),
    "triggersSource": result.get("triggersSource"),
    "thumbnailUrl": result.get("thumbnailUrl"),
    "thumbnailLocalUrl": result.get("thumbnailLocalUrl"),
    "thumbnailSource": result.get("thumbnailSource"),
    "modelId": civitai.get("modelId"),
    "modelVersionId": civitai.get("modelVersionId"),
    "sources": sources,
    "metadata": result.get("metadata", {}),
    "searchQueries": result.get("searchQueries", []),
    "refreshedAt": result.get("refreshedAt"),
    "cachedAt": result.get("cachedAt"),
    "cache": result.get("cache"),
    "cacheWarning": result.get("cacheWarning"),
  }
  return web.json_response(info, headers=NO_STORE_HEADERS)


@ROUTES.get("/assets-astral/loras/thumbnail")
async def get_lora_thumbnail(request: web.Request) -> web.StreamResponse:
  file = str(request.query.get("file", "")).strip()
  if not file:
    return _error("Missing LoRA file parameter", 400)
  try:
    available_files = await asyncio.to_thread(
      folder_paths.get_filename_list,
      "loras",
    )
    normalized_file = normalize_relative_path(file)
    registered_file = normalized_model_name_lookup(available_files).get(
      normalized_file
    )
    if not registered_file:
      return _error("This LoRA file was not found locally", 404)
    full_path = await asyncio.to_thread(
      folder_paths.get_full_path,
      "loras",
      registered_file,
    )
    if not full_path or not os.path.isfile(full_path):
      return _error("The local LoRA file does not exist or cannot be accessed", 404)
    preview = await asyncio.to_thread(find_lora_preview, full_path)
  except ModelPathError as error:
    return _error(str(error), 400)
  except Exception as error:
    print(f"[ComfyUI-Astral-Manage] Unable to read LoRA thumbnail: {error}")
    return _error("Unable to read the LoRA thumbnail", 500)
  if not preview:
    return _error("This LoRA has no local thumbnail", 404)
  content_type = mimetypes.guess_type(preview)[0] or "application/octet-stream"
  return web.FileResponse(
    preview,
    headers={
      "Content-Type": content_type,
      "Content-Disposition": "inline",
      "Cache-Control": "private, max-age=86400",
      "X-Content-Type-Options": "nosniff",
    },
  )


@ROUTES.get("/assets-astral/thumbnails/proxy")
async def get_source_thumbnail(request: web.Request) -> web.StreamResponse:
  url = str(request.query.get("url", "")).strip()
  if not url:
    return _error("Missing thumbnail URL", 400)
  cache_directory = os.path.join(
    folder_paths.get_temp_directory(),
    "assets_astral_source_thumbnails",
  )
  try:
    thumbnail = await asyncio.to_thread(
      cache_thumbnail,
      url,
      cache_directory,
    )
  except ThumbnailError as error:
    return _error(str(error), 400)
  except Exception as error:
    print(f"[ComfyUI-Astral-Manage] Thumbnail proxy failed: {error}")
    return _error("Unable to fetch model thumbnail", 502)
  content_type = mimetypes.guess_type(thumbnail)[0] or "application/octet-stream"
  return web.FileResponse(
    thumbnail,
    headers={
      "Content-Type": content_type,
      "Content-Disposition": "inline",
      "Cache-Control": "private, max-age=86400",
      "X-Content-Type-Options": "nosniff",
    },
  )


def _chat_error(error: Exception) -> web.Response:
  if isinstance(error, FileNotFoundError):
    return _error(str(error), 404)
  if isinstance(error, ChatCancelled):
    return _error(str(error), 409)
  if isinstance(error, ChatAPIError):
    status = 502 if not error.status or error.status >= 500 else 400
    return _error(str(error), status)
  if isinstance(
    error,
    (
      ChatServiceError,
      LocalLLMError,
      PromptDataError,
      SkillLibraryError,
    ),
  ):
    return _error(str(error), 400)
  return _error("AI chat request failed", 500)


async def _json_body(request: web.Request) -> dict[str, Any]:
  try:
    payload = await request.json()
  except (json.JSONDecodeError, UnicodeDecodeError) as error:
    raise ValueError("Request body must be JSON") from error
  if not isinstance(payload, dict):
    raise ValueError("Invalid request body format")
  return payload


@ROUTES.post("/assets-astral/prompt-processor/models")
async def post_prompt_processor_models(request: web.Request) -> web.Response:
  try:
    payload = await _json_body(request)
    base_url = _api_base_url(payload.get("baseUrl"))
    if not base_url:
      raise ChatServiceError("Please enter the API address first")
    models = await asyncio.to_thread(
      list_api_models,
      {
        "baseUrl": base_url,
        "apiKey": str(payload.get("apiKey") or "").strip(),
      },
    )
  except (
    ChatServiceError,
    PromptDataError,
    ValueError,
  ) as error:
    return _chat_error(error)
  except Exception as error:
    print(
      "[ComfyUI-Astral-Manage] Unable to fetch Prompt Processor API models: "
      f"{error}"
    )
    return _chat_error(error)
  return web.json_response(
    {"items": models, "total": len(models)},
    headers=NO_STORE_HEADERS,
  )


@ROUTES.get("/assets-astral/local-llm/models")
async def get_local_llm_models(_request: web.Request) -> web.Response:
  try:
    models = await asyncio.to_thread(list_local_llm_models)
    vision_models = await asyncio.to_thread(list_local_llm_vision_models)
  except LocalLLMError as error:
    return _chat_error(error)
  except Exception as error:
    print(f"[ComfyUI-Astral-Manage] Unable to list local LLM models: {error}")
    return _chat_error(error)
  return web.json_response(
    {
      "items": models,
      "visionModels": vision_models,
      "total": len(models),
      "visionTotal": len(vision_models),
      "modelsRoot": local_llm_models_root(),
    },
    headers=NO_STORE_HEADERS,
  )
