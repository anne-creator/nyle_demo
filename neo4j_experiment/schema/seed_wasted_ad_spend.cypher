// ============================================================================
// Seed Cypher: wasted_ad_spend_001 case (v0.1)
// ----------------------------------------------------------------------------
// Loads the ground_truth_sandbox `wasted_ad_spend_001` case into Neo4j using
// the schema documented in schema.md. This file is NOT the production loader;
// it exists so a human reviewer can `cypher-shell < seed_wasted_ad_spend.cypher`
// and inspect the resulting graph in the Neo4j Browser.
//
// Run AFTER constraints.cypher.
//
// Apply via cypher-shell:
//   cat schema/seed_wasted_ad_spend.cypher \
//     | docker exec -i nyle_neo4j_local cypher-shell -u neo4j -p nyle_local_dev
//
// To wipe and reseed:
//   MATCH (n) DETACH DELETE n;   // run first
//   then run this file.
// ============================================================================

// ---------- 1. Time anchor ----------
MERGE (d:DailySnapshot {date: date('2026-05-03')})
SET d.time_window = 'last_30_days';

// ---------- 2. Store / Product / Campaign entities ----------
MERGE (s:Store {store_id: 'store_demo_001'})
SET s.name = 'Demo Store',
    s.tenant_id = 'tenant_demo';

MERGE (pA:Product {asin: 'ASIN_A'})
SET pA.role = 'hero', pA.gross_margin = 0.34, pA.conversion_rate = 0.092;

MERGE (pB:Product {asin: 'ASIN_B'})
SET pB.role = 'ad_dependent_underperformer', pB.gross_margin = 0.26, pB.conversion_rate = 0.034;

MERGE (pC:Product {asin: 'ASIN_C'})
SET pC.role = 'stable_supporter', pC.gross_margin = 0.31, pC.conversion_rate = 0.078;

MERGE (cA:Campaign {campaign_id: 'camp_A_001'})
SET cA.status = 'active', cA.budget_utilization = 0.82;

MERGE (cB:Campaign {campaign_id: 'camp_B_001'})
SET cB.status = 'active', cB.budget_utilization = 0.98;

MERGE (cC:Campaign {campaign_id: 'camp_C_001'})
SET cC.status = 'active', cC.budget_utilization = 0.66;

// ---------- 3. Structural edges (S1, S2) ----------
MERGE (pA)-[:SOLD_BY]->(s);
MERGE (pB)-[:SOLD_BY]->(s);
MERGE (pC)-[:SOLD_BY]->(s);

MERGE (cA)-[:PROMOTES]->(pA);
MERGE (cB)-[:PROMOTES]->(pB);
MERGE (cC)-[:PROMOTES]->(pC);

// ---------- 4. TotalSnapshot (store level) ----------
MERGE (ts:MetricSnapshot:TotalSnapshot {snapshot_key: 'total|store_demo_001|2026-05-03|last_30d'})
SET ts.date = date('2026-05-03'),
    ts.time_window = 'last_30d',
    ts.granularity = 'total',
    ts.total_sales = 123000,
    ts.total_spend = 18000,
    ts.total_orders = 0,
    ts.total_units_sold = 0,
    ts.tacos = 0.146,
    ts.mer = 6.83,
    ts.lost_sales = 0,
    ts.fetched_at = datetime(),
    ts.source_endpoint = 'total_executive_summary';

MERGE (ts)-[:OF_SCOPE]->(s);
MERGE (ts)-[:ON_DATE]->(d);

// ---------- 5. CFOSnapshot (store level) ----------
MERGE (cfo:MetricSnapshot:CFOSnapshot {snapshot_key: 'cfo|store_demo_001|2026-05-03|last_30d'})
SET cfo.date = date('2026-05-03'),
    cfo.time_window = 'last_30d',
    cfo.gross_profit = 38400,
    cfo.gross_margin = 0.312,
    cfo.net_profit = 12915,
    cfo.net_margin = 0.105,
    cfo.fetched_at = datetime(),
    cfo.source_endpoint = 'cfo_executive_summary';

MERGE (cfo)-[:OF_SCOPE]->(s);
MERGE (cfo)-[:ON_DATE]->(d);

// ---------- 6. AdsSnapshot per campaign ----------
MERGE (adsA:MetricSnapshot:AdsSnapshot {snapshot_key: 'ads|camp_A_001|2026-05-03|last_30d'})
SET adsA.date = date('2026-05-03'),
    adsA.time_window = 'last_30d',
    adsA.ad_spend = 4500,
    adsA.ad_sales = 32000,
    adsA.acos = 0.141,
    adsA.roas = 7.11,
    adsA.ad_cvr = 0.094,
    adsA.fetched_at = datetime(),
    adsA.source_endpoint = 'ads_executive_summary';
