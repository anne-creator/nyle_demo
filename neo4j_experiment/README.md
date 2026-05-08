# Nyle Neo4j Local Experiment

A 5 minute end to end demo: take one Nyle case file, load it into a real Neo4j running on your laptop, and query it from Neo4j Browser. Built so Anne can see what Neo4j actually looks like before committing the agent to Stage 1.

## What is in this folder

```text
docker-compose.yml      Neo4j 5 community + APOC, single container
requirements.txt        Python deps: neo4j driver + dotenv
.env.example            Copy to .env. Holds bolt URI + creds + which case to load
load_case.py            Reads ../ground_truth_sandbox/cases/<case_id>/visible/*.json
                        and writes nodes + edges to Neo4j
example_queries.cypher  Paste these into Neo4j Browser
```

## Prerequisites

You need Docker Desktop. Check by running:

```bash
docker --version
```

If that errors, install from https://www.docker.com/products/docker-desktop and open it once so the daemon starts.

You also need Python 3.10 or newer. Check:

```bash
python3 --version
```

## Step by step

### 1. Start Neo4j

```bash
cd neo4j_experiment
docker compose up -d
```

First time pulls the image (~300 MB). Wait about 30 seconds for the healthcheck to go green:

```bash
docker compose ps
```

Open http://localhost:7474. Log in with:

```text
username: neo4j
password: nyle_local_dev
```

You will see an empty database. That is expected.

### 2. Install Python deps and load a case

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
python load_case.py
```

You should see output like:

```text
Loaded customer namespace: case::margin_vs_revenue_conflict_001
============================================================

nodes by label:
  {'label': 'Campaign', 'n': 2}
  {'label': 'Customer', 'n': 1}
  {'label': 'Goal', 'n': 3}
  {'label': 'Guardrail', 'n': 2}
  {'label': 'Product', 'n': 2}
  {'label': 'Store', 'n': 1}

edges by type:
  {'type': 'APPLIES_TO', 'n': 1}
  {'type': 'CAMPAIGN_PROMOTES_PRODUCT', 'n': 2}
  ...
```

### 3. See the graph

Back in Neo4j Browser, paste:

```cypher
MATCH (n {customer_id: 'case::margin_vs_revenue_conflict_001'}) RETURN n
```

A graph appears. Drag nodes to lay them out. Click a node to see its properties on the right (this is where the per node metrics like revenue, ACoS, days_of_inventory live).

### 4. Try the cross domain query

This is the punchline. Paste it:

```cypher
MATCH (g:Goal)-[:GOAL_CONSTRAINS_CAMPAIGN]->(c:Campaign {id: 'camp_A_001'})
MATCH (c)-[:PROMOTES]->(p:Product)-[r]->(s:Store)
WHERE c.customer_id = 'case::margin_vs_revenue_conflict_001'
RETURN g.id AS constraining_goal,
       c.id AS campaign,
       p.id AS promoted_product,
       type(r) AS store_impact_type,
       r.weight AS store_impact_weight;
```

One row comes back. That row is what the Stage 1 agent would see instead of seven API blobs. The chain (goal constrains campaign, campaign promotes product, product contributes to store) is data, not LLM guesswork.

More queries are in `example_queries.cypher`.

## Loading other cases

Either edit `.env` (set `CASE_ID=wasted_ad_spend_001`) and rerun, or pass the id directly:

```bash
python load_case.py inventory_constrained_growth_001
```

Each case lands under its own `customer_id` namespace, so you can load all three and switch between them in Browser without collisions.

## Common issues

`Cannot connect to Neo4j` from the Python script means the container is still starting. `docker compose logs neo4j -f` will show the readiness message.

`Authentication failure` means you started Neo4j with different creds in a previous run. Wipe the volume and restart:

```bash
docker compose down -v
docker compose up -d
```

## Tear down

Stop the container but keep data:

```bash
docker compose down
```

Stop and wipe everything:

```bash
docker compose down -v
```

## How this maps to production

Three things to know before we extend this beyond a demo:

1. The `customer_id` property is the multi tenant boundary. Production keeps a single Neo4j instance and isolates tenants by this property, which is the cheapest pattern at the 1 to 100 customer scale we are planning for.
2. The `load_case.py` script is the embryo of the ETL pipeline. In production it would run nightly per customer, pull from real Amazon APIs instead of case JSON, compute derived weights (revenue share, sensitivity), and upsert into Neo4j.
3. The agent never writes Cypher in prose. A `graph_query_tool` wraps a small set of templated queries so the LLM picks parameters, not query shape. Free form Cypher from the model is a footgun.
