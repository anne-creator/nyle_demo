"""Tool schemas exposed to the agent v0 model.

Each provider adapts these into its native shape (Anthropic tool_use,
OpenAI function calling, Gemini function calling). The schema below is the
canonical source.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any, Dict, List

from sandbox.fake_api import TOOL_NAMES


def _empty_object_schema(description: str) -> Dict[str, Any]:
    return {
        "type": "object",
        "properties": {},
        "additionalProperties": False,
        "description": description,
    }


CANONICAL_TOOL_SCHEMAS: List[Dict[str, Any]] = [
    {
        "name": "get_store_performance",
        "description": "Return store-level performance metrics for the case window.",
        "input_schema": _empty_object_schema("No arguments. Returns the visible store_performance object."),
    },
    {
        "name": "get_product_performance",
        "description": "Return per-product performance for the case window.",
        "input_schema": _empty_object_schema("No arguments. Returns the visible product_performance object."),
    },
    {
        "name": "get_ads_performance",
        "description": "Return per-campaign ads performance for the case window.",
        "input_schema": _empty_object_schema("No arguments. Returns the visible ads_performance object."),
    },
    {
        "name": "get_inventory_status",
        "description": "Return per-ASIN inventory snapshot.",
        "input_schema": _empty_object_schema("No arguments. Returns the visible inventory_status object."),
    },
    {
        "name": "get_goals",
        "description": "Return store-level + product-level goals and hard guardrails.",
        "input_schema": _empty_object_schema("No arguments. Returns the visible goals object."),
    },
    {
        "name": "get_relationships",
        "description": "Return graph nodes + edges describing how products, campaigns, and goals connect.",
        "input_schema": _empty_object_schema("No arguments. Returns the visible relationships object."),
    },
]

assert {t["name"] for t in CANONICAL_TOOL_SCHEMAS} == set(TOOL_NAMES)


def tool_schema_hash() -> str:
    canonical = json.dumps(CANONICAL_TOOL_SCHEMAS, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return "sha256:" + hashlib.sha256(canonical).hexdigest()


# ----- Provider adapters --------------------------------------------------

def to_anthropic_tools() -> List[Dict[str, Any]]:
    return [
        {"name": t["name"], "description": t["description"], "input_schema": t["input_schema"]}
        for t in CANONICAL_TOOL_SCHEMAS
    ]


def to_openai_tools() -> List[Dict[str, Any]]:
    return [
        {
            "type": "function",
            "function": {
                "name": t["name"],
                "description": t["description"],
                "parameters": t["input_schema"],
            },
        }
        for t in CANONICAL_TOOL_SCHEMAS
    ]


def _gemini_parameters(schema: Dict[str, Any]) -> Dict[str, Any]:
    """Gemini's Schema proto omits several JSON Schema keywords OpenAI accepts."""

    def drop_unsupported(obj: Any) -> Any:
        if isinstance(obj, dict):
            return {
                k: drop_unsupported(v)
                for k, v in obj.items()
                if k not in ("additionalProperties", "additional_properties")
            }
        if isinstance(obj, list):
            return [drop_unsupported(x) for x in obj]
        return obj

    return drop_unsupported(schema)


def to_gemini_tools() -> List[Dict[str, Any]]:
    return [
        {
            "function_declarations": [
                {
                    "name": t["name"],
                    "description": t["description"],
                    "parameters": _gemini_parameters(t["input_schema"]),
                }
                for t in CANONICAL_TOOL_SCHEMAS
            ]
        }
    ]
