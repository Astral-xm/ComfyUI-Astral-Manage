from __future__ import annotations

import copy
import ipaddress
import json
import os
import re
import socket
import urllib.parse
import uuid
from concurrent.futures import ThreadPoolExecutor
from concurrent.futures import TimeoutError as FuturesTimeoutError
from typing import Any


TEMPLATE_CATEGORIES = ("text", "image", "audio", "video", "expand", "invert")
MAX_TEMPLATES = 1000
MAX_TITLE_LENGTH = 160
MAX_PROMPT_LENGTH = 200_000
MAX_MESSAGES_PER_CONVERSATION = 200
MAX_CONVERSATIONS = 100
MAX_CONVERSATION_ATTACHMENTS = 30
CONVERSATION_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,80}$")
MESSAGE_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,100}$")
ATTACHMENT_ROOTS = {"input", "output"}

DEFAULT_API_CONFIG = {
  "baseUrl": "https://api.openai.com/v1",
  "model": "",
  "apiKey": "",
  "temperature": 0.7,
  "topP": 0.95,
  "maxTokens": 2048,
  "maxRounds": 12,
  "frequencyPenalty": 0.0,
  "presencePenalty": 0.0,
  "seed": None,
  "stop": [],
  "responseFormat": "default",
  "reasoningEffort": "default",
  "systemPrompt": (
    "You are a rigorous and helpful AI assistant. "
    "Always answer in the language the user writes in."
  ),
  "targetLanguage": "zh",
  "sourceLanguage": "auto",
}

API_CONFIG_VERSION = 2
API_TASKS = ("text", "image", "multimodal")
API_TASK_MIGRATION_SOURCES = {
  "text": ("optimize", "translate"),
  "image": ("invert",),
  "multimodal": ("chat",),
}
MAX_API_PROVIDERS = 20
API_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,80}$")
# Operator allow-list for API base URLs: a comma-separated list of host,
# host:port or *.domain entries. When it is empty every public host is allowed,
# except reserved and link-local addresses.
API_ALLOWED_HOSTS_ENV = "ASTRAL_MANAGE_API_ALLOWED_HOSTS"

_DNS_EXECUTOR = ThreadPoolExecutor(max_workers=2, thread_name_prefix="astral-dns")
DNS_TIMEOUT_SECONDS = 2.0


class PromptDataError(ValueError):
  pass


def _normalized_api_base_url(value: Any) -> str:
  return str(value or "").strip().rstrip("/")


def _api_host_allowlist() -> tuple[str, ...]:
  raw = str(os.environ.get(API_ALLOWED_HOSTS_ENV) or "")
  return tuple(
    item.strip().casefold() for item in raw.split(",") if item.strip()
  )


def _api_host_matches(
  host: str,
  port: int | None,
  pattern: str,
) -> bool:
  if pattern.startswith("*."):
    return host.endswith(pattern[1:])
  if ":" in pattern:
    pattern_host, _, pattern_port = pattern.rpartition(":")
    return (
      pattern_host == host
      and pattern_port.isdigit()
      and int(pattern_port) == port
    )
  return pattern == host


def _blocked_api_host(host: str) -> bool:
  try:
    address = ipaddress.ip_address(host)
  except ValueError:
    # Not a literal IP (host name or malformed IP): resolve it, fail closed.
    try:
      resolved = _DNS_EXECUTOR.submit(
        socket.getaddrinfo,
        host,
        None,
      ).result(timeout=DNS_TIMEOUT_SECONDS)
    except (socket.gaierror, OSError, FuturesTimeoutError):
      return True
    if not resolved:
      return True
    for info in resolved:
      try:
        candidate = ipaddress.ip_address(info[4][0])
      except (IndexError, TypeError, ValueError):
        return True
      if not candidate.is_global:
        return True
    return False
  return not address.is_global


def _api_base_url(value: Any) -> str:
  base_url = _clean_text(value, maximum=2000, field="API address")
  if not base_url:
    return ""
  if not re.match(r"^https?://", base_url, re.IGNORECASE):
    raise PromptDataError("API address must use http:// or https://")
  parsed = urllib.parse.urlsplit(base_url)
  if not parsed.hostname:
    raise PromptDataError("API address is missing a host name")
  if parsed.username is not None or parsed.password is not None:
    raise PromptDataError("API address must not contain a username or password")
  host = parsed.hostname.casefold().rstrip(".")
  if _blocked_api_host(host):
    raise PromptDataError(
      "API address must not point to a private, loopback, link-local or non-public address"
    )
  try:
    port = parsed.port
  except ValueError:
    raise PromptDataError("API address has an invalid port") from None
  allowed = _api_host_allowlist()
  if allowed and not any(
    _api_host_matches(host, port, pattern) for pattern in allowed
  ):
    raise PromptDataError("API address is not in the allowed host list")
  return base_url


