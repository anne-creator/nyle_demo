"""Load one Nyle case (six visible JSON files) into a local Neo4j graph.

Run:
    python load_case.py                    # uses CASE_ID from .env
    python load_case.py wasted_ad_spend_001  # override case id

The script is deterministic: it wipes the customer's namespace before each
load so re-running gives you the exact same graph. Multi-tenant isolation is
done with a `customer_id` property on every node and a top-level `:Customer`
node, which mirrors the Option A multi-tenant pattern we plan to use in
production at the 1 to 100 customer scale.
"""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
from neo4j import GraphDatabase, Driver

REPO_ROOT = Path(__file__).resolve().parents[1]
CASES_DIR = REPO_ROOT / "ground_truth_sandbox" / "cases"


def load_case_files(case_id: str) -> dict[str, Any]:
    """Read every visible/*.json for a case into one dict."""
    case_dir = CASES_DIR / case_id
    if not case_dir.exists():
        raise SystemExit(f"case directory not found: {case_dir}")

    visible = case_dir / "visible"
    payload: dict[str, Any] = {}
    for path in sorted(visible.glob("*.json")):
        with path.open() as fh:
            payload[path.stem] = json.load(fh)

    manifest_path = case_dir / "case_manifest.json"
    if manifest_path.exists():
        with manifest_path.open() as fh:
            payload["case_manifest"] = json.load(fh)

    return payload


def wipe_customer(driver: Driver, customer_id: str) -> None:
    """Delete every node + edge belonging to this customer's namespace.

    Production note: in a real multi tenant deployment we would batch this
    through apoc.periodic.iterate to avoid lock pressure. Single case is fine
    in raw Cypher.
    """
    with driver.session() as session:
        session.run(
            "MATCH (n {customer_id: $cid}) DETACH DELETE n",
            cid=customer_id,
        )


