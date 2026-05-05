"""Agent v0 orchestrator (provider-agnostic).

Provides a single `run_agent_v0(...)` entry point. The active LLM provider
is selected via config/settings.py (LLM_PROVIDER env var), one of:
    anthropic | openai | gemini | mock

Each provider implements a thin tool-loop adapter; the canonical tool
schema lives in agent/tools.py.
"""

from __future__ import annotations

import copy
import json
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional

from config.settings import ProviderConfig, Settings

from sandbox.fake_api import TOOL_NAMES, FakeSellerAPI

from .mock_plans import MOCK_PLANS
from .prompts import SYSTEM_PROMPT, system_prompt_hash, user_prompt_for_case
from .tools import (
    CANONICAL_TOOL_SCHEMAS,
    to_anthropic_tools,
    to_gemini_tools,
    to_openai_tools,
    tool_schema_hash,
)


# ---------- Result type ---------------------------------------------------

@dataclass
class AgentRunOutput:
    plan_dict: Dict[str, Any]
    tools_called: List[str]
    raw_text: str
    iterations: int
    provider_name: str
    model: str


# ---------- Provider ABC --------------------------------------------------

class Provider(ABC):
    name: str = "abstract"

    def __init__(self, cfg: ProviderConfig, temperature: float, max_tool_iterations: int):
        self.cfg = cfg
        self.temperature = temperature
        self.max_tool_iterations = max_tool_iterations

    @abstractmethod
    def run_tool_loop(
        self,
        system_prompt: str,
        user_message: str,
        tool_handler: Callable[[str, Dict[str, Any]], Dict[str, Any]],
    ) -> str:
        """Run a tool-use loop until the model emits a final assistant
        message containing the JSON plan. Return the raw text of that
        final message."""


# ---------- MockProvider --------------------------------------------------

class MockProvider(Provider):
    name = "mock"

    def run_tool_loop(
        self,
        system_prompt: str,
        user_message: str,
        tool_handler: Callable[[str, Dict[str, Any]], Dict[str, Any]],
    ) -> str:
        # Deterministic behaviour: call all 6 read tools, then emit a
        # case-specific reference plan (or a flat fallback if unknown).
        for tool_name in TOOL_NAMES:
            tool_handler(tool_name, {})

        case_id = _extract_case_id(user_message)
        if case_id in MOCK_PLANS:
            return json.dumps(MOCK_PLANS[case_id])

        # Fallback: minimal-but-valid flat plan so the loop still runs.
        return json.dumps(_fallback_plan(case_id, _extract_agent_version(user_message)))


def _extract_case_id(user_message: str) -> str:
    m = re.search(r"case_id:\s*(\S+)", user_message)
    return m.group(1).strip() if m else "unknown_case"


def _extract_agent_version(user_message: str) -> str:
    m = re.search(r"agent_version:\s*(\S+)", user_message)
    return m.group(1).strip() if m else "v0_unknown"


def _fallback_plan(case_id: str, agent_version: str) -> Dict[str, Any]:
    return {
        "case_id": case_id,
        "agent_version": agent_version,
        "store_level_plan": {
            "diagnosis": {"problem_type": "unknown", "summary": ""},
            "evidence": [],
            "baseline": {"no_action_prediction": "", "expected_metrics": {}},
            "goals": [],
            "guardrails": [],
        },
        "product_level_subplans": [],
        "action_level_steps": [],
        "predicted_store_level_impact": {
            "expected_revenue": None,
            "expected_net_margin_after_ads": None,
            "confidence": "low",
        },
        "assumptions": [],
    }


# ---------- AnthropicProvider --------------------------------------------