def _provider_api_key(provider: dict[str, Any]) -> str:
  key = str(provider.get("apiKey") or "").strip()
  if not key:
    return ""
  saved_base_url = str(provider.get("apiKeyBaseUrl") or "")
  if saved_base_url and _normalized_api_base_url(
    saved_base_url
  ) != _normalized_api_base_url(provider.get("baseUrl")):
    return ""
  return key


def default_data_directory() -> str:
  try:
    import folder_paths

    user_directory = getattr(folder_paths, "get_user_directory", None)
    if callable(user_directory):
      base = user_directory()
    else:
      base = os.path.join(
        getattr(
          folder_paths,
          "base_path",
          os.path.dirname(os.path.abspath(folder_paths.__file__)),
        ),
        "user",
        "default",
      )
  except Exception:
    base = os.path.join(os.path.dirname(os.path.abspath(__file__)), "user-data")
  return os.path.join(os.path.abspath(base), "assets-astral")


def _ensure_data_directory(data_directory: str) -> str:
  directory = os.path.abspath(str(data_directory))
  os.makedirs(directory, exist_ok=True)
  return directory


def _read_json(path: str, default: dict[str, Any]) -> dict[str, Any]:
  if not os.path.isfile(path):
    return copy.deepcopy(default)
  try:
    with open(path, "r", encoding="utf-8-sig") as source:
      payload = json.load(source)
  except (OSError, json.JSONDecodeError, UnicodeDecodeError) as error:
    backup = f"{path}.bak"
    if os.path.isfile(backup):
      try:
        with open(backup, "r", encoding="utf-8-sig") as source:
          payload = json.load(source)
      except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        raise PromptDataError(
          f"Unable to read data file: {os.path.basename(path)}"
        ) from error
    else:
      raise PromptDataError(
        f"Unable to read data file: {os.path.basename(path)}"
      ) from error
  if not isinstance(payload, dict):
    raise PromptDataError(f"Invalid data file format: {os.path.basename(path)}")
  return payload



def _clean_text(value: Any, *, maximum: int, field: str, required: bool = False) -> str:
  text = str(value or "").strip()
  if required and not text:
    raise PromptDataError(f"{field} cannot be empty")
  if len(text) > maximum:
    raise PromptDataError(f"{field} cannot exceed {maximum} characters")
  return text




def _safe_conversation_id(value: Any, *, create: bool = False) -> str:
  conversation_id = str(value or "").strip()
  if not conversation_id and create:
    return uuid.uuid4().hex
  if not CONVERSATION_ID_RE.fullmatch(conversation_id):
    raise PromptDataError(
      "Conversation ID may only contain letters, digits, dots, "
      "underscores or hyphens"
    )
  return conversation_id



def _templates_path(data_directory: str) -> str:
  return os.path.join(_ensure_data_directory(data_directory), "prompt-templates.json")


def _api_config_path(data_directory: str) -> str:
  return os.path.join(_ensure_data_directory(data_directory), "api-config.json")




def _load_templates(data_directory: str) -> list[dict[str, Any]]:
  payload = _read_json(
    _templates_path(data_directory),
    {"version": 1, "templates": []},
  )
  templates = payload.get("templates")
  if not isinstance(templates, list):
    return []
  return [item for item in templates if isinstance(item, dict) and item.get("id")]


def get_template(
  data_directory: str,
  template_id: str,
) -> dict[str, Any]:
  template_id = _safe_conversation_id(template_id)
  template = next(
    (
      item
      for item in _load_templates(data_directory)
      if item.get("id") == template_id
    ),
    None,
  )
  if template is None:
    raise FileNotFoundError("Prompt template not found")
  return copy.deepcopy(template)


