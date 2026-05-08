"""
run.py — the entire loader. Read top to bottom.

Workflow:
  1. read every JSON file in fixtures/
  2. dispatch each to its mapper (mappers.py)
  3. collect all node/edge ops
  4. dry run prints them; --apply MERGEs into Neo4j over Bolt

Examples:
  python -m loader.run                       # dry run, prints first 10 ops
  python -m loader.run --apply               # writes to Neo4j (must be running)
  python -m loader.run --apply --wipe        # MATCH (n) DETACH DELETE n first
"""

from __future__ import annotations
import argparse
import json
import os
import sys
from pathlib import Path

from .mappers import MAPPERS


# Each label has one property that uniquely identifies it. Used to render
# `MERGE (n:Label {key_field: $value})` Cypher without guessing.
LABEL_KEY = {
    "Store": "store_id",
    "Product": "asin",
    "Campaign": "campaign_id",
    "DailySnapshot": "date",
    "MetricSnapshot": "snapshot_key",
    "AdsSnapshot": "snapshot_key",
    "AttributionSnapshot": "snapshot_key",
    "OrganicSnapshot": "snapshot_key",
    "CFOSnapshot": "snapshot_key",
    "InventorySnapshot": "snapshot_key",
    "TotalSnapshot": "snapshot_key",
    "WhatIfSnapshot": "snapshot_key",
    "PurchaseOrder": "po_id",
    "ShipmentOrder": "shipment_id",
    "Goal": "goal_id",
    "Guardrail": "guardrail_id",
    "InventoryPolicy": "policy_id",
}


def primary_key(labels):
    for L in labels:
        if L in LABEL_KEY:
            return LABEL_KEY[L]
    raise ValueError(f"no primary key for labels: {labels}")


# --------------------------------------------------------------------------
# Reading + dispatch
# --------------------------------------------------------------------------

def load_fixtures(fixtures_dir: Path) -> dict[str, dict]:
    out = {}
    for f in sorted(fixtures_dir.glob("*.json")):
        with f.open() as fh:
            out[f.name] = json.load(fh)
    return out


def collect_ops(fixtures: dict[str, dict]) -> list[tuple[str, dict]]:
    all_ops: list[tuple[str, dict]] = []
    for fname, fixture in fixtures.items():
        if fname not in MAPPERS:
            print(f"  skip   {fname:25s}  no mapper registered")
            continue
        ops = MAPPERS[fname](fixture)
        nodes = sum(1 for k, _ in ops if k == "node")
        edges = sum(1 for k, _ in ops if k == "edge")
        print(f"  ok     {fname:25s}  {nodes:3d} nodes, {edges:3d} edges")
        all_ops.extend(ops)
    print(f"\ntotal: {sum(1 for k,_ in all_ops if k=='node')} nodes, "
          f"{sum(1 for k,_ in all_ops if k=='edge')} edges across {len(fixtures)} fixtures")
    return all_ops


# --------------------------------------------------------------------------
# Cypher rendering
# --------------------------------------------------------------------------
# `MERGE` requires the label and key field to be in the query string itself
# (Cypher does not parameterize labels). So we render a tiny fragment per op.
# Only the values are parameterized.

def cypher_for_node(op) -> tuple[str, dict]:
    label_str = ":".join(op["labels"])
    key_field = primary_key(op["labels"])
    cypher = f"MERGE (n:{label_str} {{{key_field}: $key}}) SET n += $props"
    return cypher, {"key": op["key"], "props": op["props"]}


def cypher_for_edge(op) -> tuple[str, dict]:
    from_field = primary_key([op["from_label"]])
    to_field = primary_key([op["to_label"]])
    rel = op["type"]
    cypher = (
        f"MERGE (a:{op['from_label']} {{{from_field}: $from_key}}) "
        f"MERGE (b:{op['to_label']} {{{to_field}: $to_key}}) "
        f"MERGE (a)-[r:{rel}]->(b) "
        f"SET r += $props"
    )
    return cypher, {
        "from_key": op["from_key"],
        "to_key": op["to_id"],
        "props": op.get("props", {}) or {},
    }


# --------------------------------------------------------------------------
# Apply
# --------------------------------------------------------------------------

def apply_to_neo4j(all_ops, uri, user, password, wipe=False):
    try:
        from neo4j import GraphDatabase
    except ImportError:
        print("\nERROR: pip install neo4j  (or: pip install -r requirements.txt)\n")
        sys.exit(1)

    driver = GraphDatabase.driver(uri, auth=(user, password))
    with driver.session() as session:
        if wipe:
            session.run("MATCH (n) DETACH DELETE n")
            print("\nwiped graph")
        with session.begin_transaction() as tx:
            for kind, op in all_ops:
                cypher, params = (cypher_for_node(op) if kind == "node"
                                  else cypher_for_edge(op))
                tx.run(cypher, **params)
            tx.commit()
        # Verify counts
        result = session.run(
            "MATCH (n) WITH count(n) AS n_nodes "
            "MATCH ()-[r]->() RETURN n_nodes, count(r) AS n_edges"
        ).single()
        print(f"\nneo4j now contains: {result['n_nodes']} nodes, {result['n_edges']} edges")
    driver.close()


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------

def main():
    p = argparse.ArgumentParser()
    p.add_argument("--fixtures", default="fixtures", type=Path)
    p.add_argument("--apply", action="store_true",
                   help="MERGE all ops into Neo4j (default: dry run)")
    p.add_argument("--wipe", action="store_true",
                   help="DETACH DELETE all nodes before --apply")
    p.add_argument("--uri", default=os.environ.get("NEO4J_URI", "bolt://localhost:7687"))
    p.add_argument("--user", default=os.environ.get("NEO4J_USER", "neo4j"))
    p.add_argument("--password", default=os.environ.get("NEO4J_PASSWORD", "nyle_local_dev"))
    args = p.parse_args()

    fixtures = load_fixtures(args.fixtures)
    all_ops = collect_ops(fixtures)

    if not args.apply:
        print("\n(dry run, --apply to write to Neo4j) first 10 ops:\n")
        for kind, op in all_ops[:10]:
            print(kind, op)
        if len(all_ops) > 10:
            print(f"... +{len(all_ops)-10} more")
        return

    apply_to_neo4j(all_ops, args.uri, args.user, args.password, wipe=args.wipe)


if __name__ == "__main__":
    main()
