"""
mappers.py — one function per input source. Pure: takes a fixture dict,
returns a list of (kind, payload) tuples describing what to write.

Read this file top to bottom to understand the loader workflow. It does
nothing clever. No DSL, no abstractions, just dict in, list out.

Each edge op carries `from_label` so run.py can build a Cypher MATCH
without guessing.

── Data shape convention ──────────────────────────────────────────────────────
Fixtures now use granularity: "daily". Each numeric metric is a 30-element
array. _aggregate_data() flattens this into three forms before writing to Neo4j:

  CUMULATIVE metrics  →  metric_daily: [...], metric_total: sum
  RATIO metrics       →  metric_daily: [...], metric_avg:   mean
  STATE metrics       →  stored as-is (single scalar, no aggregation)

Neo4j supports arrays of primitives, so metric_daily arrays are stored directly.
"""

from __future__ import annotations
from typing import Any


# ── Metric classification ──────────────────────────────────────────────────────

# Metrics that accumulate over time: store array + total (sum)
CUMULATIVE_METRICS = {
    "ad_sales", "ad_spend", "ad_impressions", "ad_clicks", "ad_orders",
    "ad_units_sold", "ads_non_optimal_spend",
    "attribution_sales", "attribution_spend", "attribution_impressions",
    "attribution_clicks", "attribution_orders", "attribution_units_sold",
    "organic_sales", "organic_impressions", "organic_clicks",
    "organic_orders", "organic_units_sold",
    "total_sales", "total_spend", "total_impressions", "total_clicks",
    "total_orders", "total_units_sold", "total_ntb_orders",
    "gross_profit", "net_profit", "contribution_profit",
    "cost_of_goods_sold", "amazon_fees", "opex", "lost_sales",
    "storage_costs", "shipping_costs",
}

# Efficiency/ratio metrics: store array + avg (mean) — summing ratios is meaningless
RATIO_METRICS = {
    "acos", "roas", "cpc", "cpm", "ad_ctr", "ad_cvr", "time_in_budget", "ad_tos_is",
    "attribution_acos", "attribution_roas", "attribution_cpc", "attribution_cpm",
    "attribution_ctr", "attribution_cvr",
    "organic_ctr", "organic_cvr",
    "tacos", "mer", "ctr", "cvr",
    "gross_margin", "contribution_margin", "net_margin", "roi",
    "fba_in_stock_rate", "fbt_in_stock_rate", "three_pl_in_stock_rate",
    "inventory_turnover", "forecasting_accuracy",
}

# State metrics: single scalar — latest snapshot value, no aggregation
# (available_capital, doi_available, available_stock, etc.)
# anything not in CUMULATIVE or RATIO is treated as state and stored as-is.


def _aggregate_data(data: dict) -> dict:
    """
    Transform daily-array fixture data into Neo4j-ready props.

    For each metric:
      - list of numbers + in CUMULATIVE → keep as metric_daily + add metric_total
      - list of numbers + in RATIO      → keep as metric_daily + add metric_avg
      - list of numbers + unknown       → keep as metric_daily only (safe fallback)
      - scalar                          → store as-is
      - string / other                  → store as-is
    """
    out = {}
    for k, v in data.items():
        if k == "_tag":
            continue
        if isinstance(v, list) and v and isinstance(v[0], (int, float)):
            # It's a daily array
            out[f"{k}_daily"] = v
            if k in CUMULATIVE_METRICS:
                out[f"{k}_total"] = round(sum(v), 2)
            elif k in RATIO_METRICS:
                out[f"{k}_avg"] = round(sum(v) / len(v), 4)
            # else: just the _daily array, no aggregation
        elif isinstance(v, list) and v and isinstance(v[0], str):
            # dates array — store as-is
            out[k] = v
        elif isinstance(v, dict):
            pass  # drop nested dicts; relationships go in edges
        else:
            out[k] = v  # scalar: int, float, str, bool, None
    return out


def _sanitize_props(d: dict) -> dict:
    """Neo4j only accepts primitives or arrays of primitives as property values.
    Strip nested dicts. Lists of dicts are also dropped (use edges instead)."""
    out = {}
    for k, v in d.items():
        if isinstance(v, dict):
            continue
        if isinstance(v, list) and v and isinstance(v[0], dict):
            continue
        out[k] = v
    return out