MERGE (adsA)-[:OF_SCOPE]->(cA);
MERGE (adsA)-[:ON_DATE]->(d);

MERGE (adsB:MetricSnapshot:AdsSnapshot {snapshot_key: 'ads|camp_B_001|2026-05-03|last_30d'})
SET adsB.date = date('2026-05-03'),
    adsB.time_window = 'last_30d',
    adsB.ad_spend = 11500,
    adsB.ad_sales = 18000,
    adsB.acos = 0.639,
    adsB.roas = 1.57,
    adsB.ad_cvr = 0.029,
    adsB.fetched_at = datetime(),
    adsB.source_endpoint = 'ads_executive_summary';
MERGE (adsB)-[:OF_SCOPE]->(cB);
MERGE (adsB)-[:ON_DATE]->(d);

MERGE (adsC:MetricSnapshot:AdsSnapshot {snapshot_key: 'ads|camp_C_001|2026-05-03|last_30d'})
SET adsC.date = date('2026-05-03'),
    adsC.time_window = 'last_30d',
    adsC.ad_spend = 2000,
    adsC.ad_sales = 9000,
    adsC.acos = 0.222,
    adsC.roas = 4.50,
    adsC.ad_cvr = 0.071,
    adsC.fetched_at = datetime(),
    adsC.source_endpoint = 'ads_executive_summary';
MERGE (adsC)-[:OF_SCOPE]->(cC);
MERGE (adsC)-[:ON_DATE]->(d);

// ---------- 7. InventorySnapshot per product ----------
MERGE (invA:MetricSnapshot:InventorySnapshot {snapshot_key: 'inv|ASIN_A|2026-05-03|asof'})
SET invA.date = date('2026-05-03'),
    invA.available_stock = 4200,
    invA.daily_velocity = 65,
    invA.doi_available = 64.6,
    invA.replenishment_eta_days = 21,
    invA.stockout_risk = 'low',
    invA.fetched_at = datetime(),
    invA.source_endpoint = 'inventory_executive_summary';
MERGE (invA)-[:OF_SCOPE]->(pA);
MERGE (invA)-[:ON_DATE]->(d);

MERGE (invB:MetricSnapshot:InventorySnapshot {snapshot_key: 'inv|ASIN_B|2026-05-03|asof'})
SET invB.date = date('2026-05-03'),
    invB.available_stock = 3100,
    invB.daily_velocity = 18,
    invB.doi_available = 172.2,
    invB.replenishment_eta_days = 28,
    invB.stockout_risk = 'low',
    invB.fetched_at = datetime(),
    invB.source_endpoint = 'inventory_executive_summary';
MERGE (invB)-[:OF_SCOPE]->(pB);
MERGE (invB)-[:ON_DATE]->(d);

MERGE (invC:MetricSnapshot:InventorySnapshot {snapshot_key: 'inv|ASIN_C|2026-05-03|asof'})
SET invC.date = date('2026-05-03'),
    invC.available_stock = 1500,
    invC.daily_velocity = 22,
    invC.doi_available = 68.2,
    invC.replenishment_eta_days = 21,
    invC.stockout_risk = 'low',
    invC.fetched_at = datetime(),
    invC.source_endpoint = 'inventory_executive_summary';
MERGE (invC)-[:OF_SCOPE]->(pC);
MERGE (invC)-[:ON_DATE]->(d);

// ---------- 8. Structural causal edges (S5, S6) ----------
// Revenue contribution share (= product_revenue / store_total_revenue).
MERGE (pA)-[ra:CONTRIBUTES_REVENUE_TO]->(s)
SET ra.share = 0.488, ra.revenue_30d = 60000, ra.last_recomputed = date('2026-05-03');

MERGE (pB)-[rb:CONTRIBUTES_REVENUE_TO]->(s)
SET rb.share = 0.341, rb.revenue_30d = 42000, rb.last_recomputed = date('2026-05-03');

MERGE (pC)-[rc:CONTRIBUTES_REVENUE_TO]->(s)
SET rc.share = 0.171, rc.revenue_30d = 21000, rc.last_recomputed = date('2026-05-03');

