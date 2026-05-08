// ============================================================================
// Nyle Neo4j Schema: Constraints & Indexes (v0.1)
// ----------------------------------------------------------------------------
// Run once after `docker compose up -d`. Idempotent (uses IF NOT EXISTS).
//
// Apply via cypher-shell:
//   cat schema/constraints.cypher \
//     | docker exec -i nyle_neo4j_local cypher-shell -u neo4j -p nyle_local_dev
//
// Naming convention:
//   uniq_<label>_<key>   for uniqueness
//   idx_<label>_<key>    for non-unique secondary indexes
// ============================================================================

// ---------- Entity uniqueness ----------
CREATE CONSTRAINT uniq_store_id IF NOT EXISTS
FOR (s:Store) REQUIRE s.store_id IS UNIQUE;

CREATE CONSTRAINT uniq_product_asin IF NOT EXISTS
FOR (p:Product) REQUIRE p.asin IS UNIQUE;

CREATE CONSTRAINT uniq_campaign_id IF NOT EXISTS
FOR (c:Campaign) REQUIRE c.campaign_id IS UNIQUE;

// ---------- Time anchor ----------
CREATE CONSTRAINT uniq_daily_snapshot_date IF NOT EXISTS
FOR (d:DailySnapshot) REQUIRE d.date IS UNIQUE;

// ---------- Metric snapshot composite uniqueness ----------
// Each (snapshot_kind, scope_id, date, time_window) tuple is unique.
// We model this with a synthetic `snapshot_key` property the loader builds
// (e.g. "ads|store_demo_001|2026-05-07|last_30d").
CREATE CONSTRAINT uniq_ads_snapshot IF NOT EXISTS
FOR (n:AdsSnapshot) REQUIRE n.snapshot_key IS UNIQUE;

CREATE CONSTRAINT uniq_attribution_snapshot IF NOT EXISTS
FOR (n:AttributionSnapshot) REQUIRE n.snapshot_key IS UNIQUE;

CREATE CONSTRAINT uniq_organic_snapshot IF NOT EXISTS
FOR (n:OrganicSnapshot) REQUIRE n.snapshot_key IS UNIQUE;

CREATE CONSTRAINT uniq_cfo_snapshot IF NOT EXISTS
FOR (n:CFOSnapshot) REQUIRE n.snapshot_key IS UNIQUE;

CREATE CONSTRAINT uniq_inventory_snapshot IF NOT EXISTS
FOR (n:InventorySnapshot) REQUIRE n.snapshot_key IS UNIQUE;

CREATE CONSTRAINT uniq_total_snapshot IF NOT EXISTS
FOR (n:TotalSnapshot) REQUIRE n.snapshot_key IS UNIQUE;

CREATE CONSTRAINT uniq_whatif_snapshot IF NOT EXISTS
FOR (n:WhatIfSnapshot) REQUIRE n.snapshot_key IS UNIQUE;

// ---------- Plan orders ----------
CREATE CONSTRAINT uniq_purchase_order IF NOT EXISTS
FOR (po:PurchaseOrder) REQUIRE po.po_id IS UNIQUE;

CREATE CONSTRAINT uniq_shipment_order IF NOT EXISTS
FOR (so:ShipmentOrder) REQUIRE so.shipment_id IS UNIQUE;

// ---------- Constraints (the user-facing kind, not the DB kind) ----------
CREATE CONSTRAINT uniq_goal_id IF NOT EXISTS
FOR (g:Goal) REQUIRE (g.goal_id, g.valid_from) IS UNIQUE;

CREATE CONSTRAINT uniq_guardrail_id IF NOT EXISTS
FOR (g:Guardrail) REQUIRE (g.guardrail_id, g.valid_from) IS UNIQUE;

CREATE CONSTRAINT uniq_inventory_policy_id IF NOT EXISTS
FOR (ip:InventoryPolicy) REQUIRE (ip.policy_id, ip.valid_from) IS UNIQUE;

// ---------- Causal model registry ----------
CREATE CONSTRAINT uniq_causal_model IF NOT EXISTS
FOR (m:CausalModel) REQUIRE (m.name, m.version) IS UNIQUE;

// ---------- Secondary indexes for hot query paths ----------
CREATE INDEX idx_ads_snapshot_date IF NOT EXISTS
FOR (n:AdsSnapshot) ON (n.date);

CREATE INDEX idx_total_snapshot_date IF NOT EXISTS
FOR (n:TotalSnapshot) ON (n.date);

CREATE INDEX idx_inventory_snapshot_date IF NOT EXISTS
FOR (n:InventorySnapshot) ON (n.date);

CREATE INDEX idx_goal_active IF NOT EXISTS
FOR (g:Goal) ON (g.active);

CREATE INDEX idx_guardrail_active IF NOT EXISTS
FOR (g:Guardrail) ON (g.active);

CREATE INDEX idx_inventory_policy_active IF NOT EXISTS
FOR (ip:InventoryPolicy) ON (ip.active);

// Verify
SHOW CONSTRAINTS;