def _api_common_settings(
  raw: dict[str, Any],
  previous: dict[str, Any] | None = None,
) -> dict[str, Any]:
  previous = previous or {}
  config = {
    key: copy.deepcopy(value)
    for key, value in DEFAULT_API_CONFIG.items()
    if key not in {"baseUrl", "model", "apiKey"}
  }
  config.update(
    {
      key: value
      for key, value in previous.items()
      if key in config
    }
  )
  for key in config:
    if key in raw:
      config[key] = raw[key]
  config["systemPrompt"] = _clean_text(
    config.get("systemPrompt"),
    maximum=100_000,
    field="System prompt",
  )
  config["targetLanguage"] = _clean_text(
    config.get("targetLanguage"),
    maximum=60,
    field="Target language",
  )
  config["sourceLanguage"] = _clean_text(
    config.get("sourceLanguage"),
    maximum=60,
    field="Source language",
  ) or "auto"

  def bounded_float(
    key: str,
    default: float,
    minimum: float,
    maximum: float,
    field: str,
  ) -> float:
    try:
      value = float(config.get(key, default))
    except (TypeError, ValueError) as error:
      raise PromptDataError(f"{field} must be a number") from error
    return min(maximum, max(minimum, value))

  def bounded_int(
    key: str,
    default: int,
    minimum: int,
    maximum: int,
    field: str,
  ) -> int:
    try:
      value = int(config.get(key, default))
    except (TypeError, ValueError) as error:
      raise PromptDataError(f"{field} must be an integer") from error
    return min(maximum, max(minimum, value))

  config["temperature"] = bounded_float(
    "temperature",
    0.7,
    0.0,
    2.0,
    "Temperature",
  )
  config["topP"] = bounded_float("topP", 0.95, 0.0, 1.0, "Top P")
  config["maxTokens"] = bounded_int(
    "maxTokens",
    2048,
    1,
    128_000,
    "Max output tokens",
  )
  config["maxRounds"] = bounded_int(
    "maxRounds",
    12,
    1,
    50,
    "Max conversation rounds",
  )
  config["frequencyPenalty"] = bounded_float(
    "frequencyPenalty",
    0.0,
    -2.0,
    2.0,
    "Frequency penalty",
  )
  config["presencePenalty"] = bounded_float(
    "presencePenalty",
    0.0,
    -2.0,
    2.0,
    "Presence penalty",
  )

  seed_value = config.get("seed")
  if seed_value is None or str(seed_value).strip() == "":
    config["seed"] = None
  else:
    config["seed"] = bounded_int(
      "seed",
      42,
      0,
      4_294_967_295,
      "API Seed",
    )

  raw_stop = config.get("stop")
  if isinstance(raw_stop, str):
    stop_values = raw_stop.splitlines() if "\n" in raw_stop else [raw_stop]
  elif isinstance(raw_stop, (list, tuple)):
    stop_values = raw_stop
  elif raw_stop is None:
    stop_values = []
  else:
    raise PromptDataError("Stop sequences must be a string or an array of strings")
  stop_sequences: list[str] = []
  for value in stop_values:
    sequence = _clean_text(
      value,
      maximum=200,
      field="Stop sequence",
    )
    if sequence and sequence not in stop_sequences:
      stop_sequences.append(sequence)
  config["stop"] = stop_sequences[:8]

  response_format = str(config.get("responseFormat") or "default").strip()
  if response_format not in {"default", "text", "json_object"}:
    raise PromptDataError("Unknown API response format")
  config["responseFormat"] = response_format

  reasoning_effort = str(config.get("reasoningEffort") or "default").strip()
  if reasoning_effort not in {"default", "low", "medium", "high"}:
    raise PromptDataError("Unknown API reasoning effort")
  config["reasoningEffort"] = reasoning_effort
  return config


def _safe_api_id(value: Any, *, create: bool = False) -> str:
  api_id = str(value or "").strip()
  if not api_id and create:
    return uuid.uuid4().hex
  if not API_ID_RE.fullmatch(api_id):
    raise PromptDataError(
      "API config ID may only contain letters, digits, dots, "
      "underscores or hyphens"
    )
  return api_id


def _api_key_value(
  raw: dict[str, Any],
  previous: dict[str, Any] | None = None,
  *,
  base_url_changed: bool = False,
) -> str:
  previous = previous or {}
  current_key = "" if base_url_changed else str(previous.get("apiKey") or "")
  if raw.get("clearApiKey") is True:
    return ""
  if "apiKey" not in raw:
    return current_key
  requested_key = str(raw.get("apiKey") or "").strip()
  if (
    requested_key
    and "•" not in requested_key
    and requested_key not in {"[已保存]", "[Saved]"}
  ):
    if base_url_changed and requested_key == str(previous.get("apiKey") or ""):
      # The key came from the merged previous provider, not from the user.
      return ""
    return requested_key[:8000]
  return current_key


