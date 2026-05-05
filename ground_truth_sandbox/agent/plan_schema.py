"""Plan validator (Section 11 of stage_0_actionable_spec).

Returns (is_valid, errors). Used by batch_runner before simulation.
"""

from __future__ import annotations

from typing import Any, Dict, List, Tuple

from sandbox.schemas import HierarchicalPlan


HIDDEN_PREFIXES = ("hidden", "ground_truth", "simulated_execution", "expected_plan_hierarchy")


def validate_plan(plan_dict: Dict[str, Any], case_id: str) -> Tuple[bool, List[str]]:
    errors: List[str] = []

    required_top = [
        "case_id",
        "agent_version",
        "store_level_plan",
        "product_level_subplans",
        "action_level_steps",
        "predicted_store_level_impact",
    ]
    for key in required_top:
        if key not in plan_dict:
            errors.append(f"missing top-level field '{key}'")

    if errors:
        return False, errors

    if plan_dict.get("case_id") != case_id:
        errors.append(
            f"plan.case_id '{plan_dict.get('case_id')}' does not match expected '{case_id}'"
        )

    sl = plan_dict.get("store_level_plan", {})
    if "baseline" not in sl:
        errors.append("store_level_plan.baseline missing")

    actions = plan_dict.get("action_level_steps", []) or []
    subplans = plan_dict.get("product_level_subplans", []) or []
    subplan_asins = {sp.get("asin") for sp in subplans}

    for step in actions:
        parent = step.get("parent_subplan_asin")
        if not parent or parent not in subplan_asins:
            errors.append(
                f"action_level_step '{step.get('action_id')}' references unknown subplan '{parent}'"
            )

    evidence = sl.get("evidence", []) or []
    for ev in evidence:
        joined = " ".join(str(v) for v in ev.values() if isinstance(v, (str, int, float))).lower()
        if any(h in joined for h in HIDDEN_PREFIXES):
            errors.append("evidence references hidden ground truth (no agent should ever see it)")
            break

    if subplans:
        flat_only = not sl.get("diagnosis")
        if flat_only:
            errors.append("flat action list with no store-level diagnosis")

    # Confirm Pydantic shape
    try:
        HierarchicalPlan.model_validate(plan_dict)
    except Exception as e:  # noqa: BLE001
        errors.append(f"pydantic validation failed: {e}")

    return (len(errors) == 0), errors
