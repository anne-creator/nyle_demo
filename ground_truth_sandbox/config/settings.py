"""Runtime settings for the ground truth sandbox.

Reads from .env (via python-dotenv) and exposes a single Settings object
plus helpers to resolve the active provider for the agent and the judge.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Literal, Optional

try:
    from dotenv import load_dotenv  # type: ignore
except ImportError:  # pragma: no cover
    def load_dotenv(*args, **kwargs):
        return False


ProviderName = Literal["anthropic", "openai", "gemini", "mock"]
_VALID_PROVIDERS: tuple[ProviderName, ...] = ("anthropic", "openai", "gemini", "mock")

REPO_ROOT = Path(__file__).resolve().parents[1]
load_dotenv(REPO_ROOT / ".env", override=False)


def _coerce_provider(value: Optional[str], default: ProviderName) -> ProviderName:
    if not value:
        return default
    v = value.strip().lower()
    if v not in _VALID_PROVIDERS:
        raise ValueError(
            f"Invalid provider '{value}'. Must be one of {_VALID_PROVIDERS}."
        )
    return v  # type: ignore[return-value]


@dataclass(frozen=True)
class ProviderConfig:
    name: ProviderName
    model: str
    api_key: Optional[str]


@dataclass(frozen=True)
class Settings:
    llm_provider: ProviderName
    judge_provider: ProviderName

    anthropic_model: str
    anthropic_api_key: Optional[str]

    openai_model: str
    openai_api_key: Optional[str]

    gemini_model: str
    gemini_api_key: Optional[str]

    agent_temperature: float
    agent_max_tool_iterations: int
    # If None, agent_version is auto-derived from the active provider+model.
    agent_version_override: Optional[str]
    # Number of trials per case (N=1 = single shot per spec Section 16).
    agent_n_trials: int

    repo_root: Path

    def provider_config(self, name: ProviderName) -> ProviderConfig:
        if name == "anthropic":
            return ProviderConfig(name, self.anthropic_model, self.anthropic_api_key)
        if name == "openai":
            return ProviderConfig(name, self.openai_model, self.openai_api_key)
        if name == "gemini":
            return ProviderConfig(name, self.gemini_model, self.gemini_api_key)
        if name == "mock":
            return ProviderConfig(name, "mock-deterministic-v0", None)
        raise ValueError(f"Unknown provider {name}")

    def agent_provider(self) -> ProviderConfig:
        return self.provider_config(self.llm_provider)

    def judge_provider_config(self) -> ProviderConfig:
        return self.provider_config(self.judge_provider)

    @property
    def agent_version(self) -> str:
        """Effective agent_version. Override wins; otherwise auto-derived
        from provider + model + temperature so the run id never lies about
        which model produced it (Section 14, Section 17.1)."""
        if self.agent_version_override:
            return self.agent_version_override
        return derive_agent_version(
            self.agent_provider(),
            self.agent_temperature,
            self.agent_max_tool_iterations,
        )


def derive_agent_version(
    provider: ProviderConfig,
    temperature: float,
    max_tool_iterations: int,
    agent_major: str = "v0",
) -> str:
    """Build a self-describing agent_version string.

    Format: v<major>_<provider><model_short>_t<temp>_<iters>tools
    Examples:
        v0_anth_sonnet46_t0_8tools
        v0_gem_25pro_t0_8tools
        v0_oai_4o_t0_8tools
        v0_mock_t0_8tools
    """
    short = _short_model_tag(provider.name, provider.model)
    temp_tag = _short_temp(temperature)
    return f"{agent_major}_{short}_t{temp_tag}_{max_tool_iterations}tools"


def _short_temp(temperature: float) -> str:
    if float(temperature).is_integer():
        return str(int(temperature))
    # 0.7 -> "07"
    return str(temperature).replace(".", "").replace("-", "neg")


def _short_model_tag(provider_name: str, model: str) -> str:
    """Compress 'claude-sonnet-4-6' -> 'anth_sonnet46', etc."""
    m = model.lower()
    if provider_name == "anthropic":
        # claude-sonnet-4-6, claude-opus-4-6, claude-haiku-4-5-20251001
        family = "sonnet" if "sonnet" in m else ("opus" if "opus" in m else ("haiku" if "haiku" in m else "claude"))
        digits = "".join(ch for ch in m.split(family, 1)[-1] if ch.isdigit())[:2]
        return f"anth_{family}{digits}"
    if provider_name == "gemini":
        # gemini-2.5-pro, gemini-2.5-flash
        tier = "pro" if "pro" in m else ("flash" if "flash" in m else "g")
        digits = "".join(ch for ch in m if ch.isdigit())[:2]
        return f"gem_{digits}{tier}"
    if provider_name == "openai":
        # gpt-4o-2024-11-20, gpt-5, o1-mini, o3
        # Take everything before the first 4-digit year-like token.
        head = m
        for sep in ("-2024", "-2025", "-2026"):
            if sep in head:
                head = head.split(sep, 1)[0]
                break
        head = head.replace("gpt-", "").replace("-", "")
        return f"oai_{head or 'unknown'}"
    if provider_name == "mock":
        return "mock"
    return f"{provider_name}_{m.replace('-', '')[:12]}"


def load_settings() -> Settings:
    raw_override = os.getenv("AGENT_VERSION") or None
    return Settings(
        llm_provider=_coerce_provider(os.getenv("LLM_PROVIDER"), "mock"),
        judge_provider=_coerce_provider(os.getenv("JUDGE_PROVIDER"), "mock"),
        anthropic_model=os.getenv("ANTHROPIC_MODEL", "claude-sonnet-4-6"),
        anthropic_api_key=os.getenv("ANTHROPIC_API_KEY") or None,
        openai_model=os.getenv("OPENAI_MODEL", "gpt-4o-2024-11-20"),
        openai_api_key=os.getenv("OPENAI_API_KEY") or None,
        gemini_model=os.getenv("GEMINI_MODEL", "gemini-2.5-pro"),
        gemini_api_key=os.getenv("GEMINI_API_KEY") or None,
        agent_temperature=float(os.getenv("AGENT_TEMPERATURE", "0")),
        agent_max_tool_iterations=int(os.getenv("AGENT_MAX_TOOL_ITERATIONS", "8")),
        agent_version_override=raw_override,
        agent_n_trials=int(os.getenv("AGENT_N_TRIALS", "1")),
        repo_root=REPO_ROOT,
    )


SETTINGS = load_settings()