def _normalized_api_provider(
  raw: Any,
  previous: dict[str, Any] | None = None,
  *,
  index: int = 0,
) -> dict[str, Any]:
  if not isinstance(raw, dict):
    raise PromptDataError("Invalid API config entry format")
  previous = previous or {}
  requested_id = str(raw.get("id") or "").strip()
  provider_id = (
    _safe_api_id(requested_id)
    if requested_id
    else str(previous.get("id") or uuid.uuid4().hex)
  )
  name = _clean_text(
    raw.get("name", previous.get("name") or f"API {index + 1}"),
    maximum=80,
    field="API name",
  ) or f"API {index + 1}"
  base_url = _api_base_url(raw.get("baseUrl", previous.get("baseUrl") or ""))
  previous_base_url = str(previous.get("baseUrl") or "")
  base_url_changed = bool(previous_base_url) and (
    _normalized_api_base_url(base_url)
    != _normalized_api_base_url(previous_base_url)
  )
  api_key = _api_key_value(
    raw,
    previous,
    base_url_changed=base_url_changed,
  )
  return {
    "id": provider_id,
    "name": name,
    "baseUrl": base_url,
    "model": _clean_text(
      raw.get("model", previous.get("model") or ""),
      maximum=300,
      field="Model name",
    ),
    "apiKey": api_key,
    # The key is only ever sent back to the base URL it was entered for.
    "apiKeyBaseUrl": base_url if api_key else "",
  }


def _initial_api_settings(
  raw: dict[str, Any] | None = None,
  *,
  previous: dict[str, Any] | None = None,
) -> dict[str, Any]:
  raw = raw if isinstance(raw, dict) else {}
  previous = previous if isinstance(previous, dict) else {}
  previous_providers = previous.get("providers")
  providers: list[dict[str, Any]] = []
  if isinstance(previous_providers, list):
    providers = [
      copy.deepcopy(item)
      for item in previous_providers
      if isinstance(item, dict) and item.get("id")
    ]
  raw_providers = raw.get("providers")
  previous_by_id = {
    str(item.get("id")): item
    for item in previous_providers or []
    if isinstance(item, dict)
    if item.get("id")
  }
  is_multi_payload = isinstance(raw_providers, list)
  if is_multi_payload:
    if len(raw_providers) > MAX_API_PROVIDERS:
      raise PromptDataError(
        f"At most {MAX_API_PROVIDERS} API configs can be saved"
      )
    providers = []
    seen_ids: set[str] = set()
    for index, item in enumerate(raw_providers):
      requested_id = (
        str(item.get("id") or "").strip()
        if isinstance(item, dict)
        else ""
      )
      normalized = _normalized_api_provider(
        item,
        previous_by_id.get(requested_id),
        index=index,
      )
      if normalized["id"] in seen_ids:
        normalized["id"] = uuid.uuid4().hex
      seen_ids.add(normalized["id"])
      providers.append(normalized)
  else:
    legacy_fields = {
      key: raw[key]
      for key in ("name", "baseUrl", "model", "apiKey", "clearApiKey")
      if key in raw
    }
    if providers:
      active_index = next(
        (
          index
          for index, provider in enumerate(providers)
          if provider.get("id")
          in {
            previous.get("activeApiId"),
            previous.get("activeProviderId"),
          }
        ),
        0,
      )
      if legacy_fields:
        current = providers[active_index]
        providers[active_index] = _normalized_api_provider(
          {**current, **legacy_fields},
          current,
          index=active_index,
        )
    else:
      legacy_provider = {
        "id": "default",
        "name": raw.get("name") or "Default API",
        **{
          key: DEFAULT_API_CONFIG[key]
          for key in ("baseUrl", "model", "apiKey")
        },
        **legacy_fields,
      }
      providers = [
        _normalized_api_provider(
          legacy_provider,
          previous,
          index=0,
        )
      ]
  if not providers:
    providers = [
      _normalized_api_provider(
        {
          "id": "default",
          "name": "Default API",
          **{
            key: DEFAULT_API_CONFIG[key]
            for key in ("baseUrl", "model", "apiKey")
          },
        }
      )
    ]
  provider_ids = {item["id"] for item in providers}
  active_api_id = str(
    raw.get("activeApiId")
    or raw.get("activeProviderId")
    or previous.get("activeApiId")
    or previous.get("activeProviderId")
    or providers[0]["id"]
  )
  if active_api_id not in provider_ids:
    active_api_id = providers[0]["id"]
  previous_tasks = (
    previous.get("tasks")
    if isinstance(previous.get("tasks"), dict)
    else {}
  )
  raw_tasks = raw.get("tasks") if isinstance(raw.get("tasks"), dict) else {}
  tasks: dict[str, dict[str, str]] = {}
  for task in API_TASKS:
    task_source: dict[str, Any] = {}
    for source in (raw_tasks, previous_tasks):
      for task_id in (task, *API_TASK_MIGRATION_SOURCES.get(task, ())):
        candidate = source.get(task_id)
        if isinstance(candidate, dict) and (
          candidate.get("apiId")
          or candidate.get("providerId")
          or "model" in candidate
        ):
          task_source = candidate
          break
      if task_source:
        break
    source_api_id = str(
      task_source.get("apiId")
      or task_source.get("providerId")
      or ""
    )
    task_api_id = str(
      source_api_id
      or active_api_id
    )
    if task_api_id not in provider_ids:
      task_api_id = active_api_id
    if (
      (not source_api_id or source_api_id == task_api_id)
      and "model" in task_source
    ):
      default_model = task_source.get("model")
    elif not previous_tasks and not is_multi_payload:
      default_model = raw.get("model")
    else:
      default_model = ""
    tasks[task] = {
      "apiId": task_api_id,
      "model": _clean_text(
        default_model,
        maximum=300,
        field="Task model name",
      ),
    }
  return {
    "version": API_CONFIG_VERSION,
    "providers": providers,
    "activeApiId": active_api_id,
    "tasks": tasks,
    **_api_common_settings(raw, previous),
  }


