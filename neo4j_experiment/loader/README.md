# Loader (skeleton)

This folder contains the per endpoint mapping logic that turns the 7 production
API responses into Neo4j MERGE operations defined in `schema/schema.md`.

## Files

| File | Purpose |
|------|---------|
| `endpoint_to_graph.py` | Pure mappers: `map_ads`, `map_attribution`, `map_organic`, `map_cfo`, `map_inventory`, `map_total`, `map_what_if`. Plus structural derivers (`derive_revenue_contribution`, `derive_margin_contribution`) and constraint writers (`upsert_goal`, `upsert_guardrail`). All return `UpsertOp` objects without touching Neo4j. |
| `loader.py` (TODO) | Orchestrator. Reads fixtures or live API, calls mappers, batches `UpsertOp` into Cypher, runs over Bolt. |
| `tests/test_mapping.py` (TODO) | Pure unit tests using fixture JSON, no Neo4j needed. |

## Why this split

The mapping layer is pure: same input always produces same `UpsertOp` list.
That keeps schema correctness testable without spinning up a database, and lets
loader changes (batching, retry, transactional scope) evolve independently.

## How to run the seed example (for now, before loader.py exists)

```bash
docker compose up -d
cat schema/constraints.cypher \
  | docker exec -i nyle_neo4j_local cypher-shell -u neo4j -p nyle_local_dev
cat schema/seed_wasted_ad_spend.cypher \
  | docker exec -i nyle_neo4j_local cypher-shell -u neo4j -p nyle_local_dev
open http://localhost:7474   # Neo4j Browser, run smoke queries from the seed file
```

## Next (after schema review)

1. Implement `loader.py` Cypher renderer.
2. Wire `ground_truth_sandbox/sandbox/fake_api.py` as the `live API` for an end to end mock run.
3. Add `tests/test_mapping.py` driven by `cases/*/visible/*.json`.
