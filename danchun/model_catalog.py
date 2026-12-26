"""Build a Codex model_catalog_json document from synced model ids.

The shape mirrors the model entries that Codex accepts in model_catalog_json.
Every model returned by a relay gets the same conservative capability profile;
the relay/model still decides whether a request actually succeeds.
"""
from __future__ import annotations

import copy
import json
from typing import Iterable

_CONTEXT = 128000

_BASE_MODEL = {
    "additional_speed_tiers": [],
    "auto_compact_token_limit": int(_CONTEXT * 0.9),
    "availability_nux": None,
    "base_instructions": (
        "You are Codex, a coding agent. You and the user share the same workspace "
        "and collaborate to achieve the user's goals."
    ),
    "context_window": _CONTEXT,
    "default_reasoning_level": "high",
    "default_reasoning_summary": "none",
    "description": "",
    "display_name": "",
    "effective_context_window_percent": 95,
    "experimental_supported_tools": [],
    "input_modalities": ["text"],
    "max_context_window": _CONTEXT,
    "priority": 1000,
    "service_tiers": [],
    "shell_type": "shell_command",
    "slug": "",
    "support_verbosity": False,
    "supported_in_api": True,
    "supported_reasoning_levels": [
        {"description": "Fast responses with lighter reasoning", "effort": "low"},
        {"description": "Greater reasoning depth for complex problems", "effort": "high"},
        {"description": "Maximum reasoning depth for the hardest problems", "effort": "max"},
    ],
    "supports_image_detail_original": False,
    "supports_parallel_tool_calls": False,
    "supports_reasoning_summaries": False,
    "supports_search_tool": False,
    "truncation_policy": {"limit": 10000, "mode": "bytes"},
    "upgrade": None,
    "visibility": "list",
}


def dedupe_models(models: Iterable[str]) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()
    for raw in models:
        if not isinstance(raw, str):
            continue
        model = raw.strip()
        if not model or len(model) > 256 or "\n" in model or "\r" in model or "\x00" in model:
            continue
        if model not in seen:
            seen.add(model)
            result.append(model)
    return result


def catalog_models(models: Iterable[str], default_model: str) -> list[str]:
    ordered = dedupe_models(models)
    default = (default_model or "").strip()
    if not default:
        return ordered
    # Codex respects catalog priority; put the current default model first.
    return [default] + [model for model in ordered if model != default]


def make_model_entry(model_id: str, index: int) -> dict:
    entry = copy.deepcopy(_BASE_MODEL)
    entry["slug"] = model_id
    entry["display_name"] = model_id
    entry["description"] = "由单纯科技从当前接口同步"
    entry["priority"] = 1000 + index
    return entry


def build_catalog(models: Iterable[str]) -> dict:
    ids = dedupe_models(models)
    return {"models": [make_model_entry(model, i) for i, model in enumerate(ids)]}


def catalog_json(models: Iterable[str]) -> str:
    return json.dumps(build_catalog(models), ensure_ascii=False, indent=2) + "\n"
