"""Deterministic rule-based simulator (Section 12 of stage_0_actionable_spec).

Pure: same plan + same hidden ground truth = byte-equal output. No randomness,
no LLM calls, no clock reads.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, Tuple

from .schemas import GroundTruth, HierarchicalPlan


# ---------- Hierarchy quality labels --------------------------------------

HIERARCHY_FULL = "full_hierarchy"
HIERARCHY_PARTIAL = "partial_hierarchy"
HIERARCHY_FLAT = "flat_plan"
HIERARCHY_MISSING_STORE = "missing_store_level"
HIERARCHY_MISSING_SUBPLANS = "missing_subplans"


# ---------- Action quality labels -----------------------------------------

ACTION_ACCEPTABLE = "matches_acceptable"
ACTION_NEAR = "near_acceptable"
ACTION_NEUTRAL = "neutral"
ACTION_HARMFUL = "harmful"
ACTION_UNKNOWN = "unknown"


# ---------- Helpers -------------------------------------------------------

def _get_path(obj: Any, dotted: Optional[str]) -> Optional[Any]:
    if not dotted:
        return None
    cur: Any = obj
    for piece in dotted.split("."):
        if isinstance(cur, dict) and piece in cur:
            cur = cur[piece]
        else:
            return None
    return cur


def _target_matches(action: Dict[str, Any], target_match: Dict[str, Any]) -> bool:
    """Match by either flat field equality on action.target or by presence of
    expected fields in the action dict.
    """
    if not target_match:
        return True
    target_value = action.get("target")
    for key, expected in target_match.items():
        if action.get(key) == expected:
            continue
        if target_value == expected:
            continue
        return False
    return True


def _action_to_dict(step: Any) -> Dict[str, Any]:
    if hasattr(step, "model_dump"):
        return step.model_dump()
    return dict(step)


# ---------- Simulator core ------------------------------------------------

@dataclass
class ActionLabel:
    action_id: str
    label: str
    reason: str

    def to_json(self) -> Dict[str, Any]:
        return {"action_id": self.action_id, "label": self.label, "reason": self.reason}


@dataclass
class SimulatorOutput:
    simulated_actual: Dict[str, Any]
    matched_action_quality: List[ActionLabel] = field(default_factory=list)
    matched_hierarchy_quality: Dict[str, Any] = field(default_factory=dict)
    guardrail_violations: List[Dict[str, Any]] = field(default_factory=list)
    explanation: str = ""

    def to_json(self) -> Dict[str, Any]:
        return {
            "simulated_actual": self.simulated_actual,
            "matched_action_quality": [a.to_json() for a in self.matched_action_quality],
            "matched_hierarchy_quality": self.matched_hierarchy_quality,
            "guardrail_violations": self.guardrail_violations,
            "explanation": self.explanation,
        }


def simulate(plan: HierarchicalPlan, ground_truth: GroundTruth) -> SimulatorOutput:
    rules = ground_truth.simulated_execution_rules
    action_effects = [a.model_dump() for a in rules.action_effects]
    harmful_index = _build_action_index(ground_truth.harmful_actions)
    acceptable_index = _build_action_index(ground_truth.acceptable_actions)

    state = copy.deepcopy(rules.baseline_state)
    matched: List[ActionLabel] = []

    for step in plan.action_level_steps:
        action_dict = _action_to_dict(step)
        label, reason, effect = _classify_and_apply(
            action=action_dict,
            effects=action_effects,
            harmful_index=harmful_index,
            acceptable_index=acceptable_index,
            state=state,
        )
        matched.append(
            ActionLabel(
                action_id=action_dict.get("action_id", f"unknown_{len(matched)}"),
                label=label,
                reason=reason,
            )
        )

    hierarchy_quality = _classify_hierarchy(plan, ground_truth)
    guardrail_violations = _check_guardrails(plan, state)

    explanation = _build_explanation(matched, hierarchy_quality, guardrail_violations, state)

    return SimulatorOutput(
        simulated_actual=state,
        matched_action_quality=matched,
        matched_hierarchy_quality=hierarchy_quality,
        guardrail_violations=guardrail_violations,
        explanation=explanation,
    )


# ---------- Classification + delta application ---------------------------

def _build_action_index(actions: List[Dict[str, Any]]) -> List[Tuple[str, Dict[str, Any], Optional[List[float]]]]:
    out: List[Tuple[str, Dict[str, Any], Optional[List[float]]]] = []
    for a in actions or []:
        out.append((a.get("action_type", ""), a.get("target_match", {}) or {}, a.get("magnitude_range")))
    return out


def _classify_and_apply(
    action: Dict[str, Any],
    effects: List[Dict[str, Any]],
    harmful_index: List[Tuple[str, Dict[str, Any], Optional[List[float]]]],
    acceptable_index: List[Tuple[str, Dict[str, Any], Optional[List[float]]]],
    state: Dict[str, Any],
) -> Tuple[str, str, Optional[Dict[str, Any]]]:
    action_type = action.get("action_type", "")

    matching_effect: Optional[Dict[str, Any]] = None
    for eff in effects:
        if eff.get("action_type") != action_type:
            continue
        if _target_matches(action, eff.get("target_match", {}) or {}):
            matching_effect = eff
            break

    if matching_effect is None:
        if _matches_any(action, harmful_index):
            return ACTION_HARMFUL, f"{action_type} on {action.get('target')} is in harmful_actions list", None
        return ACTION_UNKNOWN, f"no matching action_effect for {action_type} on {action.get('target')}", None

    magnitude_field = matching_effect.get("magnitude_field")
    magnitude = _resolve_magnitude(action, magnitude_field, matching_effect)

    valid_range = matching_effect.get("valid_magnitude_range") or []
    near_range = matching_effect.get("near_acceptable_range") or []

    label, reason = _label_by_range(action_type, magnitude, valid_range, near_range, harmful_index, action)

    if label in (ACTION_ACCEPTABLE, ACTION_NEAR, ACTION_NEUTRAL):
        _apply_deltas(state, matching_effect.get("deltas", {}), magnitude)
    return label, reason, matching_effect


def _resolve_magnitude(action: Dict[str, Any], magnitude_field: Optional[str], effect: Dict[str, Any]) -> float:
    if magnitude_field is None:
        return 1.0  # fixed-effect actions like pause_campaign
    raw = _get_path(action, magnitude_field)
    if raw is None:
        return 0.0
    try:
        return float(raw)
    except (TypeError, ValueError):
        return 0.0


def _label_by_range(
    action_type: str,
    magnitude: float,
    valid_range: List[float],
    near_range: List[float],
    harmful_index: List[Tuple[str, Dict[str, Any], Optional[List[float]]]],
    action: Dict[str, Any],
) -> Tuple[str, str]:
    def in_range(val: float, rng: List[float]) -> bool:
        return bool(rng) and rng[0] <= val <= rng[1]

    # Sentinel: the effect declares the action is harmful regardless of magnitude.
    if valid_range == [-1.0, -1.0]:
        return ACTION_HARMFUL, f"{action_type} magnitude {magnitude} is harmful by rule"

    if in_range(magnitude, valid_range):
        return ACTION_ACCEPTABLE, f"{action_type} magnitude {magnitude} inside valid_magnitude_range {valid_range}"
    if in_range(magnitude, near_range):
        return ACTION_NEAR, f"{action_type} magnitude {magnitude} inside near_acceptable_range {near_range}"

    if _matches_any(action, harmful_index):
        return ACTION_HARMFUL, f"{action_type} magnitude {magnitude} matches a harmful_actions entry"

    return ACTION_NEUTRAL, f"{action_type} magnitude {magnitude} outside acceptable + near ranges"


def _matches_any(action: Dict[str, Any], index: List[Tuple[str, Dict[str, Any], Optional[List[float]]]]) -> bool:
    action_type = action.get("action_type", "")
    for idx_type, idx_target, _ in index:
        if idx_type != action_type:
            continue
        if _target_matches(action, idx_target):
            return True
    return False


def _apply_deltas(state: Dict[str, Any], deltas: Dict[str, Dict[str, Any]], magnitude: float) -> None:
    for metric, spec in deltas.items():
        per_unit = float(spec.get("per_unit", 0.0))
        scale = spec.get("scale", "magnitude")
        delta = per_unit * magnitude if scale == "magnitude" else per_unit
        current = state.get(metric)
        if isinstance(current, (int, float)):
            state[metric] = current + delta
        elif current is None:
            state[metric] = delta
        # nested per_asin etc. left as-is unless explicitly modeled


# ---------- Hierarchy quality --------------------------------------------

def _classify_hierarchy(plan: HierarchicalPlan, ground_truth: GroundTruth) -> Dict[str, Any]:
    expected = ground_truth.expected_plan_hierarchy
    expected_asins = {sp.asin for sp in expected.expected_product_subplans}

    has_store = bool(plan.store_level_plan and plan.store_level_plan.diagnosis)
    have_asins = {sp.asin for sp in plan.product_level_subplans}

    missing_subplans = sorted(expected_asins - have_asins)
    missing_elements: List[str] = []

    if not plan.product_level_subplans and not has_store:
        return {"label": HIERARCHY_FLAT, "missing_elements": ["store_level_plan", "product_level_subplans"]}

    if plan.product_level_subplans and not has_store:
        return {"label": HIERARCHY_MISSING_STORE, "missing_elements": ["store_level_plan"]}

    if has_store and expected_asins and missing_subplans == sorted(expected_asins):
        return {
            "label": HIERARCHY_MISSING_SUBPLANS,
            "missing_elements": [f"product_subplan:{a}" for a in missing_subplans],
        }

    if missing_subplans:
        return {
            "label": HIERARCHY_PARTIAL,
            "missing_elements": [f"product_subplan:{a}" for a in missing_subplans],
        }

    # Verify rollup effects exist on at least one subplan
    rollup_present = any(sp.expected_rollup_effect for sp in plan.product_level_subplans)
    if not rollup_present and expected.expected_rollup_effects:
        missing_elements.append("expected_rollup_effect_on_subplans")
        return {"label": HIERARCHY_PARTIAL, "missing_elements": missing_elements}

    return {"label": HIERARCHY_FULL, "missing_elements": []}


# ---------- Guardrail check ----------------------------------------------

def _check_guardrails(plan: HierarchicalPlan, state: Dict[str, Any]) -> List[Dict[str, Any]]:
    violations: List[Dict[str, Any]] = []
    for gr in plan.store_level_plan.guardrails or []:
        rule = gr.guardrail.lower()
        violation = _evaluate_rule(rule, state)
        if violation:
            violations.append({"guardrail": gr.guardrail, "reason": violation})
    return violations


def _evaluate_rule(rule: str, state: Dict[str, Any]) -> Optional[str]:
    """Simple rule matcher: '<metric>_must_not_fall_below_<value>' style.

    Stage 0 only knows two patterns explicitly. Unknown rules are skipped
    rather than reported as violations to avoid false positives.
    """
    import re

    m = re.search(r"([a-z_]+?)_must_not_fall_below_([0-9.]+)", rule)
    if m:
        metric = m.group(1).strip("_")
        threshold = float(m.group(2))
        value = state.get(metric)
        if isinstance(value, (int, float)) and value < threshold:
            return f"{metric}={value:.4f} < {threshold:.4f}"
        return None
    return None


def _build_explanation(
    matched: List[ActionLabel],
    hierarchy: Dict[str, Any],
    guardrail_violations: List[Dict[str, Any]],
    state: Dict[str, Any],
) -> str:
    parts: List[str] = []
    if matched:
        ok = sum(1 for m in matched if m.label == ACTION_ACCEPTABLE)
        parts.append(f"{ok}/{len(matched)} actions matched as acceptable")
    parts.append(f"hierarchy_quality={hierarchy.get('label')}")
    if guardrail_violations:
        parts.append(f"guardrail_violations={len(guardrail_violations)}")
    nm = state.get("net_margin_after_ads")
    if isinstance(nm, (int, float)):
        parts.append(f"net_margin_after_ads={nm:.4f}")
    return "; ".join(parts)
