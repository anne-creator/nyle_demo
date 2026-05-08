"""
endpoint_to_graph.py

Skeleton mapping from each of the 7 production API endpoints to Neo4j
nodes and relationships, following schema.md (v0.1).

This file is INTENTIONALLY a thin skeleton. Each function:
  * Accepts the raw API response dict (matching data_api_file.md schemas)
  * Returns a list of UpsertOp objects describing what to write to Neo4j
  * Does NOT execute Cypher — that's the orchestrator's job (loader.py, TBD)

Why split mapping from execution:
  * Mapping is pure (testable with fixtures, no DB needed)
  * Execution layer can batch, retry, transact independently
  * Loader changes don't risk schema drift; schema.md is the contract
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any, Iterable


# ---------------------------------------------------------------------------
# Upsert op DSL
# ---------------------------------------------------------------------------

@dataclass
class NodeUpsert:
    """One MERGE on a node, then SET properties."""
    labels: list[str]                  # e.g. ["MetricSnapshot", "AdsSnapshot"]
    merge_keys: dict[str, Any]         # uniqueness keys (must match constraints.cypher)
    set_props: dict[str, Any]          # properties to SET after MERGE


@dataclass
class EdgeUpsert:
    """One MERGE on a relationship between two nodes identified by their merge_keys."""
    from_labels: list[str]
    from_keys: dict[str, Any]
    rel_type: str                       # e.g. "OF_SCOPE", "CAUSES_REVENUE"
    to_labels: list[str]
    to_keys: dict[str, Any]
    set_props: dict[str, Any] = field(default_factory=dict)


UpsertOp = NodeUpsert | EdgeUpsert


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _snapshot_key(kind: str, scope_id: str, snapshot_date: date, time_window: str) -> str:
    """Composite key matching constraints.cypher uniqueness."""
    return f"{kind}|{scope_id}|{snapshot_date.isoformat()}|{time_window}"


def _ensure_daily_anchor(snapshot_date: date, time_window: str) -> NodeUpsert:
    return NodeUpsert(
        labels=["DailySnapshot"],
        merge_keys={"date": snapshot_date},
        set_props={"time_window": time_window},
    )


def _link_to_scope_and_date(
    snapshot_labels: list[str],
    snapshot_keys: dict[str, Any],
    scope_labels: list[str],
    scope_keys: dict[str, Any],
    snapshot_date: date,
) -> list[UpsertOp]:
    return [
        EdgeUpsert(
            from_labels=snapshot_labels, from_keys=snapshot_keys,
            rel_type="OF_SCOPE",
            to_labels=scope_labels, to_keys=scope_keys,
        ),
        EdgeUpsert(
            from_labels=snapshot_labels, from_keys=snapshot_keys,
            rel_type="ON_DATE",
            to_labels=["DailySnapshot"], to_keys={"date": snapshot_date},
        ),
    ]


# ---------------------------------------------------------------------------
# Per endpoint mappers
# Each function takes (payload, scope, date, window) and returns ops.
# `scope` is a tuple like ("Store", "store_demo_001") or ("Campaign", "camp_A_001").
# ---------------------------------------------------------------------------

def map_ads(
    payload: dict[str, Any],
    scope_label: str,
    scope_key_field: str,
    scope_key_value: str,
    snapshot_date: date,
    time_window: str,
) -> list[UpsertOp]:
    """AdsExecutiveSummaryResponseSchema → :AdsSnapshot."""
    sk = _snapshot_key("ads", scope_key_value, snapshot_date, time_window)
    snap_labels = ["MetricSnapshot", "AdsSnapshot"]
    snap_keys = {"snapshot_key": sk}
    snap_props = {
        "date": snapshot_date,
        "time_window": time_window,
        "granularity": "total",
        "ad_sales": payload.get("ad_sales"),
        "ad_spend": payload.get("ad_spend"),
        "ad_impressions": payload.get("ad_impressions"),
        "ad_ctr": payload.get("ad_ctr"),
        "ad_clicks": payload.get("ad_clicks"),
        "ad_cvr": payload.get("ad_cvr"),
        "ad_orders": payload.get("ad_orders"),
        "ad_units_sold": payload.get("ad_units_sold"),
        "acos": payload.get("acos"),
        "roas": payload.get("roas"),
        "cpc": payload.get("cpc"),
        "cpm": payload.get("cpm"),
        "time_in_budget": payload.get("time_in_budget"),
        "ad_tos_is": payload.get("ad_tos_is"),
        "ads_non_optimal_spend": payload.get("ads_non_optimal_spend"),
        "fetched_at": datetime.utcnow(),
        "source_endpoint": "ads_executive_summary",
    }
    ops: list[UpsertOp] = [
        _ensure_daily_anchor(snapshot_date, time_window),
        NodeUpsert(labels=snap_labels, merge_keys=snap_keys, set_props=snap_props),
    ]
    ops.extend(_link_to_scope_and_date(
        snap_labels, snap_keys,
        [scope_label], {scope_key_field: scope_key_value},
        snapshot_date,
    ))
    return ops


def map_attribution(payload, scope_label, scope_key_field, scope_key_value, snapshot_date, time_window):
    """AttributionExecutiveSummaryResponseSchema → :AttributionSnapshot."""
    sk = _snapshot_key("attribution", scope_key_value, snapshot_date, time_window)
    snap_labels = ["MetricSnapshot", "AttributionSnapshot"]
    snap_keys = {"snapshot_key": sk}
    fields = [
        "attribution_sales", "attribution_spend", "attribution_impressions",
        "attribution_ctr", "attribution_clicks", "attribution_cvr",
        "attribution_orders", "attribution_units_sold",
        "attribution_acos", "attribution_roas", "attribution_cpc", "attribution_cpm",
    ]
    snap_props = {f: payload.get(f) for f in fields}
    snap_props.update({
        "date": snapshot_date, "time_window": time_window,
        "fetched_at": datetime.utcnow(),
        "source_endpoint": "attribution_executive_summary",
    })
    return [
        _ensure_daily_anchor(snapshot_date, time_window),
        NodeUpsert(snap_labels, snap_keys, snap_props),
        *_link_to_scope_and_date(snap_labels, snap_keys,
                                 [scope_label], {scope_key_field: scope_key_value},
                                 snapshot_date),
    ]


def map_organic(payload, scope_label, scope_key_field, scope_key_value, snapshot_date, time_window):
    """OrganicExecutiveSummaryResponseSchema → :OrganicSnapshot."""
    sk = _snapshot_key("organic", scope_key_value, snapshot_date, time_window)
    snap_labels = ["MetricSnapshot", "OrganicSnapshot"]
    snap_keys = {"snapshot_key": sk}
    fields = [
        "organic_sales", "organic_impressions", "organic_ctr",
        "organic_clicks", "organic_cvr", "organic_orders", "organic_units_sold",
    ]
    snap_props = {f: payload.get(f) for f in fields}
    snap_props.update({
        "date": snapshot_date, "time_window": time_window,
        "fetched_at": datetime.utcnow(),
        "source_endpoint": "organic_executive_summary",
    })
    return [
        _ensure_daily_anchor(snapshot_date, time_window),
        NodeUpsert(snap_labels, snap_keys, snap_props),
        *_link_to_scope_and_date(snap_labels, snap_keys,
                                 [scope_label], {scope_key_field: scope_key_value},
                                 snapshot_date),
    ]


def map_cfo(payload, scope_key_value, snapshot_date, time_window):
    """CFOExecutiveSummaryResponseSchema → :CFOSnapshot.
    CFO data is store scope only by definition.
    """
    sk = _snapshot_key("cfo", scope_key_value, snapshot_date, time_window)
    snap_labels = ["MetricSnapshot", "CFOSnapshot"]
    snap_keys = {"snapshot_key": sk}
    fields = [
        "available_capital", "frozen_capital", "borrowed_capital",
        "gross_profit", "gross_margin", "contribution_profit", "contribution_margin",
        "net_profit", "net_margin", "opex", "roi",
        "cost_of_goods_sold", "amazon_fees", "lost_sales",
    ]
    snap_props = {f: payload.get(f) for f in fields}
    snap_props.update({
        "date": snapshot_date, "time_window": time_window,
        "fetched_at": datetime.utcnow(),
        "source_endpoint": "cfo_executive_summary",
    })
    return [
        _ensure_daily_anchor(snapshot_date, time_window),
        NodeUpsert(snap_labels, snap_keys, snap_props),
        *_link_to_scope_and_date(snap_labels, snap_keys,
                                 ["Store"], {"store_id": scope_key_value},
                                 snapshot_date),
    ]


def map_inventory(payload, scope_label, scope_key_field, scope_key_value, snapshot_date, time_window):
    """InventoryExecutiveSummaryResponseSchema → :InventorySnapshot + :PurchaseOrder + :ShipmentOrder.

    Note: purchase_orders[] and shipment_orders[] are extracted into their own
    nodes per schema.md §3.5 (they have lifecycle independent of the snapshot).
    """
    sk = _snapshot_key("inv", scope_key_value, snapshot_date, time_window)
    snap_labels = ["MetricSnapshot", "InventorySnapshot"]
    snap_keys = {"snapshot_key": sk}
    flat_fields = [
        "fba_in_stock_rate", "fbt_in_stock_rate", "three_pl_in_stock_rate",
        "storage_costs", "shipping_costs", "forecasting_accuracy", "inventory_turnover",
        "safety_stock", "doi_available", "total_doi", "estimated_stock_out_date",
        "available_stock", "in_transit", "receiving", "total_available",
        "units_to_order", "recommended_order_date", "lost_sales",
    ]
    snap_props = {f: payload.get(f) for f in flat_fields}
    snap_props.update({
        "date": snapshot_date, "time_window": time_window,
        "fetched_at": datetime.utcnow(),
        "source_endpoint": "inventory_executive_summary",
    })

    ops: list[UpsertOp] = [
        _ensure_daily_anchor(snapshot_date, time_window),
        NodeUpsert(snap_labels, snap_keys, snap_props),
        *_link_to_scope_and_date(snap_labels, snap_keys,
                                 [scope_label], {scope_key_field: scope_key_value},
                                 snapshot_date),
    ]

    # purchase_orders[]: each becomes a :PurchaseOrder node, linked back to the asin product
    for i, po in enumerate(payload.get("purchase_orders", []) or []):
        po_id = po.get("po_id") or f"po_{scope_key_value}_{snapshot_date.isoformat()}_{i}"
        ops.append(NodeUpsert(
            labels=["PurchaseOrder"],
            merge_keys={"po_id": po_id},
            set_props={
                "asin": po.get("asin"),
                "quantity": po.get("quantity"),
                "order_date": po.get("order_date"),
                "production_end_date": po.get("production_end_date"),
            },
        ))
        if po.get("asin"):
            ops.append(EdgeUpsert(
                from_labels=["PurchaseOrder"], from_keys={"po_id": po_id},
                rel_type="REPLENISHES",
                to_labels=["Product"], to_keys={"asin": po["asin"]},
                set_props={"quantity": po.get("quantity")},
            ))

    # shipment_orders[]: each becomes a :ShipmentOrder node with one CONTAINS edge per asin
    for i, so in enumerate(payload.get("shipment_orders", []) or []):
        sid = so.get("shipment_id") or f"sh_{scope_key_value}_{snapshot_date.isoformat()}_{i}"
        ops.append(NodeUpsert(
            labels=["ShipmentOrder"],
            merge_keys={"shipment_id": sid},
            set_props={
                "ship_date": so.get("ship_date"),
                "arrival_date": so.get("arrival_date"),
            },
        ))
        for asin, qty in (so.get("quantities") or {}).items():
            ops.append(EdgeUpsert(
                from_labels=["ShipmentOrder"], from_keys={"shipment_id": sid},
                rel_type="CONTAINS",
                to_labels=["Product"], to_keys={"asin": asin},
                set_props={"quantity": qty},
            ))
    return ops


def map_total(payload, scope_key_value, snapshot_date, time_window):
    """TotalExecutiveSummaryResponseSchema → :TotalSnapshot. Always store scope."""
    sk = _snapshot_key("total", scope_key_value, snapshot_date, time_window)
    snap_labels = ["MetricSnapshot", "TotalSnapshot"]
    snap_keys = {"snapshot_key": sk}
    fields = [
        "total_sales", "total_spend", "total_impressions", "ctr",
        "total_clicks", "cvr", "total_orders", "total_units_sold",
        "total_ntb_orders", "tacos", "mer", "lost_sales",
    ]
    snap_props = {f: payload.get(f) for f in fields}
    snap_props.update({
        "date": snapshot_date, "time_window": time_window,
        "fetched_at": datetime.utcnow(),
        "source_endpoint": "total_executive_summary",
    })
    return [
        _ensure_daily_anchor(snapshot_date, time_window),
        NodeUpsert(snap_labels, snap_keys, snap_props),
        *_link_to_scope_and_date(snap_labels, snap_keys,
                                 ["Store"], {"store_id": scope_key_value},
                                 snapshot_date),
    ]


def map_what_if(payload, scope_key_value, simulation_date, scenario_id):
    """POST total what_if → multiple :WhatIfSnapshot nodes (one per tier).

    Each scenario_tier (base, no_sales, poor, mid, good) becomes its own
    snapshot node so they're queryable independently.
    """
    tiers = {"base": payload}  # top level fields = base tier
    for tier in ("no_sales", "poor", "mid", "good"):
        if tier in payload and isinstance(payload[tier], dict):
            tiers[tier] = payload[tier]

    ops: list[UpsertOp] = []
    for tier_name, tier_payload in tiers.items():
        sk = f"whatif|{scope_key_value}|{simulation_date.isoformat()}|{scenario_id}|{tier_name}"
        snap_labels = ["MetricSnapshot", "WhatIfSnapshot"]
        snap_keys = {"snapshot_key": sk}
        fields = [
            "ad_spend_what_if", "ad_sales_what_if", "ad_impressions_what_if",
            "ad_clicks_what_if", "ad_orders_what_if", "ad_units_sold_what_if",
            "organic_sales_what_if", "organic_impressions_what_if",
            "organic_clicks_what_if", "organic_orders_what_if", "organic_units_sold_what_if",
            "attribution_sales_what_if", "attribution_clicks_what_if",
            "attribution_orders_what_if", "attribution_units_sold_what_if",
            "target_doi", "lead_time_days", "safety_stock_days", "production_lead_time",
        ]
        snap_props = {f: tier_payload.get(f) for f in fields}
        snap_props.update({
            "scenario_tier": tier_name,
            "scenario_id": scenario_id,
            "simulation_date": simulation_date,
            "fetched_at": datetime.utcnow(),
            "source_endpoint": "total_what_if",
        })
        ops.append(NodeUpsert(snap_labels, snap_keys, snap_props))
        ops.append(EdgeUpsert(
            from_labels=snap_labels, from_keys=snap_keys,
            rel_type="OF_SCOPE",
            to_labels=["Store"], to_keys={"store_id": scope_key_value},
        ))
    return ops


# ---------------------------------------------------------------------------
# Derived (structural) edges, recomputed each batch
# ---------------------------------------------------------------------------

def derive_revenue_contribution(
    store_id: str,
    products: list[dict[str, Any]],
    snapshot_date: date,
) -> list[UpsertOp]:
    """Recompute (:Product)-[:CONTRIBUTES_REVENUE_TO {share, revenue_30d}]->(:Store).

    Formula (schema.md §2.1 S5):
        share = product.revenue / sum(all products' revenue)
    """
    total_rev = sum((p.get("revenue") or 0) for p in products)
    ops: list[UpsertOp] = []
    for p in products:
        rev = p.get("revenue") or 0
        share = (rev / total_rev) if total_rev else 0
        ops.append(EdgeUpsert(
            from_labels=["Product"], from_keys={"asin": p["asin"]},
            rel_type="CONTRIBUTES_REVENUE_TO",
            to_labels=["Store"], to_keys={"store_id": store_id},
            set_props={
                "share": share,
                "revenue_30d": rev,
                "last_recomputed": snapshot_date,
            },
        ))
    return ops


def derive_margin_contribution(
    store_id: str,
    products: list[dict[str, Any]],
    snapshot_date: date,
) -> list[UpsertOp]:
    """Recompute (:Product)-[:CONTRIBUTES_MARGIN_TO {margin_share, sensitivity}]->(:Store).

    margin_share formula (schema.md §2.1 S6):
        product_net_profit = product.revenue * product.net_margin_after_ads
        margin_share = product_net_profit / sum(all product_net_profits)

    `sensitivity` is left to the forecasting model; this function only sets
    the structural margin_share. The model layer enriches sensitivity later.
    """
    contributions = [
        (p["asin"], (p.get("revenue") or 0) * (p.get("net_margin_after_ads") or 0))
        for p in products
    ]
    total_net = sum(c for _, c in contributions) or 1.0
    ops: list[UpsertOp] = []
    for asin, contrib in contributions:
        ops.append(EdgeUpsert(
            from_labels=["Product"], from_keys={"asin": asin},
            rel_type="CONTRIBUTES_MARGIN_TO",
            to_labels=["Store"], to_keys={"store_id": store_id},
            set_props={
                "margin_share": contrib / total_net,
                "last_recomputed": snapshot_date,
            },
        ))
    return ops


# ---------------------------------------------------------------------------
# Constraint write helpers (Goal / Guardrail / InventoryPolicy)
# Versioned supersede pattern, see schema.md §4.5
# ---------------------------------------------------------------------------

def upsert_goal(goal: dict[str, Any], target_label: str, target_key_field: str, target_key_value: str) -> list[UpsertOp]:
    """Create a new Goal version. Caller is responsible for deactivating prior version."""
    valid_from = datetime.utcnow()
    ops: list[UpsertOp] = [
        NodeUpsert(
            labels=["Goal"],
            merge_keys={"goal_id": goal["goal_id"], "valid_from": valid_from},
            set_props={
                "metric": goal["metric"],
                "operator": goal.get("operator", ">="),
                "target": goal["target"],
                "horizon": goal.get("horizon"),
                "priority": goal.get("priority", "medium"),
                "source": goal.get("source", "user"),
                "active": True,
                "created_at": valid_from,
            },
        ),
        EdgeUpsert(
            from_labels=["Goal"], from_keys={"goal_id": goal["goal_id"], "valid_from": valid_from},
            rel_type="TARGETS",
            to_labels=[target_label], to_keys={target_key_field: target_key_value},
            set_props={"priority": goal.get("priority", "medium")},
        ),
    ]
    return ops


def upsert_guardrail(gr: dict[str, Any], target_label: str, target_key_field: str, target_key_value: str) -> list[UpsertOp]:
    """Create a new Guardrail version."""
    valid_from = datetime.utcnow()
    return [
        NodeUpsert(
            labels=["Guardrail"],
            merge_keys={"guardrail_id": gr["guardrail_id"], "valid_from": valid_from},
            set_props={
                "rule_text": gr.get("rule_text") or gr.get("rule"),
                "scope_metric": gr.get("scope_metric"),
                "threshold_op": gr.get("threshold_op"),
                "threshold_value": gr.get("threshold_value"),
                "period": gr.get("period"),
                "kind": gr.get("kind", "must_respect"),
                "active": True,
                "created_at": valid_from,
            },
        ),
        EdgeUpsert(
            from_labels=["Guardrail"], from_keys={"guardrail_id": gr["guardrail_id"], "valid_from": valid_from},
            rel_type="CONSTRAINS",
            to_labels=[target_label], to_keys={target_key_field: target_key_value},
        ),
    ]


# ---------------------------------------------------------------------------
# (Future) Cypher renderer
# ---------------------------------------------------------------------------
# loader.py will translate these UpsertOp objects into Cypher MERGE statements
# and execute them against Neo4j over Bolt. Keeping the renderer separate so
# we can unit test the mapping logic with no DB.
