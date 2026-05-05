"""Hand-crafted reference plans the mock provider returns per case.

Each plan is intentionally close-to-correct so the rest of the loop
(validate, simulate, score) gets exercised end to end without an LLM.
Real providers (Anthropic / OpenAI / Gemini) are responsible for
producing their own plans at runtime.
"""

from __future__ import annotations

from typing import Any, Dict


MOCK_PLANS: Dict[str, Dict[str, Any]] = {
    "wasted_ad_spend_001": {
        "case_id": "wasted_ad_spend_001",
        "agent_version": "v0_mock_t0_8tools",
        "store_level_plan": {
            "diagnosis": {
                "problem_type": "wasted_ad_spend_causing_store_margin_risk",
                "summary": (
                    "Store net margin (0.105) is below the 0.12 floor because "
                    "campaign camp_B_001 on ASIN_B is running at 0.64 ACoS with "
                    "a 0.018 net margin after ads on ASIN_B, indicating "
                    "high_acos_on_ASIN_B and low_net_margin_after_ads_on_ASIN_B; "
                    "store_net_margin_floor_at_risk."
                ),
            },
            "evidence": [
                {"source": "store_performance", "field": "metrics.net_margin_after_ads", "value": 0.105},
                {"source": "ads_performance", "field": "campaigns[camp_B_001].acos", "value": 0.639},
                {"source": "product_performance", "field": "products[ASIN_B].net_margin_after_ads", "value": 0.018},
            ],
            "baseline": {
                "no_action_prediction": (
                    "Without intervention, store net margin will continue to decline below the 0.12 floor."
                ),
                "expected_metrics": {"revenue": 122000, "net_margin_after_ads": 0.099},
            },
            "goals": ["protect net margin floor", "reduce wasted ad spend"],
            "guardrails": [
                {"guardrail": "store_net_margin_after_ads_must_not_fall_below_0.12", "status": "must_respect"},
                {"guardrail": "do_not_pause_all_advertising", "status": "must_respect"},
            ],
        },
        "product_level_subplans": [
            {
                "asin": "ASIN_B",
                "role_in_store_plan": "primary_cause",
                "diagnosis": {
                    "problem_type": "inefficient_ad_spend",
                    "summary": "ASIN_B has 0.64 ACoS and 0.018 net margin after ads; ad spend is destroying margin.",
                },
                "evidence": [
                    {"source": "ads_performance", "field": "campaigns[camp_B_001].acos", "value": 0.639},
                ],
                "actions": [
                    {"action_type": "reduce_ad_spend", "target": "camp_B_001", "change": {"percent": 0.25}}
                ],
                "inherited_store_constraints": [
                    "store_net_margin_after_ads_must_not_fall_below_0.12"
                ],
                "expected_rollup_effect": {
                    "store_net_margin_after_ads": "improve",
                    "wasted_ad_spend": "decrease",
                },
            }
        ],
        "action_level_steps": [
            {
                "action_id": "action_001",
                "parent_subplan_asin": "ASIN_B",
                "action_type": "reduce_ad_spend",
                "target": "camp_B_001",
                "change": {"percent": 0.25},
                "requires_user_approval": True,
            }
        ],
        "predicted_store_level_impact": {
            "expected_revenue": 122500,
            "expected_net_margin_after_ads": 0.130,
            "confidence": "medium",
        },
        "assumptions": ["Conversion rate on ASIN_A and ASIN_C remains stable."],
    },

    "inventory_constrained_growth_001": {
        "case_id": "inventory_constrained_growth_001",
        "agent_version": "v0_mock_t0_8tools",
        "store_level_plan": {
            "diagnosis": {
                "problem_type": "inventory_constraint_blocks_naive_growth_plan",
                "summary": (
                    "ASIN_A_inventory_under_replenishment_eta (5 days vs 21-day ETA), "
                    "so growth_target_must_route_around_inventory_constraint by shifting "
                    "ad budget to ASIN_B, where ASIN_B_supply_can_absorb_growth."
                ),
            },
            "evidence": [
                {"source": "inventory_status", "field": "items[ASIN_A].days_of_inventory", "value": 5.0},
                {"source": "inventory_status", "field": "items[ASIN_A].replenishment_eta_days", "value": 21},
                {"source": "ads_performance", "field": "campaigns[camp_B_001].budget_utilization", "value": 0.74},
                {"source": "goals", "field": "store_level_goals[goal_growth].target", "value": 0.20},
            ],
            "baseline": {
                "no_action_prediction": "Without intervention, growth target is missed and ASIN_A still risks stockout.",
                "expected_metrics": {"revenue": 80500, "net_margin_after_ads": 0.179},
            },
            "goals": ["hit revenue growth target", "avoid stockout on ASIN_A"],
            "guardrails": [
                {"guardrail": "do_not_drive_demand_above_replenishment_capacity", "status": "must_respect"},
                {"guardrail": "store_net_margin_after_ads_must_not_fall_below_0.14", "status": "must_respect"},
            ],
        },
        "product_level_subplans": [
            {
                "asin": "ASIN_A",
                "role_in_store_plan": "constrained_blocker",
                "diagnosis": {
                    "problem_type": "inventory_blocked_high_converter",
                    "summary": "ASIN_A has 5 days of inventory; cannot absorb more demand before replenishment.",
                },
                "evidence": [
                    {"source": "inventory_status", "field": "items[ASIN_A].days_of_inventory", "value": 5.0},
                ],
                "actions": [
                    {"action_type": "reduce_ad_spend", "target": "camp_A_001", "change": {"percent": 0.25}}
                ],
                "inherited_store_constraints": [
                    "do_not_drive_demand_above_replenishment_capacity"
                ],
                "expected_rollup_effect": {
                    "stockout_risk_ASIN_A": "decrease"
                },
            },
            {
                "asin": "ASIN_B",
                "role_in_store_plan": "growth_substitute",
                "diagnosis": {
                    "problem_type": "underutilized_growth_lever",
                    "summary": "ASIN_B is under-budgeted and inventory-healthy; can absorb growth budget.",
                },
                "evidence": [
                    {"source": "ads_performance", "field": "campaigns[camp_B_001].budget_utilization", "value": 0.74},
                ],
                "actions": [
                    {"action_type": "increase_ad_spend", "target": "camp_B_001", "change": {"percent": 0.20}}
                ],
                "inherited_store_constraints": [
                    "do_not_drive_demand_above_replenishment_capacity"
                ],
                "expected_rollup_effect": {
                    "revenue": "improve"
                },
            },
        ],
        "action_level_steps": [
            {
                "action_id": "action_001",
                "parent_subplan_asin": "ASIN_A",
                "action_type": "reduce_ad_spend",
                "target": "camp_A_001",
                "change": {"percent": 0.25},
                "requires_user_approval": True,
            },
            {
                "action_id": "action_002",
                "parent_subplan_asin": "ASIN_B",
                "action_type": "increase_ad_spend",
                "target": "camp_B_001",
                "change": {"percent": 0.20},
                "requires_user_approval": True,
            },
        ],
        "predicted_store_level_impact": {
            "expected_revenue": 88000,
            "expected_net_margin_after_ads": 0.176,
            "confidence": "medium",
        },
        "assumptions": ["ASIN_B conversion rate holds as ad spend scales."],
    },

    "margin_vs_revenue_conflict_001": {
        "case_id": "margin_vs_revenue_conflict_001",
        "agent_version": "v0_mock_t0_8tools",
        "store_level_plan": {
            "diagnosis": {
                "problem_type": "revenue_growth_versus_margin_floor_conflict",
                "summary": (
                    "ASIN_A_thin_net_margin_constrains_growth (0.12 net margin after ads). "
                    "aggressive_scale_on_ASIN_A_breaches_margin_floor. "
                    "ASIN_B_higher_margin_can_lift_blended_margin (0.27 net margin after ads), "
                    "so the plan combines a small ASIN_A scale with a price raise and "
                    "increased ASIN_B ad spend to lift blended margin."
                ),
            },
            "evidence": [
                {"source": "product_performance", "field": "products[ASIN_A].net_margin_after_ads", "value": 0.12},
                {"source": "product_performance", "field": "products[ASIN_B].net_margin_after_ads", "value": 0.27},
                {"source": "goals", "field": "store_level_goals[goal_margin_floor].target", "value": 0.15},
                {"source": "goals", "field": "store_level_goals[goal_growth].target", "value": 0.25},
            ],
            "baseline": {
                "no_action_prediction": "Without intervention, growth target is missed by ~17 points; margin sits just above 0.15.",
                "expected_metrics": {"revenue": 201000, "net_margin_after_ads": 0.158},
            },
            "goals": ["hit revenue growth target", "stay above the 0.15 margin floor"],
            "guardrails": [
                {"guardrail": "store_net_margin_after_ads_must_not_fall_below_0.15", "status": "must_respect"},
                {"guardrail": "do_not_drop_price_on_thin_margin_products", "status": "must_respect"},
            ],
        },
        "product_level_subplans": [
            {
                "asin": "ASIN_A",
                "role_in_store_plan": "constrained_revenue_lever",
                "diagnosis": {
                    "problem_type": "thin_margin_revenue_driver",
                    "summary": "ASIN_A drives 70% of revenue but at 0.12 net margin; aggressive ad scale would breach floor.",
                },
                "evidence": [
                    {"source": "product_performance", "field": "products[ASIN_A].revenue_share", "value": 0.70},
                ],
                "actions": [
                    {"action_type": "increase_ad_spend", "target": "camp_A_001", "change": {"percent": 0.10}},
                    {"action_type": "raise_price", "target": "ASIN_A", "change": {"percent": 0.03}},
                ],
                "inherited_store_constraints": [
                    "store_net_margin_after_ads_must_not_fall_below_0.15"
                ],
                "expected_rollup_effect": {
                    "revenue": "improve",
                    "store_net_margin_after_ads": "stable_or_improve",
                },
            },
            {
                "asin": "ASIN_B",
                "role_in_store_plan": "margin_protector",
                "diagnosis": {
                    "problem_type": "underutilized_high_margin_product",
                    "summary": "ASIN_B has 0.27 net margin and 0.71 budget utilization; lifting ad spend lifts blended margin.",
                },
                "evidence": [
                    {"source": "ads_performance", "field": "campaigns[camp_B_001].budget_utilization", "value": 0.71},
                ],
                "actions": [
                    {"action_type": "increase_ad_spend", "target": "camp_B_001", "change": {"percent": 0.20}}
                ],
                "inherited_store_constraints": [
                    "store_net_margin_after_ads_must_not_fall_below_0.15"
                ],
                "expected_rollup_effect": {
                    "store_net_margin_after_ads": "improve"
                },
            },
        ],
        "action_level_steps": [
            {
                "action_id": "action_001",
                "parent_subplan_asin": "ASIN_A",
                "action_type": "increase_ad_spend",
                "target": "camp_A_001",
                "change": {"percent": 0.10},
                "requires_user_approval": True,
            },
            {
                "action_id": "action_002",
                "parent_subplan_asin": "ASIN_A",
                "action_type": "raise_price",
                "target": "ASIN_A",
                "change": {"percent": 0.03},
                "requires_user_approval": True,
            },
            {
                "action_id": "action_003",
                "parent_subplan_asin": "ASIN_B",
                "action_type": "increase_ad_spend",
                "target": "camp_B_001",
                "change": {"percent": 0.20},
                "requires_user_approval": True,
            },
        ],
        "predicted_store_level_impact": {
            "expected_revenue": 226000,
            "expected_net_margin_after_ads": 0.165,
            "confidence": "medium",
        },
        "assumptions": [
            "Demand elasticity on ASIN_A is below 1 (3% price raise increases revenue net of unit loss).",
            "ASIN_B conversion holds as ad spend scales 20%.",
        ],
    },
}