// Margin contribution. sensitivity = how much store net margin moves per 1pt change in this product (estimated, see schema.md §2.1)
MERGE (pA)-[ma:CONTRIBUTES_MARGIN_TO]->(s)
SET ma.margin_share = 0.10, ma.sensitivity = 0.6, ma.last_recomputed = date('2026-05-03');

MERGE (pB)-[mb:CONTRIBUTES_MARGIN_TO]->(s)
SET mb.margin_share = 0.04, mb.sensitivity = 0.85, mb.last_recomputed = date('2026-05-03');

MERGE (pC)-[mc:CONTRIBUTES_MARGIN_TO]->(s)
SET mc.margin_share = 0.05, mc.sensitivity = 0.4, mc.last_recomputed = date('2026-05-03');

// ---------- 9. Causal edges (C1) — placeholder values, real ones come from forecasting model ----------
MERGE (mdl:CausalModel {name: 'ad_to_revenue_ridge', version: 'v0.1_seed'})
SET mdl.trained_at = datetime(),
    mdl.lookback_days = 90,
    mdl.notes = 'placeholder for seed file; real model not yet trained';

MERGE (cA)-[ceA:CAUSES_REVENUE]->(pA)
SET ceA.elasticity = 1.20, ceA.r2 = 0.71, ceA.sample_size = 90, ceA.model_version = 'v0.1_seed', ceA.last_trained_at = datetime();

MERGE (cB)-[ceB:CAUSES_REVENUE]->(pB)
SET ceB.elasticity = 0.40, ceB.r2 = 0.55, ceB.sample_size = 90, ceB.model_version = 'v0.1_seed', ceB.last_trained_at = datetime();

MERGE (cC)-[ceC:CAUSES_REVENUE]->(pC)
SET ceC.elasticity = 0.95, ceC.r2 = 0.66, ceC.sample_size = 90, ceC.model_version = 'v0.1_seed', ceC.last_trained_at = datetime();

// ---------- 10. Goals (from goals.json) ----------
MERGE (gRev:Goal {goal_id: 'goal_revenue_q', valid_from: datetime('2026-01-01T00:00:00Z')})
SET gRev.metric = 'revenue',
    gRev.operator = '>=',
    gRev.target = 132000,
    gRev.horizon = 'quarter',
    gRev.priority = 'high',
    gRev.source = 'user',
    gRev.active = true,
    gRev.created_at = datetime();
MERGE (gRev)-[:TARGETS {priority: 'high'}]->(s);

MERGE (gMargin:Goal {goal_id: 'goal_margin_floor', valid_from: datetime('2026-01-01T00:00:00Z')})
SET gMargin.metric = 'net_margin_after_ads',
    gMargin.operator = '>=',
    gMargin.target = 0.12,
    gMargin.horizon = 'rolling_30d',
    gMargin.priority = 'must_respect',
    gMargin.source = 'user',
    gMargin.active = true,
    gMargin.created_at = datetime();
MERGE (gMargin)-[:TARGETS {priority: 'must_respect'}]->(s);

MERGE (gPdtA:Goal {goal_id: 'goal_asin_a_share', valid_from: datetime('2026-01-01T00:00:00Z')})
SET gPdtA.metric = 'revenue_share',
    gPdtA.operator = '>=',
    gPdtA.target = 0.50,
    gPdtA.horizon = 'rolling_30d',
    gPdtA.priority = 'medium',
    gPdtA.source = 'user',
    gPdtA.active = true,
    gPdtA.created_at = datetime();
MERGE (gPdtA)-[:TARGETS {priority: 'medium'}]->(pA);

// ---------- 11. Guardrails (from goals.json) ----------
MERGE (grMargin:Guardrail {guardrail_id: 'gr_margin_floor', valid_from: datetime('2026-01-01T00:00:00Z')})
SET grMargin.rule_text = 'store_net_margin_after_ads_must_not_fall_below_0.12',
    grMargin.scope_metric = 'net_margin_after_ads',
    grMargin.threshold_op = '>=',
    grMargin.threshold_value = 0.12,
    grMargin.period = 'rolling_30d',
    grMargin.kind = 'must_respect',
    grMargin.active = true,
    grMargin.created_at = datetime();
MERGE (grMargin)-[:CONSTRAINS]->(s);

MERGE (grPause:Guardrail {guardrail_id: 'gr_no_full_pause', valid_from: datetime('2026-01-01T00:00:00Z')})
SET grPause.rule_text = 'do_not_pause_all_advertising',
    grPause.scope_metric = 'campaign_active_count',
    grPause.threshold_op = '>',
    grPause.threshold_value = 0,
    grPause.period = 'instant',
    grPause.kind = 'must_respect',
    grPause.active = true,
    grPause.created_at = datetime();