def load_graph(driver: Driver, customer_id: str, case: dict[str, Any]) -> None:
    """Write nodes + edges for one case into Neo4j."""
    store = case["store_performance"]
    products = case["product_performance"]["products"]
    campaigns = case["ads_performance"]["campaigns"]
    inventory = {item["asin"]: item for item in case["inventory_status"]["items"]}
    goals = case["goals"]
    relationships = case["relationships"]

    store_id = store["store_id"]

    with driver.session() as session:
        # ----- Customer + Store ----------------------------------------------
        session.run(
            """
            MERGE (c:Customer {customer_id: $cid})
            MERGE (s:Store {customer_id: $cid, id: $store_id})
              SET s.revenue                = $rev,
                  s.gross_profit           = $gp,
                  s.ad_spend               = $ad,
                  s.acos                   = $acos,
                  s.net_profit_after_ads   = $npa,
                  s.net_margin_after_ads   = $nma,
                  s.time_window            = $tw,
                  s.revenue_goal_pct       = $goalpct,
                  s.growth_target_pct      = $gtp,
                  s.margin_floor_status    = $mfs,
                  s.margin_floor_target    = $mft
            MERGE (c)-[:OWNS]->(s)
            """,
            cid=customer_id,
            store_id=store_id,
            rev=store["metrics"]["revenue"],
            gp=store["metrics"]["gross_profit"],
            ad=store["metrics"]["ad_spend"],
            acos=store["metrics"]["acos"],
            npa=store["metrics"]["net_profit_after_ads"],
            nma=store["metrics"]["net_margin_after_ads"],
            tw=store["time_window"],
            goalpct=store["goal_progress"]["revenue_goal_pct_attained"],
            gtp=store["goal_progress"]["growth_target_pct"],
            mfs=store["goal_progress"]["net_margin_floor_status"],
            mft=store["goal_progress"]["net_margin_floor_target"],
        )

        # ----- Products + inventory ------------------------------------------
        for p in products:
            inv = inventory.get(p["asin"], {})
            session.run(
                """
                MERGE (prod:Product {customer_id: $cid, id: $asin})
                  SET prod.revenue               = $rev,
                      prod.revenue_share         = $rs,
                      prod.gross_margin          = $gm,
                      prod.net_margin_after_ads  = $nma,
                      prod.conversion_rate       = $conv,
                      prod.role                  = $role,
                      prod.available_units       = $au,
                      prod.daily_sales_velocity  = $dsv,
                      prod.days_of_inventory     = $doi,
                      prod.replenishment_eta     = $eta,
                      prod.stockout_risk         = $risk
                """,
                cid=customer_id,
                asin=p["asin"],
                rev=p["revenue"],
                rs=p["revenue_share"],
                gm=p["gross_margin"],
                nma=p["net_margin_after_ads"],
                conv=p["conversion_rate"],
                role=p["role"],
                au=inv.get("available_units"),
                dsv=inv.get("daily_sales_velocity"),
                doi=inv.get("days_of_inventory"),
                eta=inv.get("replenishment_eta_days"),
                risk=inv.get("stockout_risk"),
            )

        # ----- Campaigns + PROMOTES edge -------------------------------------
        for c in campaigns:
            session.run(
                """
                MERGE (camp:Campaign {customer_id: $cid, id: $cid_id})
                  SET camp.ad_spend           = $spend,
                      camp.attributed_sales   = $sales,
                      camp.acos               = $acos,
                      camp.roas               = $roas,
                      camp.conversion_rate    = $conv,
                      camp.budget_utilization = $bu,
                      camp.status             = $status
                WITH camp
                MATCH (prod:Product {customer_id: $cid, id: $asin})
                MERGE (camp)-[:PROMOTES]->(prod)
                """,
                cid=customer_id,
                cid_id=c["campaign_id"],
                spend=c["ad_spend"],
                sales=c["attributed_sales"],
                acos=c["acos"],
                roas=c["roas"],
                conv=c["conversion_rate"],
                bu=c["budget_utilization"],
                status=c["status"],
                asin=c["asin"],
            )

        # ----- Goals ---------------------------------------------------------
        for g in goals.get("store_level_goals", []):
            session.run(
                """
                MERGE (g:Goal {customer_id: $cid, id: $gid})
                  SET g.scope     = 'store',
                      g.metric    = $metric,
                      g.operator  = $op,
                      g.target    = $target,
                      g.horizon   = $horizon,
                      g.priority  = $priority
                """,
                cid=customer_id,
                gid=g["goal_id"],
                metric=g["metric"],
                op=g["operator"],
                target=g["target"],
                horizon=g["horizon"],
                priority=g["priority"],
            )

        for g in goals.get("product_level_goals", []):
            gid = f"goal_product_{g['asin']}_{g['metric']}"
            session.run(
                """
                MERGE (g:Goal {customer_id: $cid, id: $gid})
                  SET g.scope    = 'product',
                      g.metric   = $metric,
                      g.operator = $op,
                      g.target   = $target
                WITH g
                MATCH (prod:Product {customer_id: $cid, id: $asin})
                MERGE (g)-[:APPLIES_TO]->(prod)
                """,
                cid=customer_id,
                gid=gid,
                metric=g["metric"],
                op=g["operator"],
                target=g["target"],
                asin=g["asin"],
            )

        for guard in goals.get("guardrails", []):
            session.run(
                """
                MERGE (g:Guardrail {customer_id: $cid, id: $gid})
                  SET g.rule   = $rule,
                      g.status = $status
                """,
                cid=customer_id,
                gid=guard["guardrail_id"],
                rule=guard["rule"],
                status=guard["status"],
            )

        # ----- Relationships from relationships.json -------------------------
        # The case file already encodes the cross domain edges. We use it as
        # the authoritative source and only add type-specific Cypher per edge.
        for edge in relationships["edges"]:
            etype = edge["type"]
            props = {k: v for k, v in edge.items() if k not in {"from", "to", "type"}}
            session.run(
                f"""
                MATCH (a {{customer_id: $cid, id: $from_id}})
                MATCH (b {{customer_id: $cid, id: $to_id}})
                MERGE (a)-[r:{etype}]->(b)
                  SET r += $props
                """,
                cid=customer_id,
                from_id=edge["from"],
                to_id=edge["to"],
                props=props,
            )


def summarize(driver: Driver, customer_id: str) -> None:
    """Print a small audit so you can confirm the load worked."""
    queries = [
        ("nodes by label",
         "MATCH (n {customer_id: $cid}) RETURN labels(n)[0] AS label, count(*) AS n ORDER BY label"),
        ("edges by type",
         "MATCH ({customer_id: $cid})-[r]->({customer_id: $cid}) RETURN type(r) AS type, count(*) AS n ORDER BY type"),
    ]
    print(f"\nLoaded customer namespace: {customer_id}")
    print("=" * 60)
    with driver.session() as session:
        for label, q in queries:
            print(f"\n{label}:")
            for record in session.run(q, cid=customer_id):
                print(f"  {dict(record)}")


def main() -> None:
    load_dotenv()

    case_id = sys.argv[1] if len(sys.argv) > 1 else os.getenv("CASE_ID")
    if not case_id:
        raise SystemExit("CASE_ID not set. Pass as arg or put in .env")

    uri = os.environ["NEO4J_URI"]
    user = os.environ["NEO4J_USER"]
    password = os.environ["NEO4J_PASSWORD"]

    case = load_case_files(case_id)
    # In production the customer_id would be the seller account id. For the
    # sandbox we derive it from the case so each case gets its own namespace.
    customer_id = f"case::{case_id}"

    driver = GraphDatabase.driver(uri, auth=(user, password))
    try:
        driver.verify_connectivity()
        wipe_customer(driver, customer_id)
        load_graph(driver, customer_id, case)
        summarize(driver, customer_id)
        print(
            "\nOpen http://localhost:7474 and run\n"
            f"  MATCH (n {{customer_id: '{customer_id}'}}) RETURN n\n"
            "to see the whole graph."
        )
    finally:
        driver.close()


if __name__ == "__main__":
    main()
