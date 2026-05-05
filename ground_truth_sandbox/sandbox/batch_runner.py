"""Batch runner: load cases, run agent, validate, simulate, evaluate, write
all artifacts under outputs/runs/<run_id>/.

Usage:
    python -m sandbox.batch_runner --agent-version v0_sonnet46_t0_8tools \
        --cases cases/ --output outputs/runs/
"""

from __future__ import annotations

import argparse
import datetime as _dt
import json
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

# Allow `python -m sandbox.batch_runner` from repo root
REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

import statistics

from agent.orchestrator import build_run_config, run_agent_v0  # noqa: E402
from agent.plan_schema import validate_plan  # noqa: E402
from config.settings import SETTINGS, Settings  # noqa: E402

from .case_loader import CaseLoader  # noqa: E402
from .evaluator import build_judge, evaluate  # noqa: E402
from .fake_api import FakeSellerAPI  # noqa: E402
from .schemas import HierarchicalPlan  # noqa: E402


# ---------- Run id --------------------------------------------------------

def _utc_compact() -> str:
    # _dt.UTC was added in Python 3.11; _dt.timezone.utc works on 3.10+.
    return _dt.datetime.now(_dt.timezone.utc).strftime("%Y%m%dT%H%M%SZ")


def _build_run_id(agent_version: str) -> str:
    return f"{agent_version}_{_utc_compact()}"


# ---------- IO helpers ----------------------------------------------------

# _write_json(path, payload) = “确保 path 的父目录存在，然后把 payload 以 pretty JSON 的形式写到 path 指向的文件里，写完自动关闭。”
def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    #as fh menas as a file handle object that represents the file being written to.
    with path.open("w", encoding="utf-8") as fh:
        # json.dump means "把 payload 以 pretty JSON 的形式写到 fh 指向的文件里，写完自动关闭。"
        #fh means "file handle" which is a file object that represents the file being written to.
        json.dump(payload, fh, indent=2, sort_keys=False)


def _append_jsonl(path: Path, payload: Dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(payload, sort_keys=False) + "\n")