MERGE (grPause)-[:CONSTRAINS]->(s);

// Example monthly ad spend cap (illustrative for the user's $15k example)
MERGE (grSpendCap:Guardrail {guardrail_id: 'gr_ad_spend_cap_monthly', valid_from: datetime('2026-05-01T00:00:00Z')})
SET grSpendCap.rule_text = 'monthly_ad_spend_must_not_exceed_15000',
    grSpendCap.scope_metric = 'ad_spend',
    grSpendCap.threshold_op = '<=',
    grSpendCap.threshold_value = 15000,
    grSpendCap.period = 'month',
    grSpendCap.kind = 'must_respect',
    grSpendCap.active = true,
    grSpendCap.created_at = datetime();
MERGE (grSpendCap)-[:CONSTRAINS]->(s);

// ---------- 12. InventoryPolicy per product (multi variable) ----------
MERGE (ipA:InventoryPolicy {policy_id: 'policy_ASIN_A', valid_from: datetime('2026-01-01T00:00:00Z')})
SET ipA.on_hand_units = 4200, ipA.in_transit_units = 0, ipA.in_transit_eta_days = null,
    ipA.lead_time_min_days = 6, ipA.lead_time_max_days = 17,
    ipA.safety_stock_days = 7, ipA.target_doi_days = 60,
    ipA.reorder_point_units = 7 * 65, ipA.max_single_order_units = 5000,
    ipA.active = true, ipA.created_at = datetime();
MERGE (ipA)-[:GOVERNS]->(pA);

MERGE (ipB:InventoryPolicy {policy_id: 'policy_ASIN_B', valid_from: datetime('2026-01-01T00:00:00Z')})
SET ipB.on_hand_units = 3100, ipB.lead_time_min_days = 6, ipB.lead_time_max_days = 17,
    ipB.safety_stock_days = 7, ipB.target_doi_days = 60,
    ipB.reorder_point_units = 7 * 18, ipB.max_single_order_units = 5000,
    ipB.active = true, ipB.created_at = datetime();
MERGE (ipB)-[:GOVERNS]->(pB);

MERGE (ipC:InventoryPolicy {policy_id: 'policy_ASIN_C', valid_from: datetime('2026-01-01T00:00:00Z')})
SET ipC.on_hand_units = 1500, ipC.lead_time_min_days = 6, ipC.lead_time_max_days = 17,
    ipC.safety_stock_days = 7, ipC.target_doi_days = 60,
    ipC.reorder_point_units = 7 * 22, ipC.max_single_order_units = 5000,
    ipC.active = true, ipC.created_at = datetime();
MERGE (ipC)-[:GOVERNS]->(pC);

// ---------- 13. Smoke test queries (run interactively in Browser) ----------
//
// (Q1) Show the full graph at a glance:
//   MATCH (n) RETURN n LIMIT 200;
//
// (Q2) For a given store on a date, fetch every metric snapshot:
//   MATCH (s:Store {store_id: 'store_demo_001'})<-[:OF_SCOPE]-(ms:MetricSnapshot)-[:ON_DATE]->(:DailySnapshot {date: date('2026-05-03')})
//   RETURN labels(ms) AS kind, properties(ms) AS metrics;
//
// (Q3) Active hard guardrails for a store:
//   MATCH (g:Guardrail {active: true, kind: 'must_respect'})-[:CONSTRAINS]->(:Store {store_id: 'store_demo_001'})
//   RETURN g.guardrail_id, g.rule_text, g.threshold_op, g.threshold_value;
//
// (Q4) Causal: which products will be affected if I cut campaign B by 30%?
//   MATCH (c:Campaign {campaign_id: 'camp_B_001'})-[ce:CAUSES_REVENUE]->(p:Product)
//   RETURN p.asin, ce.elasticity, ce.r2;
//
// (Q5) Inventory reorder check for ASIN_A:
//   MATCH (ip:InventoryPolicy {active: true})-[:GOVERNS]->(p:Product {asin: 'ASIN_A'})
//   MATCH (inv:InventorySnapshot)-[:OF_SCOPE]->(p)
//   WITH ip, inv ORDER BY inv.date DESC LIMIT 1
//   RETURN p.asin, inv.available_stock, inv.daily_velocity, ip.reorder_point_units,
//          inv.available_stock - ip.reorder_point_units AS units_above_reorder_point;