def _emit_snapshot(ops, labels, snap_kind, scope, date, window, data):
    """Helper: aggregate data then emit one snapshot node + OF_SCOPE + ON_DATE edges."""
    sid = scope["id"]
    stype = scope["type"]  # "store" | "product" | "campaign"
    key = f"{snap_kind}|{sid}|{date}|{window}"
    main_label = labels[-1]  # e.g. "AdsSnapshot"

    props = _aggregate_data(data)
    props["date"] = date
    props["time_window"] = window
    props["scope_type"] = stype
    props["scope_id"] = sid

    ops.append(("node", {
        "labels": labels,
        "key": key,
        "props": props,
    }))
    ops.append(("edge", {
        "type": "OF_SCOPE",
        "from_label": main_label, "from_key": key,
        "to_label": stype.capitalize(), "to_id": sid,
    }))
    ops.append(("edge", {
        "type": "ON_DATE",
        "from_label": main_label, "from_key": key,
        "to_label": "DailySnapshot", "to_id": date,
    }))


# ── Mapper functions ───────────────────────────────────────────────────────────

def map_ads(fixture: dict[str, Any]) -> list[tuple[str, dict]]:
    ops: list[tuple[str, dict]] = []
    date, window = fixture["fetched_at"][:10], fixture["time_window"]
    for r in fixture["responses"]:
        scope = r["scope"]
        # Campaign-scoped: emit Campaign node + PROMOTES edges
        if scope["type"] == "campaign":
            ops.append(("node", {
                "labels": ["Campaign"],
                "key": scope["id"],
                "props": {"campaign_id": scope["id"], "name": scope.get("name", scope["id"])},
            }))
            for asin in scope.get("promotes", []):
                ops.append(("edge", {
                    "type": "PROMOTES",
                    "from_label": "Campaign", "from_key": scope["id"],
                    "to_label": "Product", "to_id": asin,
                }))
        _emit_snapshot(ops, ["MetricSnapshot", "AdsSnapshot"],
                       "ads", scope, date, window, r["data"])
    return ops


def map_attribution(fixture):
    ops = []
    date, window = fixture["fetched_at"][:10], fixture["time_window"]
    for r in fixture["responses"]:
        _emit_snapshot(ops, ["MetricSnapshot", "AttributionSnapshot"],
                       "attr", r["scope"], date, window, r["data"])
    return ops


def map_organic(fixture):
    ops = []
    date, window = fixture["fetched_at"][:10], fixture["time_window"]
    for r in fixture["responses"]:
        _emit_snapshot(ops, ["MetricSnapshot", "OrganicSnapshot"],
                       "org", r["scope"], date, window, r["data"])
    return ops


def map_cfo(fixture):
    ops = []
    date, window = fixture["fetched_at"][:10], fixture["time_window"]
    for r in fixture["responses"]:
        _emit_snapshot(ops, ["MetricSnapshot", "CFOSnapshot"],
                       "cfo", r["scope"], date, window, r["data"])
    return ops


def map_total(fixture):
    ops = []
    date, window = fixture["fetched_at"][:10], fixture["time_window"]
    for r in fixture["responses"]:
        _emit_snapshot(ops, ["MetricSnapshot", "TotalSnapshot"],
                       "total", r["scope"], date, window, r["data"])
    return ops


