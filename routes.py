from __future__ import annotations

import asyncio
import json
from typing import Any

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
)
from .prompt_library import PromptDataError, _api_base_url
from .skill_library import SkillLibraryError


ROUTES = PromptServer.instance.routes
NO_STORE_HEADERS = {"Cache-Control": "no-store, no-cache, must-revalidate, max-age=0"}


def _error(message: str, status: int) -> web.Response:
  return web.json_response(
    {"error": message},
    status=status,
    headers=NO_STORE_HEADERS,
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
      "modelsRoot": "models/LLM",
    },
    headers=NO_STORE_HEADERS,
  )