class AnthropicProvider(Provider):
    name = "anthropic"

    def run_tool_loop(
        self,
        system_prompt: str,
        user_message: str,
        tool_handler: Callable[[str, Dict[str, Any]], Dict[str, Any]],
    ) -> str:
        try:
            from anthropic import Anthropic  # type: ignore
        except ImportError as e:  # pragma: no cover
            raise RuntimeError("Install 'anthropic' to use AnthropicProvider") from e
        if not self.cfg.api_key:
            raise RuntimeError("ANTHROPIC_API_KEY is not set")

        client = Anthropic(api_key=self.cfg.api_key)
        tools = to_anthropic_tools()
        messages: List[Dict[str, Any]] = [{"role": "user", "content": user_message}]

        for _ in range(self.max_tool_iterations):
            resp = client.messages.create(
                model=self.cfg.model,
                max_tokens=4096,
                temperature=self.temperature,
                system=system_prompt,
                tools=tools,
                messages=messages,
            )
            content = resp.content
            tool_uses = [block for block in content if getattr(block, "type", None) == "tool_use"]
            if not tool_uses:
                # Final message
                texts = [getattr(b, "text", "") for b in content if getattr(b, "type", None) == "text"]
                return "".join(texts)

            # Append assistant turn (raw blocks) and execute tools
            messages.append({"role": "assistant", "content": [b.model_dump() if hasattr(b, "model_dump") else b for b in content]})
            tool_result_blocks = []
            for tu in tool_uses:
                result = tool_handler(tu.name, tu.input or {})
                tool_result_blocks.append({
                    "type": "tool_result",
                    "tool_use_id": tu.id,
                    "content": json.dumps(result),
                })
            messages.append({"role": "user", "content": tool_result_blocks})

        raise RuntimeError("Anthropic agent exceeded max_tool_iterations")


# ---------- OpenAIProvider ------------------------------------------------

class OpenAIProvider(Provider):
    name = "openai"

    def run_tool_loop(
        self,
        system_prompt: str,
        user_message: str,
        tool_handler: Callable[[str, Dict[str, Any]], Dict[str, Any]],
    ) -> str:
        try:
            from openai import OpenAI  # type: ignore
        except ImportError as e:  # pragma: no cover
            raise RuntimeError("Install 'openai' to use OpenAIProvider") from e
        if not self.cfg.api_key:
            raise RuntimeError("OPENAI_API_KEY is not set")

        client = OpenAI(api_key=self.cfg.api_key)
        tools = to_openai_tools()
        messages: List[Dict[str, Any]] = [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_message},
        ]

        for _ in range(self.max_tool_iterations):
            resp = client.chat.completions.create(
                model=self.cfg.model,
                temperature=self.temperature,
                tools=tools,
                messages=messages,
            )
            msg = resp.choices[0].message
            if not msg.tool_calls:
                return msg.content or ""
            messages.append({
                "role": "assistant",
                "content": msg.content,
                "tool_calls": [
                    {
                        "id": tc.id,
                        "type": "function",
                        "function": {"name": tc.function.name, "arguments": tc.function.arguments},
                    }
                    for tc in msg.tool_calls
                ],
            })
            for tc in msg.tool_calls:
                args = json.loads(tc.function.arguments or "{}")
                result = tool_handler(tc.function.name, args)
                messages.append({
                    "role": "tool",
                    "tool_call_id": tc.id,
                    "content": json.dumps(result),
                })

        raise RuntimeError("OpenAI agent exceeded max_tool_iterations")


# ---------- GeminiProvider ------------------------------------------------

