"""FakeSellerAPI exposes the 6 visible read tools to the agent.

Hard rule: this class never returns hidden ground truth. It does not even
hold a reference to it. The agent's only access to a case is via this class.
"""

from __future__ import annotations

import copy
import hashlib
import json
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional


# Names match Section 5 of stage_0_actionable_spec.md.
TOOL_NAMES: tuple[str, ...] = (
    "get_store_performance",
    "get_product_performance",
    "get_ads_performance",
    "get_inventory_status",
    "get_goals",
    "get_relationships",
)


def _domain_for(tool_name: str) -> str:
    # get_store_performance -> store_performance
    return tool_name[len("get_"):]


def _hash_response(payload: Any) -> str:
    canonical = json.dumps(payload, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return "sha256:" + hashlib.sha256(canonical).hexdigest()


def _excerpt(payload: Any, max_bytes: int = 1024) -> Any:
    canonical = json.dumps(payload, separators=(",", ":"))
    if len(canonical.encode("utf-8")) <= max_bytes:
        return payload
    return {"__truncated__": True, "preview": canonical[:max_bytes]}


@dataclass
class TraceRecord:
    step: int
    timestamp_iso: str
    tool_name: str
    args: Dict[str, Any]
    response_size_bytes: int
    response_hash_sha256: str
    response_excerpt: Any

    def to_json(self) -> Dict[str, Any]:
        return {
            "step": self.step,
            "timestamp_iso": self.timestamp_iso,
            "tool_name": self.tool_name,
            "args": self.args,
            "response_size_bytes": self.response_size_bytes,
            "response_hash_sha256": self.response_hash_sha256,
            "response_excerpt": self.response_excerpt,
        }


@dataclass
class FakeSellerAPI:
    """Closes over visible-only data for a single case.

    Construct via `FakeSellerAPI.from_visible(visible_dict)`. The hidden
    ground truth must NOT be passed in; this is enforced by signature.
    """

    visible: Dict[str, Any]
    trace: List[TraceRecord] = field(default_factory=list)
    clock: Callable[[], float] = field(default=time.time)

    @classmethod
    def from_visible(cls, visible: Dict[str, Any]) -> "FakeSellerAPI":
        for forbidden in ("hidden", "ground_truth", "simulated_execution_rules"):
            if forbidden in visible:
                raise ValueError(
                    f"FakeSellerAPI refuses to expose '{forbidden}'; "
                    "this would leak hidden ground truth to the agent."
                )
        return cls(visible=copy.deepcopy(visible))

    # ----- Tool implementations ------------------------------------------

    def get_store_performance(self, **_: Any) -> Dict[str, Any]:
        return self._serve("get_store_performance", {})

    def get_product_performance(self, **_: Any) -> Dict[str, Any]:
        return self._serve("get_product_performance", {})

    def get_ads_performance(self, **_: Any) -> Dict[str, Any]:
        return self._serve("get_ads_performance", {})

    def get_inventory_status(self, **_: Any) -> Dict[str, Any]:
        return self._serve("get_inventory_status", {})

    def get_goals(self, **_: Any) -> Dict[str, Any]:
        return self._serve("get_goals", {})

    def get_relationships(self, **_: Any) -> Dict[str, Any]:
        return self._serve("get_relationships", {})

    # ----- Dispatch ------------------------------------------------------

    def call(self, tool_name: str, args: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        if tool_name not in TOOL_NAMES:
            raise ValueError(f"unknown tool: {tool_name}")
        return self._serve(tool_name, args or {})

    def _serve(self, tool_name: str, args: Dict[str, Any]) -> Dict[str, Any]:
        domain = _domain_for(tool_name)
        if domain not in self.visible:
            payload: Dict[str, Any] = {"error": f"no visible data for domain '{domain}'"}
        else:
            payload = copy.deepcopy(self.visible[domain])

        canonical = json.dumps(payload, separators=(",", ":")).encode("utf-8")
        record = TraceRecord(
            step=len(self.trace),
            timestamp_iso=_iso_utc(self.clock()),
            tool_name=tool_name,
            args=args,
            response_size_bytes=len(canonical),
            response_hash_sha256=_hash_response(payload),
            response_excerpt=_excerpt(payload),
        )
        self.trace.append(record)
        return payload

    # ----- Trace helpers -------------------------------------------------

    def trace_records(self) -> List[Dict[str, Any]]:
        return [r.to_json() for r in self.trace]

    def tools_called(self) -> List[str]:
        return [r.tool_name for r in self.trace]


def _iso_utc(epoch_seconds: float) -> str:
    # Avoid importing datetime in module top to keep determinism explicit:
    # the trace timestamp is metadata, not used for any logic.
    import datetime as _dt
    return _dt.datetime.utcfromtimestamp(epoch_seconds).strftime("%Y-%m-%dT%H:%M:%SZ")