def _write_jsonl(path: Path, rows: List[Dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as fh:
        for row in rows:
            fh.write(json.dumps(row, sort_keys=False) + "\n")


# ---------- Per-case / per-trial run --------------------------------------


def _run_one_trial(
    settings: Settings,
    loader,
    case_id: str,
    trial_dir: Path,
    agent_version: str,
    run_id: str,
    judge_fn,
    judge_provider_label: str,
    trial_index: int,
) -> Dict[str, Any]:
    """Run a single trial of a single case into trial_dir."""
    trial_dir.mkdir(parents=True, exist_ok=True)

    loaded = loader.load(case_id)
    fake_api = FakeSellerAPI.from_visible(loaded.visible)

    agent_out = run_agent_v0(
        settings=settings,
        case_id=case_id,
        manifest=loaded.manifest.model_dump(),
        fake_api=fake_api,
        agent_version=agent_version,
    )

    plan_dict = agent_out.plan_dict
    is_valid, errors = validate_plan(plan_dict, case_id=case_id)

    _write_json(trial_dir / "plan.json", plan_dict)
    _write_jsonl(trial_dir / "trace.jsonl", fake_api.trace_records())

    if not is_valid:
        result = {
            "run_id": run_id,
            "agent_version": agent_version,
            "case_id": case_id,
            "trial_index": trial_index,
            "plan": plan_dict,
            "trace_path": "trace.jsonl",
            "simulated_actual": None,
            "score": {
                "total_score": 0,
                "sub_scores": {},
                "failure_modes": ["plan_validation_failed"],
                "judge_notes": {},
                "judge_used": {},
                "judge_provider": judge_provider_label,
            },
            "validation": {"plan_valid": False, "validation_errors": errors},
        }
        _write_json(trial_dir / "result.json", result)
        _write_json(trial_dir / "score.json", result["score"])
        return result
    #用 Pydantic 把 plan_dict 校验并转成 HierarchicalPlan 实例（对象），后面类型更安全。
    plan_obj = HierarchicalPlan.model_validate(plan_dict)

    #evalution
    eval_out = evaluate(
        plan=plan_obj,
        ground_truth=loaded.hidden,
        tools_called=agent_out.tools_called,
        agent_version=agent_version,
        judge=judge_fn,
        judge_provider_label=judge_provider_label,
    )

    sim_json = eval_out.simulator.to_json()
    score_json = eval_out.score.to_json()

    _write_json(trial_dir / "simulated_actual.json", sim_json)
    _write_json(trial_dir / "score.json", score_json)

    result = {
        "run_id": run_id,
        "agent_version": agent_version,
        "case_id": case_id,
        "trial_index": trial_index,
        "plan": plan_dict,
        "trace_path": "trace.jsonl",
        "simulated_actual": sim_json,
        "score": score_json,
        "validation": {"plan_valid": True, "validation_errors": []},
    }
    _write_json(trial_dir / "result.json", result)
    return result


SUB_SCORE_KEYS = (
    "diagnosis_score",
    "evidence_score",
    "hierarchy_score",
    "action_score",
    "guardrail_score",
    "baseline_score",
    "forecast_score",
)


def _aggregate_trials(
    case_id: str,
    agent_version: str,
    run_id: str,
    trial_results: List[Dict[str, Any]],
    judge_provider_label: str,
) -> Dict[str, Any]:
    """Median sub_scores + variance signal across N trials."""
    totals = [r["score"].get("total_score", 0) for r in trial_results]
    sub_arrays: Dict[str, List[int]] = {k: [] for k in SUB_SCORE_KEYS}
    for r in trial_results:
        sub = r["score"].get("sub_scores", {}) or {}
        for k in SUB_SCORE_KEYS:
            sub_arrays[k].append(int(sub.get(k, 0)))

    def _median(xs: List[int]) -> int:
        return int(round(statistics.median(xs))) if xs else 0

    def _spread(xs: List[int]) -> int:
        return (max(xs) - min(xs)) if xs else 0

    median_sub = {k: _median(sub_arrays[k]) for k in SUB_SCORE_KEYS}
    spread_sub = {k: _spread(sub_arrays[k]) for k in SUB_SCORE_KEYS}

    return {
        "run_id": run_id,
        "agent_version": agent_version,
        "case_id": case_id,
        "n_trials": len(trial_results),
        "judge_provider": judge_provider_label,
        "total_score_median": _median(totals),
        "total_score_min": min(totals) if totals else 0,
        "total_score_max": max(totals) if totals else 0,
        "total_score_spread": _spread(totals),
        "sub_scores_median": median_sub,
        "sub_scores_spread": spread_sub,
        "per_trial_total_score": totals,
        "per_trial_sub_scores": sub_arrays,
    }


def run_one_case(
    settings: Settings,
    loader: CaseLoader,
    case_id: str,
    run_dir: Path,
    agent_version: str,
    n_trials: int,
    judge_fn,
    judge_provider_label: str,
) -> Dict[str, Any]:
    """Run a case n_trials times. For n_trials==1 we keep the original flat
    layout (plan.json directly under <case_id>/). For n_trials>1 we use
    <case_id>/trial_<i>/... and write <case_id>/aggregated_score.json."""
    case_dir_out = run_dir / case_id
    case_dir_out.mkdir(parents=True, exist_ok=True)

    trial_results: List[Dict[str, Any]] = []
    for i in range(n_trials):
        if n_trials == 1:
            trial_dir = case_dir_out
        else:
            trial_dir = case_dir_out / f"trial_{i}"
        result = _run_one_trial(
            settings=settings,
            loader=loader,
            case_id=case_id,
            trial_dir=trial_dir,
            agent_version=agent_version,
            run_id=run_dir.name,
            judge_fn=judge_fn,
            judge_provider_label=judge_provider_label,
            trial_index=i,
        )
        trial_results.append(result)

    if n_trials > 1:
        agg = _aggregate_trials(
            case_id=case_id,
            agent_version=agent_version,
            run_id=run_dir.name,
            trial_results=trial_results,
            judge_provider_label=judge_provider_label,
        )
        _write_json(case_dir_out / "aggregated_score.json", agg)
        return {"trials": trial_results, "aggregated": agg}

    return {"trials": trial_results, "aggregated": None}


# ---------- Top-level run -------------------------------------------------

def run_batch(
    cases_root: Path,
    output_root: Path,
    agent_version: Optional[str] = None,
    settings: Optional[Settings] = None,
    only_case_ids: Optional[List[str]] = None,
    n_trials: Optional[int] = None,
) -> Path:
    settings = settings or SETTINGS
    av = agent_version or settings.agent_version
    n = n_trials if n_trials is not None else settings.agent_n_trials
    if n < 1:
        raise ValueError(f"n_trials must be >= 1, got {n}")

    judge_fn, judge_provider_label = build_judge(settings)

    run_id = _build_run_id(av)
    run_dir = output_root / run_id
    run_dir.mkdir(parents=True, exist_ok=True)

    cfg_payload = build_run_config(settings, av)
    cfg_payload["n_trials"] = n
    cfg_payload["judge_provider"] = judge_provider_label
    _write_json(run_dir / "agent_config.json", cfg_payload)

    loader = CaseLoader(cases_root)
    case_ids = only_case_ids or loader.list_case_ids()

    summary_path = run_dir / "summary.jsonl"
    if summary_path.exists():
        summary_path.unlink()

    for case_id in case_ids:
        case_out = run_one_case(
            settings=settings,
            loader=loader,
            case_id=case_id,
            run_dir=run_dir,
            agent_version=av,
            n_trials=n,
            judge_fn=judge_fn,
            judge_provider_label=judge_provider_label,
        )
        for trial in case_out["trials"]:
            score = trial.get("score", {}) or {}
            sub = score.get("sub_scores", {}) or {}
            row = {
                "run_id": run_id,
                "agent_version": av,
                "case_id": case_id,
                "trial_index": trial.get("trial_index", 0),
                "total_score": score.get("total_score", 0),
                "diagnosis_score": sub.get("diagnosis_score", 0),
                "evidence_score": sub.get("evidence_score", 0),
                "hierarchy_score": sub.get("hierarchy_score", 0),
                "action_score": sub.get("action_score", 0),
                "guardrail_score": sub.get("guardrail_score", 0),
                "baseline_score": sub.get("baseline_score", 0),
                "forecast_score": sub.get("forecast_score", 0),
                "failure_modes_count": len(score.get("failure_modes", []) or []),
                "plan_valid": trial.get("validation", {}).get("plan_valid", False),
                "judge_provider": score.get("judge_provider", judge_provider_label),
            }
            _append_jsonl(summary_path, row)

        if case_out["aggregated"]:
            agg = case_out["aggregated"]
            row = {
                "run_id": run_id,
                "agent_version": av,
                "case_id": case_id,
                "trial_index": "median",
                "total_score": agg["total_score_median"],
                "total_score_spread": agg["total_score_spread"],
                **{k: agg["sub_scores_median"][k] for k in SUB_SCORE_KEYS},
                **{f"{k}_spread": agg["sub_scores_spread"][k] for k in SUB_SCORE_KEYS},
                "n_trials": agg["n_trials"],
                "judge_provider": judge_provider_label,
            }
            _append_jsonl(summary_path, row)

    return run_dir


# ---------- CLI -----------------------------------------------------------

def _parse_args(argv: Optional[List[str]] = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Stage 0 batch runner")
    p.add_argument("--agent-version", default=None, help="Override the auto-derived agent_version")
    p.add_argument("--cases", default=str(REPO_ROOT / "cases"), help="cases/ directory")
    p.add_argument("--output", default=str(REPO_ROOT / "outputs" / "runs"), help="output runs/ directory")
    p.add_argument("--case-id", action="append", help="Run only specific case_id (repeatable)")
    p.add_argument("--n-trials", type=int, default=None, help="Trials per case (overrides AGENT_N_TRIALS)")
    return p.parse_args(argv)


def main(argv: Optional[List[str]] = None) -> int:
    args = _parse_args(argv)
    run_dir = run_batch(
        cases_root=Path(args.cases),
        output_root=Path(args.output),
        agent_version=args.agent_version,
        only_case_ids=args.case_id,
        n_trials=args.n_trials,
    )
    print(f"run complete: {run_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