def _public_api_provider(provider: dict[str, Any]) -> dict[str, Any]:
  public = {
    key: value
    for key, value in provider.items()
    if key != "apiKey"
  }
  key = str(provider.get("apiKey") or "")
  public["hasApiKey"] = bool(key)
  public["apiKey"] = "••••••••" if key else ""
  if key:
    public["apiKeyHint"] = "Saved"
  else:
    public["apiKeyHint"] = ""
  return public


def _load_api_settings(
  data_directory: str,
  *,
  include_secret: bool = False,
) -> dict[str, Any]:
  payload = _read_json(
    _api_config_path(data_directory),
    {"version": API_CONFIG_VERSION, "config": DEFAULT_API_CONFIG},
  )
  raw = payload.get("config")
  if not isinstance(raw, dict):
    raw = {}
  settings = _initial_api_settings(raw)
  if include_secret:
    return settings
  public = copy.deepcopy(settings)
  public["providers"] = [
    _public_api_provider(provider)
    for provider in settings["providers"]
  ]
  return public


def _active_provider(settings: dict[str, Any]) -> dict[str, Any]:
  active_api_id = str(settings.get("activeApiId") or "")
  providers = settings.get("providers")
  providers = providers if isinstance(providers, list) else []
  return next(
    (
      provider
      for provider in providers
      if isinstance(provider, dict) and provider.get("id") == active_api_id
    ),
    providers[0] if providers else {},
  )




def resolve_api_config(
  data_directory: str,
  task: str = "text",
  *,
  provider_id: str | None = None,
  model: str | None = None,
) -> dict[str, Any]:
  normalized_task = str(task or "text").strip().lower()
  if normalized_task not in API_TASKS:
    raise PromptDataError("Unknown API task type")
  settings = _load_api_settings(data_directory, include_secret=True)
  provider_map = {
    str(provider.get("id")): provider
    for provider in settings["providers"]
  }
  binding = settings["tasks"][normalized_task]
  selected_id = str(provider_id or binding.get("apiId") or settings["activeApiId"])
  provider = provider_map.get(selected_id) or _active_provider(settings)
  config = {
    key: copy.deepcopy(value)
    for key, value in settings.items()
    if key not in {"version", "providers", "activeApiId", "tasks"}
  }
  config.update(
    {
      "baseUrl": provider.get("baseUrl", ""),
      "model": str(model or binding.get("model") or provider.get("model") or ""),
      "apiKey": _provider_api_key(provider),
      "providerId": provider.get("id", ""),
      "providerName": provider.get("name", ""),
      "task": normalized_task,
    }
  )
  return config



def normalize_conversation_skill_ids(value: Any) -> list[str]:
  if not isinstance(value, (list, tuple)):
    return []
  result: list[str] = []
  for item in value:
    if not isinstance(item, str):
      continue
    skill_id = item.strip()
    if not skill_id or skill_id in result:
      continue
    result.append(skill_id)
    break
  return result


