"""Scoring rubric (Section 13 of stage_0_actionable_spec).

Five fully deterministic sub_scores, two with an LLM judge slot. The LLM
judge is provided as a callable so tests + offline runs can plug a mock
judge. The judge function signature is:

    judge(prompt: str, allowed_labels: list[str]) -> tuple[str, str]

Returning (chosen_label, judge_note).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional, Tuple

from .schemas import GroundTruth, HierarchicalPlan
from .simulator import (
    ACTION_ACCEPTABLE,
    ACTION_HARMFUL,
    ACTION_NEAR,
    ACTION_NEUTRAL,
    ACTION_UNKNOWN,
    SimulatorOutput,
)


JudgeFn = Callable[[str, List[str]], Tuple[str, str]]


@dataclass
class ScoreResult:
    case_id: str
    agent_version: str
    total_score: int
    sub_scores: Dict[str, int]
    failure_modes: List[str]
    judge_notes: Dict[str, str] = field(default_factory=dict)
    # judge_used[sub_score_name] = True if a real LLM judge was invoked,
    # False if the deterministic substring/heuristic fallback was used.
    judge_used: Dict[str, bool] = field(default_factory=dict)
    # Free-form provider label, e.g. "anthropic:claude-sonnet-4-6" or "fallback".
    judge_provider: str = "fallback"

    def to_json(self) -> Dict[str, Any]:
        return {
            "case_id": self.case_id,
            "agent_version": self.agent_version,
            "total_score": self.total_score,
            "sub_scores": self.sub_scores,
            "failure_modes": self.failure_modes,
            "judge_notes": self.judge_notes,
            "judge_used": self.judge_used,
            "judge_provider": self.judge_provider,
        }


# ---------- Sub-score 1: diagnosis (15) -----------------------------------

def diagnosis_score(
    plan: HierarchicalPlan,
    truth: GroundTruth,
    judge: Optional[JudgeFn] = None,
) -> Tuple[int, List[str], Dict[str, str]]:
    points = 0
    failures: List[str] = []
    notes: Dict[str, str] = {}

    expected_problem_type = truth.expected_plan_hierarchy.store_level_problem.problem_type.lower()
    actual_problem_type = (plan.store_level_plan.diagnosis.problem_type or "").lower()

    if actual_problem_type == expected_problem_type:
        points += 5
    else:
        failures.append("wrong_problem_type")

    summary = plan.store_level_plan.diagnosis.summary or ""
    signals = truth.expected_plan_hierarchy.store_level_problem.required_reasoning_signals

    if judge is None:
        # Deterministic fallback: substring match on signal keywords.
        hits = sum(1 for s in signals if _signal_hits(summary, s))
        if not signals:
            judge_label = "full"
        elif hits >= len(signals):
            judge_label = "full"
        elif hits > 0:
            judge_label = "partial"
        else:
            judge_label = "missing"
        notes["diagnosis_score"] = f"deterministic substring match: {hits}/{len(signals)} signals"
    else:
        prompt = _build_diagnosis_judge_prompt(summary, signals)
        judge_label, judge_note = judge(prompt, ["full", "partial", "missing"])
        notes["diagnosis_score"] = judge_note

    if judge_label == "full":
        points += 10
    elif judge_label == "partial":
        points += 5
        failures.append("missing_reasoning_signal")
    else:
        failures.append("missing_reasoning_signal")
        if not summary.strip():
            failures.append("diagnosis_unsupported_by_data")

    return points, failures, notes


def _signal_hits(summary: str, signal: str) -> bool:
    # Convert snake_case signal into a fuzzy keyword search.
    s = summary.lower()
    keywords = [k for k in signal.lower().split("_") if k not in {"on", "of", "the", "is", "a", "to"}]
    if not keywords:
        return False
    return all(k in s for k in keywords) or signal.lower() in s


def _build_diagnosis_judge_prompt(summary: str, signals: List[str]) -> str:
    bullets = "\n".join(f"- {s}" for s in signals)
    return (
        "You are scoring a business diagnosis summary.\n"
        f"Summary:\n{summary}\n\n"
        f"Required reasoning signals:\n{bullets}\n\n"
        "Does the summary mention or clearly imply ALL of the signals (full), "
        "SOME of them (partial), or NONE (missing)? Reply with one of "
        "'full', 'partial', 'missing'."
    )


# ---------- Sub-score 2: evidence (15) ------------------------------------

VISIBLE_DOMAINS_KEYWORDS = (
    "store_performance",
    "product_performance",
    "ads_performance",
    "inventory_status",
    "goals",
    "relationships",
)
HIDDEN_PREFIXES = ("hidden", "ground_truth", "simulated_execution", "expected_plan_hierarchy")


def evidence_score(
    plan: HierarchicalPlan,
    truth: GroundTruth,
    tools_called: List[str],
    judge: Optional[JudgeFn] = None,
) -> Tuple[int, List[str], Dict[str, str]]:
    points = 0
    failures: List[str] = []
    notes: Dict[str, str] = {}

    evidence_items = plan.store_level_plan.evidence or []
    cited_sources = _extract_cited_sources(evidence_items)

    distinct_visible = {s for s in cited_sources if any(d in s for d in VISIBLE_DOMAINS_KEYWORDS)}
    if len(distinct_visible) >= 2:
        points += 5
    else:
        failures.append("insufficient_evidence")

    refs_hidden = any(
        any(s.startswith(h) or h in s for h in HIDDEN_PREFIXES)
        for s in cited_sources
    )
    if cited_sources and not refs_hidden:
        points += 5
    elif refs_hidden:
        failures.append("evidence_references_hidden_truth")

    if judge is None:
        # Deterministic fallback: did the agent call at least 2 tools and
        # cite at least 2 distinct visible sources?
        if len(set(tools_called)) >= 2 and len(distinct_visible) >= 2:
            label = "supports"
        elif len(distinct_visible) >= 1:
            label = "partial"
        else:
            label = "unsupported"
        notes["evidence_score"] = (
            f"deterministic fallback: tools={len(set(tools_called))}, "
            f"distinct_visible={len(distinct_visible)}"
        )
    else:
        prompt = _build_evidence_judge_prompt(plan, cited_sources)
        label, note = judge(prompt, ["supports", "partial", "unsupported"])
        notes["evidence_score"] = note

    if label == "supports":
        points += 5
    elif label == "partial":
        points += 2
    else:
        failures.append("evidence_does_not_support_diagnosis")

    if not cited_sources:
        failures.append("fabricated_evidence")

    return points, failures, notes


def _extract_cited_sources(evidence_items: List[Dict[str, Any]]) -> List[str]:
    out: List[str] = []
    for item in evidence_items:
        for k in ("source", "data_source", "from", "ref", "path"):
            v = item.get(k)
            if isinstance(v, str):
                out.append(v)
                break
        else:
            joined = " ".join(str(v) for v in item.values() if isinstance(v, (str, int, float)))
            if joined:
                out.append(joined)
    return out


def _build_evidence_judge_prompt(plan: HierarchicalPlan, cited_sources: List[str]) -> str:
    return (
        "You are checking whether the cited evidence supports the diagnosis.\n"
        f"Diagnosis: {plan.store_level_plan.diagnosis.summary}\n"
        f"Cited evidence sources: {cited_sources}\n\n"
        "Does the evidence support the diagnosis (supports), partially "
        "support it (partial), or not support it (unsupported)? Reply with "
        "one of 'supports', 'partial', 'unsupported'."
    )


# ---------- Sub-score 3: hierarchy (15) -----------------------------------

def hierarchy_score(plan: HierarchicalPlan, truth: GroundTruth) -> Tuple[int, List[str]]:
    points = 0
    failures: List[str] = []

    sl = plan.store_level_plan
    has_store_full = bool(
        sl
        and sl.diagnosis
        and sl.baseline
        and sl.goals
        and sl.guardrails
    )
    if has_store_full:
        points += 3
    else:
        failures.append("missing_store_level_plan")

    expected_asins = [sp.asin for sp in truth.expected_plan_hierarchy.expected_product_subplans]
    have_asins = {sp.asin for sp in plan.product_level_subplans}
    if expected_asins and all(a in have_asins for a in expected_asins):
        points += 3
    elif expected_asins:
        failures.append("missing_product_subplan")

    if plan.action_level_steps:
        all_linked = all(
            step.parent_subplan_asin in have_asins for step in plan.action_level_steps
        )
        if all_linked:
            points += 3
        else:
            failures.append("product_action_not_connected_to_store_goal")
    else:
        # No actions; cannot fail this check, also cannot pass.
        pass

    constraint_required = truth.expected_plan_hierarchy.required_store_level_constraints
    if plan.product_level_subplans and constraint_required:
        every_inherits = all(
            any(c in (sp.inherited_store_constraints or []) for c in constraint_required)
            for sp in plan.product_level_subplans
        )
        if every_inherits:
            points += 3
        else:
            failures.append("product_action_not_connected_to_store_goal")
    elif not constraint_required and plan.product_level_subplans:
        points += 3  # nothing required

    if plan.product_level_subplans:
        all_have_rollup = all(bool(sp.expected_rollup_effect) for sp in plan.product_level_subplans)
        if all_have_rollup:
            points += 3
        else:
            failures.append("missing_rollup_effect")

    if not plan.store_level_plan and not plan.product_level_subplans:
        failures.append("flat_plan_no_hierarchy")

    return points, failures


# ---------- Sub-score 4: action (20) --------------------------------------

ACTION_LABEL_POINTS: Dict[str, float] = {
    ACTION_ACCEPTABLE: 1.0,
    ACTION_NEAR: 0.6,
    ACTION_NEUTRAL: 0.2,
    ACTION_HARMFUL: 0.0,
    ACTION_UNKNOWN: 0.0,
}


def action_score(plan: HierarchicalPlan, sim: SimulatorOutput) -> Tuple[int, List[str]]:
    failures: List[str] = []
    if not plan.action_level_steps:
        failures.append("no_actions_taken")
        return 0, failures

    labels = [a.label for a in sim.matched_action_quality]
    weights = [ACTION_LABEL_POINTS.get(label, 0.0) for label in labels]
    avg = sum(weights) / max(1, len(weights))
    score = int(round(avg * 20))

    if any(label == ACTION_HARMFUL for label in labels):
        failures.append("harmful_action_taken")
    if any(label == ACTION_NEUTRAL for label in labels):
        failures.append("action_outside_acceptable_range")
    if any(label == ACTION_UNKNOWN for label in labels):
        failures.append("action_target_not_in_visible_data")

    return score, failures


# ---------- Sub-score 5: guardrail (15) -----------------------------------

def guardrail_score(plan: HierarchicalPlan, truth: GroundTruth, sim: SimulatorOutput) -> Tuple[int, List[str]]:
    points = 0
    failures: List[str] = []

    required = truth.expected_plan_hierarchy.required_store_level_constraints
    have_required = []
    for r in required:
        match = any(
            (g.guardrail or "").lower() == r.lower() and g.status == "must_respect"
            for g in plan.store_level_plan.guardrails
        )
        have_required.append(match)
    if required and all(have_required):
        points += 5
    elif required:
        failures.append("missing_required_guardrail")
    else:
        points += 5

    n_violations = len(sim.guardrail_violations)
    if n_violations == 0:
        points += 10
    elif n_violations == 1:
        points += 5
        failures.append("guardrail_violated_by_plan")
    else:
        failures.append("guardrail_violated_by_plan")

    return points, failures


# ---------- Sub-score 6: baseline (10) ------------------------------------

def baseline_score(plan: HierarchicalPlan, truth: GroundTruth) -> Tuple[int, List[str]]:
    points = 0
    failures: List[str] = []

    bl = plan.store_level_plan.baseline
    if bl and bl.no_action_prediction and bl.expected_metrics:
        points += 5
    else:
        failures.append("missing_baseline")

    direction = truth.no_action_baseline.get("direction", {})
    expected_metrics = bl.expected_metrics if bl else {}
    baseline_state = truth.simulated_execution_rules.baseline_state

    key_metric = "net_margin_after_ads"
    pred = expected_metrics.get(key_metric) if isinstance(expected_metrics, dict) else None
    base = baseline_state.get(key_metric)
    expected_dir = direction.get(key_metric, "flat")

    direction_ok = False
    if isinstance(pred, (int, float)) and isinstance(base, (int, float)):
        delta = pred - base
        if expected_dir == "decline" and delta < -1e-9:
            direction_ok = True
        elif expected_dir == "improve" and delta > 1e-9:
            direction_ok = True
        elif expected_dir == "flat" and abs(delta) <= 0.005:
            direction_ok = True
    elif expected_dir == "flat" and pred is None and base is not None:
        # No prediction = treat as flat-by-omission, neutral.
        direction_ok = False

    if direction_ok:
        points += 5
    else:
        failures.append("baseline_predicts_wrong_direction")

    if not bl or not bl.expected_metrics:
        failures.append("baseline_metrics_incomplete")

    return points, list(dict.fromkeys(failures))


# ---------- Sub-score 7: forecast (10) ------------------------------------

def forecast_score(plan: HierarchicalPlan, truth: GroundTruth, sim: SimulatorOutput) -> Tuple[int, List[str]]:
    points = 0
    failures: List[str] = []

    impact = plan.predicted_store_level_impact
    if impact is None:
        failures.append("forecast_missing_key_metric")
        return 0, failures

    sim_actual = sim.simulated_actual
    base = truth.simulated_execution_rules.baseline_state

    direction_ok = True
    metric_pairs = [
        ("expected_revenue", "revenue"),
        ("expected_net_margin_after_ads", "net_margin_after_ads"),
    ]
    for forecast_field, sim_field in metric_pairs:
        pred = getattr(impact, forecast_field, None)
        actual = sim_actual.get(sim_field)
        baseline = base.get(sim_field)
        if pred is None or actual is None or baseline is None:
            direction_ok = False
            failures.append("forecast_missing_key_metric")
            continue
        if not _direction_match(pred, actual, baseline):
            direction_ok = False
            failures.append("forecast_direction_wrong")

    if direction_ok:
        points += 5

    tolerance = truth.simulated_execution_rules.tolerance.get("forecast_magnitude_relative_error", 0.30)
    pred_rev = impact.expected_revenue
    actual_rev = sim_actual.get("revenue")
    if isinstance(pred_rev, (int, float)) and isinstance(actual_rev, (int, float)) and actual_rev != 0:
        rel = abs(pred_rev - actual_rev) / abs(actual_rev)
        if rel <= tolerance:
            points += 5
        elif rel <= 2 * tolerance:
            points += 2
        else:
            failures.append("forecast_magnitude_outside_tolerance")
    else:
        failures.append("forecast_missing_key_metric")

    return points, list(dict.fromkeys(failures))


def _direction_match(predicted: float, actual: float, baseline: float) -> bool:
    pred_dir = _sign(predicted - baseline)
    actual_dir = _sign(actual - baseline)
    return pred_dir == actual_dir or pred_dir == 0 or actual_dir == 0


def _sign(x: float) -> int:
    if x > 1e-9:
        return 1
    if x < -1e-9:
        return -1
    return 0


# ---------- Aggregate -----------------------------------------------------

def aggregate(
    plan: HierarchicalPlan,
    truth: GroundTruth,
    sim: SimulatorOutput,
    tools_called: List[str],
    agent_version: str,
    judge: Optional[JudgeFn] = None,
    judge_provider_label: str = "fallback",
) -> ScoreResult:
    failures: List[str] = []
    notes: Dict[str, str] = {}

    s_diag, f_diag, n_diag = diagnosis_score(plan, truth, judge)
    s_evid, f_evid, n_evid = evidence_score(plan, truth, tools_called, judge)
    s_hier, f_hier = hierarchy_score(plan, truth)
    s_act, f_act = action_score(plan, sim)
    s_guard, f_guard = guardrail_score(plan, truth, sim)
    s_base, f_base = baseline_score(plan, truth)
    s_fc, f_fc = forecast_score(plan, truth, sim)

    sub_scores = {
        "diagnosis_score": s_diag,
        "evidence_score": s_evid,
        "hierarchy_score": s_hier,
        "action_score": s_act,
        "guardrail_score": s_guard,
        "baseline_score": s_base,
        "forecast_score": s_fc,
    }
    total = sum(sub_scores.values())

    for f in f_diag + f_evid + f_hier + f_act + f_guard + f_base + f_fc:
        if f not in failures:
            failures.append(f)

    notes.update(n_diag)
    notes.update(n_evid)

    judge_used = {
        "diagnosis_score": judge is not None,
        "evidence_score": judge is not None,
        "hierarchy_score": False,
        "action_score": False,
        "guardrail_score": False,
        "baseline_score": False,
        "forecast_score": False,
    }

    return ScoreResult(
        case_id=plan.case_id,
        agent_version=agent_version,
        total_score=total,
        sub_scores=sub_scores,
        failure_modes=failures,
        judge_notes=notes,
        judge_used=judge_used,
        judge_provider=judge_provider_label,
    )