def map_inventory(fixture):
    """Inventory is per product. purchase_orders[] and shipment_orders[]
    are lifted into their own nodes.
    Also emits full Product nodes (with metadata from scope) and SOLD_BY edges to Store."""
    ops = []
    date, window = fixture["fetched_at"][:10], fixture["time_window"]
    store_id = fixture.get("store_id")
    for r in fixture["responses"]:
        scope = r["scope"]
        sid = scope["id"]
        # Full Product node with metadata from scope
        product_props = {
            "asin": sid,
            "name": scope.get("name", sid),
            "role": scope.get("role", "unknown"),
            "gross_margin": scope.get("gross_margin"),
            "conversion_rate": scope.get("conversion_rate"),
        }
        ops.append(("node", {
            "labels": ["Product"],
            "key": sid,
            "props": {k: v for k, v in product_props.items() if v is not None},
        }))
        # SOLD_BY: Product → Store
        if store_id:
            ops.append(("node", {
                "labels": ["Store"],
                "key": store_id,
                "props": {"store_id": store_id},
            }))
            ops.append(("edge", {
                "type": "SOLD_BY",
                "from_label": "Product", "from_key": sid,
                "to_label": "Store", "to_id": store_id,
            }))
        d = dict(r["data"])
        pos = d.pop("purchase_orders", []) or []
        sos = d.pop("shipment_orders", []) or []
        _emit_snapshot(ops, ["MetricSnapshot", "InventorySnapshot"],
                       "inv", scope, date, window, d)
        for po in pos:
            po_props = _sanitize_props({k: v for k, v in po.items() if k != "asin"})
            ops.append(("node", {"labels": ["PurchaseOrder"], "key": po["po_id"], "props": po_props}))
            ops.append(("edge", {
                "type": "REPLENISHES",
                "from_label": "PurchaseOrder", "from_key": po["po_id"],
                "to_label": "Product", "to_id": po["asin"],
                "props": {"quantity": po.get("quantity")},
            }))
        for so in sos:
            so_props = _sanitize_props({k: v for k, v in so.items()
                                        if k not in ("quantities", "asins")})
            ops.append(("node", {"labels": ["ShipmentOrder"], "key": so["shipment_id"], "props": so_props}))
            for asin, qty in (so.get("quantities") or {}).items():
                ops.append(("edge", {
                    "type": "CONTAINS",
                    "from_label": "ShipmentOrder", "from_key": so["shipment_id"],
                    "to_label": "Product", "to_id": asin,
                    "props": {"quantity": qty},
                }))
    return ops


def map_what_if(fixture):
    """4 tiers (no_sales/poor/mid/good) plus 1 base = 5 WhatIfSnapshot nodes per simulation."""
    ops = []
    sim_id = fixture["simulation_id"]
    sid = fixture["scope"]["id"]
    base = {k: v for k, v in fixture["data"].items() if not isinstance(v, dict)}
    tiers = {"base": base}
    for tier in ("no_sales", "poor", "mid", "good"):
        if tier in fixture["data"]:
            tiers[tier] = fixture["data"][tier]
    for tier_name, tier_data in tiers.items():
        key = f"whatif|{sid}|{sim_id}|{tier_name}"
        ops.append(("node", {
            "labels": ["MetricSnapshot", "WhatIfSnapshot"],
            "key": key,
            "props": _sanitize_props({**tier_data, "scenario_tier": tier_name,
                                      "simulation_id": sim_id,
                                      "hypothesis": fixture.get("hypothesis", "")}),
        }))
        ops.append(("edge", {
            "type": "OF_SCOPE",
            "from_label": "WhatIfSnapshot", "from_key": key,
            "to_label": "Store", "to_id": sid,
        }))
    return ops


def map_user_inputs(fixture):
    """Goals, Guardrails, InventoryPolicies — rebuilt every run from this file."""
    ops = []
    for g in fixture.get("goals", []):
        ops.append(("node", {"labels": ["Goal"], "key": g["goal_id"], "props": _sanitize_props(g)}))
        ops.append(("edge", {
            "type": "TARGETS",
            "from_label": "Goal", "from_key": g["goal_id"],
            "to_label": g["scope"]["type"].capitalize(), "to_id": g["scope"]["id"],
        }))
    for gr in fixture.get("guardrails", []):
        ops.append(("node", {"labels": ["Guardrail"], "key": gr["guardrail_id"], "props": _sanitize_props(gr)}))
        ops.append(("edge", {
            "type": "CONSTRAINS",
            "from_label": "Guardrail", "from_key": gr["guardrail_id"],
            "to_label": gr["scope"]["type"].capitalize(), "to_id": gr["scope"]["id"],
        }))
    for ip in fixture.get("inventory_policies", []):
        ops.append(("node", {"labels": ["InventoryPolicy"], "key": ip["policy_id"], "props": _sanitize_props(ip)}))
        ops.append(("edge", {
            "type": "GOVERNS",
            "from_label": "InventoryPolicy", "from_key": ip["policy_id"],
            "to_label": ip["scope"]["type"].capitalize(), "to_id": ip["scope"]["id"],
        }))
    return ops


# Registry. Add to this when a new endpoint is added.
MAPPERS = {
    "ads.json":         map_ads,
    "attribution.json": map_attribution,
    "organic.json":     map_organic,
    "cfo.json":         map_cfo,
    "inventory.json":   map_inventory,
    "total.json":       map_total,
    "what_if.json":     map_what_if,
    "user_inputs.json": map_user_inputs,
}
