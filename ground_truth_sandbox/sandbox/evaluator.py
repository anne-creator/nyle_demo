"""Evaluator orchestrates simulator + scoring and (optionally) wires an LLM
judge for the qualitative sub_scores.

Run flow per case:
    plan = agent_run_outputs.plan
    sim_out = simulate(plan, ground_truth)
    score = aggregate(plan, ground_truth, sim_out, tools_called, agent_version, judge_fn)

The LLM judge:
- judge_provider == "mock" or unconfigured → judge=None (deterministic
  substring fallback inside scoring.py). judge_used[*] = False.
- judge_provider in {"anthropic","openai","gemini"} with api_key set →
  a thin single-call judge is returned. judge_used[*] = True.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, List, Optional, Tuple

from config.settings import ProviderConfig, Settings

from .schemas import GroundTruth, HierarchicalPlan
from .scoring import JudgeFn, ScoreResult, aggregate
from .simulator import SimulatorOutput, simulate


@dataclass
class EvaluationOutputs:
    plan: HierarchicalPlan
    simulator: SimulatorOutput
    score: ScoreResult


def evaluate(
    plan: HierarchicalPlan,
    ground_truth: GroundTruth,
    tools_called: List[str],
    agent_version: str,
    judge: Optional[JudgeFn] = None,
    judge_provider_label: str = "fallback",
) -> EvaluationOutputs:
    sim_out = simulate(plan, ground_truth)
    score = aggregate(
        plan,
        ground_truth,
        sim_out,
        tools_called,
        agent_version,
        judge,
        judge_provider_label=judge_provider_label,
    )
    return EvaluationOutputs(plan=plan, simulator=sim_out, score=score)


# ----- Judge factory ------------------------------------------------------

def build_judge(settings: Settings) -> Tuple[Optional[JudgeFn], str]:
    """Return (judge_fn, provider_label) based on settings.judge_provider.

    Returns (None, "fallback") when no LLM judge can be invoked. Returns
    a real callable + provider label when one is configured.
    """
    cfg = settings.judge_provider_config()
    if cfg.name == "mock":
        return None, "fallback"
    if not cfg.api_key:
        return None, f"fallback (judge_provider={cfg.name} but no api_key)"

    if cfg.name == "anthropic":
        return _anthropic_judge(cfg), f"anthropic:{cfg.model}"
    if cfg.name == "openai":
        return _openai_judge(cfg), f"openai:{cfg.model}"
    if cfg.name == "gemini":
        return _gemini_judge(cfg), f"gemini:{cfg.model}"
    return None, f"fallback (unknown judge_provider={cfg.name})"


# ----- Mock judge (preserved for tests) -----------------------------------

def deterministic_mock_judge() -> JudgeFn:
    """A judge that always returns the most-permissive label. Tests only."""

    def _judge(prompt: str, allowed_labels: List[str]) -> Tuple[str, str]:
        if "partial" in allowed_labels:
            return "partial", "deterministic_mock_judge: returned 'partial'"
        return allowed_labels[0], f"deterministic_mock_judge: returned '{allowed_labels[0]}'"

    return _judge


# ----- Real LLM judges ----------------------------------------------------
#
# Each judge is a thin single-call wrapper at temperature 0. The judge gets
# a structured prompt and a list of allowed labels; it returns one label
# from that list and a short note. We force the model to answer with just
# the label string so parsing is trivial and deterministic.


def _coerce_label(raw: str, allowed_labels: List[str]) -> str:
    s = (raw or "").strip().lower().strip(".'\"`")
    for lbl in allowed_labels:
        if lbl.lower() == s:
            return lbl
    # First label substring match
    for lbl in allowed_labels:
        if lbl.lower() in s:
            return lbl
    # Fall back to the most-permissive middle label if available
    if "partial" in allowed_labels:
        return "partial"
    return allowed_labels[-1]


def _judge_instructions(allowed_labels: List[str]) -> str:
    return (
        "Reply with ONLY one of these labels and nothing else: "
        + ", ".join(f"'{l}'" for l in allowed_labels)
        + "."
    )


def _anthropic_judge(cfg: ProviderConfig) -> JudgeFn:
    def _judge(prompt: str, allowed_labels: List[str]) -> Tuple[str, str]:
        try:
            from anthropic import Anthropic  # type: ignore
        except ImportError as e:  # pragma: no cover
            raise RuntimeError("Install 'anthropic' to use Anthropic judge") from e
        client = Anthropic(api_key=cfg.api_key)
        full = prompt + "\n\n" + _judge_instructions(allowed_labels)
        resp = client.messages.create(
            model=cfg.model,
            max_tokens=16,
            temperature=0,
            messages=[{"role": "user", "content": full}],
        )
        text = "".join(getattr(b, "text", "") for b in resp.content if getattr(b, "type", None) == "text")
        label = _coerce_label(text, allowed_labels)
        return label, f"anthropic_judge:{cfg.model} -> '{label}' (raw='{text.strip()[:60]}')"

    return _judge


def _openai_judge(cfg: ProviderConfig) -> JudgeFn:
    def _judge(prompt: str, allowed_labels: List[str]) -> Tuple[str, str]:
        try:
            from openai import OpenAI  # type: ignore
        except ImportError as e:  # pragma: no cover
            raise RuntimeError("Install 'openai' to use OpenAI judge") from e
        client = OpenAI(api_key=cfg.api_key)
        full = prompt + "\n\n" + _judge_instructions(allowed_labels)
        resp = client.chat.completions.create(
            model=cfg.model,
            temperature=0,
            messages=[{"role": "user", "content": full}],
        )
        text = (resp.choices[0].message.content or "").strip()
        label = _coerce_label(text, allowed_labels)
        return label, f"openai_judge:{cfg.model} -> '{label}' (raw='{text[:60]}')"

    return _judge


def _gemini_judge(cfg: ProviderConfig) -> JudgeFn:
    def _judge(prompt: str, allowed_labels: List[str]) -> Tuple[str, str]:
        try:
            import google.generativeai as genai  # type: ignore
        except ImportError as e:  # pragma: no cover
            raise RuntimeError("Install 'google-generativeai' to use Gemini judge") from e
        genai.configure(api_key=cfg.api_key)
        model = genai.GenerativeModel(
            cfg.model,
            generation_config={"temperature": 0, "max_output_tokens": 16},
        )
        full = prompt + "\n\n" + _judge_instructions(allowed_labels)
        resp = model.generate_content(full)
        text = ""
        try:
            text = resp.text or ""
        except Exception:
            if resp.candidates:
                for part in resp.candidates[0].content.parts:
                    text += getattr(part, "text", "") or ""
        label = _coerce_label(text, allowed_labels)
        return label, f"gemini_judge:{cfg.model} -> '{label}' (raw='{text.strip()[:60]}')"

    return _judge
