"""Cross-run comparison reader.

Loads multiple summary.jsonl files into a single in-memory table so the
caller can compare agent_versions per case_id.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Iterable, List


@dataclass
class SummaryRow:
    run_id: str
    agent_version: str
    case_id: str
    total_score: int
    sub_scores: Dict[str, int]
    failure_modes_count: int
    plan_valid: bool

    @classmethod
    def from_jsonl(cls, raw: Dict[str, Any]) -> "SummaryRow":
        sub = {
            "diagnosis_score": raw.get("diagnosis_score", 0),
            "evidence_score": raw.get("evidence_score", 0),
            "hierarchy_score": raw.get("hierarchy_score", 0),
            "action_score": raw.get("action_score", 0),
            "guardrail_score": raw.get("guardrail_score", 0),
            "baseline_score": raw.get("baseline_score", 0),
            "forecast_score": raw.get("forecast_score", 0),
        }
        return cls(
            run_id=raw["run_id"],
            agent_version=raw["agent_version"],
            case_id=raw["case_id"],
            total_score=raw.get("total_score", 0),
            sub_scores=sub,
            failure_modes_count=raw.get("failure_modes_count", 0),
            plan_valid=raw.get("plan_valid", False),
        )


def load_summary_jsonl(path: Path) -> List[SummaryRow]:
    rows: List[SummaryRow] = []
    if not path.exists():
        return rows
    with path.open("r", encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            rows.append(SummaryRow.from_jsonl(json.loads(line)))
    return rows


def load_runs(runs_root: Path) -> List[SummaryRow]:
    """Walk outputs/runs/ and collect all summary.jsonl rows."""
    runs_root = Path(runs_root)
    rows: List[SummaryRow] = []
    if not runs_root.exists():
        return rows
    for run_dir in sorted(runs_root.iterdir()):
        if not run_dir.is_dir():
            continue
        rows.extend(load_summary_jsonl(run_dir / "summary.jsonl"))
    return rows


def compare(rows: Iterable[SummaryRow]) -> Dict[str, Dict[str, int]]:
    """Return a dict of {case_id: {agent_version: total_score}}."""
    table: Dict[str, Dict[str, int]] = {}
    for row in rows:
        table.setdefault(row.case_id, {})[row.agent_version] = row.total_score
    return table