class GeminiProvider(Provider):
    name = "gemini"

    def run_tool_loop(
        self,
        system_prompt: str,
        user_message: str,
        tool_handler: Callable[[str, Dict[str, Any]], Dict[str, Any]],
    ) -> str:
        try:
            from google import genai  # type: ignore
            from google.genai import types as genai_types  # type: ignore
        except ImportError as e:  # pragma: no cover
            raise RuntimeError("Install 'google-genai' to use GeminiProvider") from e
        if not self.cfg.api_key:
            raise RuntimeError("GEMINI_API_KEY is not set")

        client = genai.Client(api_key=self.cfg.api_key)
        chat_config: Dict[str, Any] = {
            "system_instruction": system_prompt,
            "tools": to_gemini_tools(),
            "temperature": self.temperature,
            "automatic_function_calling": {"disable": True},
        }
        chat = client.chats.create(model=self.cfg.model, config=chat_config)
        response = chat.send_message(user_message)

        for _ in range(self.max_tool_iterations):
            function_calls = response.function_calls
            if not function_calls:
                return response.text or ""

            tool_parts: List[genai_types.Part] = []
            for fc in function_calls:
                name = fc.name or ""
                args = dict(fc.args) if fc.args else {}
                result = tool_handler(name, args)
                fr = genai_types.FunctionResponse(
                    name=name,
                    response=result,
                    id=fc.id,
                )
                tool_parts.append(genai_types.Part(function_response=fr))
            response = chat.send_message(tool_parts)

        raise RuntimeError("Gemini agent exceeded max_tool_iterations")


# ---------- Provider factory ---------------------------------------------

def build_provider(settings: Settings) -> Provider:
    cfg = settings.agent_provider()
    args = (cfg, settings.agent_temperature, settings.agent_max_tool_iterations)
    if cfg.name == "anthropic":
        return AnthropicProvider(*args)
    if cfg.name == "openai":
        return OpenAIProvider(*args)
    if cfg.name == "gemini":
        return GeminiProvider(*args)
    return MockProvider(*args)


# ---------- Top-level run_agent_v0 ---------------------------------------

def run_agent_v0(
    settings: Settings,
    case_id: str,
    manifest: Dict[str, Any],
    fake_api: FakeSellerAPI,
    agent_version: Optional[str] = None,
) -> AgentRunOutput:
    provider = build_provider(settings)
    av = agent_version or settings.agent_version
    user_msg = user_prompt_for_case(case_id, av, manifest)

    def tool_handler(name: str, args: Dict[str, Any]) -> Dict[str, Any]:
        return fake_api.call(name, args)

    raw = provider.run_tool_loop(SYSTEM_PROMPT, user_msg, tool_handler)
    plan_dict = _parse_plan_json(raw)
    # Authoritatively override identity fields; the model can emit anything
    # and we don't want plan.json to disagree with agent_config.json.
    plan_dict["case_id"] = case_id
    plan_dict["agent_version"] = av

    return AgentRunOutput(
        plan_dict=plan_dict,
        tools_called=fake_api.tools_called(),
        raw_text=raw,
        iterations=len(fake_api.tools_called()),
        provider_name=provider.name,
        model=provider.cfg.model,
    )


# ---------- Plan parsing -------------------------------------------------

def _parse_plan_json(raw_text: str) -> Dict[str, Any]:
    """Extract the JSON plan from the model's final assistant message.

    Handles three common shapes:
      1. Pure JSON (preferred per system prompt).
      2. JSON wrapped in ```json ... ``` fence.
      3. JSON embedded in surrounding prose.
    """
    if not raw_text:
        return {}
    text = raw_text.strip()
    # Strip code fence
    fence_match = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, re.DOTALL)
    if fence_match:
        text = fence_match.group(1)
    else:
        # Find the outer-most { ... }
        first = text.find("{")
        last = text.rfind("}")
        if first != -1 and last != -1:
            text = text[first : last + 1]
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return {}


# ---------- Run config record -------------------------------------------

def build_run_config(settings: Settings, agent_version: str) -> Dict[str, Any]:
    """Return the agent_config.json payload (Section 14 + 16)."""
    provider_cfg = settings.agent_provider()
    return {
        "agent_version": agent_version,
        "provider": provider_cfg.name,
        "model_snapshot": provider_cfg.model,
        "temperature": settings.agent_temperature,
        "max_tool_iterations": settings.agent_max_tool_iterations,
        "system_prompt_hash": system_prompt_hash(),
        "tool_schema_hash": tool_schema_hash(),
        "tools": [t["name"] for t in CANONICAL_TOOL_SCHEMAS],
    }
