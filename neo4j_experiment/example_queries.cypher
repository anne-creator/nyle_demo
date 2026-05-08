// Example Cypher queries for the Nyle graph experiment.
//
// Open http://localhost:7474, log in as neo4j / nyle_local_dev, then paste
// any block below into the query bar at the top.
//
// Replace 'case::margin_vs_revenue_conflict_001' if you loaded a different
// case. The customer_id namespace is printed by load_case.py at the end.


// =====================================================================
// 1. See the whole graph
// =====================================================================
// Useful first sanity check after loading. Drag nodes to lay it out.

MATCH (n {customer_id: 'case::margin_vs_revenue_conflict_001'})
RETURN n;


// =====================================================================
// 2. The cross domain question we cannot answer with flat JSON
// =====================================================================
// "If I touch camp_A_001, what goal will it trip and what store metric
// will the impact roll up to?"
// One query, the graph stitches the chain.

MATCH (g:Goal)-[:GOAL_CONSTRAINS_CAMPAIGN]->(c:Campaign {id: 'camp_A_001'})
MATCH (c)-[:PROMOTES]->(p:Product)-[r]->(s:Store)
WHERE c.customer_id = 'case::margin_vs_revenue_conflict_001'
RETURN g.id        AS constraining_goal,
       g.target    AS goal_target,
       c.id        AS campaign,
       c.acos      AS campaign_acos,
       p.id        AS promoted_product,
       p.revenue_share AS product_revenue_share,
       type(r)     AS store_impact_type,
       r.weight    AS store_impact_weight;


// =====================================================================
// 3. Find every product whose ad spend threatens the margin floor
// =====================================================================
// Walk: Goal -> Campaign -> Product, then check the campaign efficiency.

MATCH (g:Goal {id: 'goal_margin_floor'})-[:GOAL_CONSTRAINS_CAMPAIGN]->(c:Campaign)-[:PROMOTES]->(p:Product)
WHERE g.customer_id = 'case::margin_vs_revenue_conflict_001'
  AND c.acos > 0.13
RETURN p.id           AS asin,
       c.id           AS campaign,
       c.acos         AS acos,
       c.ad_spend     AS spend,
       p.net_margin_after_ads AS product_net_margin;


// =====================================================================
// 4. Goal tension report
// =====================================================================
// Two goals point at each other through a GOAL_TENSION edge with a weight.
// Surface the pair, sorted by tension strength.

MATCH (g1:Goal)-[r:GOAL_TENSION]->(g2:Goal)
WHERE g1.customer_id = 'case::margin_vs_revenue_conflict_001'
RETURN g1.id AS from_goal, g2.id AS to_goal, r.weight AS tension
ORDER BY tension DESC;


// =====================================================================
// 5. What does the agent see vs the old get_relationships blob
// =====================================================================
// Ask: "give me everything 2 hops away from store_demo_003".
// In the old world this was 7 API calls + a JSON blob. Here it is one query.

MATCH path = (s:Store {id: 'store_demo_003'})<-[*1..2]-(other)
WHERE s.customer_id = 'case::margin_vs_revenue_conflict_001'
RETURN path
LIMIT 50;


// =====================================================================
// 6. Counts by label and edge type
// =====================================================================
// Same audit load_case.py prints, but inside Browser.

MATCH (n {customer_id: 'case::margin_vs_revenue_conflict_001'})
RETURN labels(n)[0] AS label, count(*) AS n
ORDER BY label;

MATCH ({customer_id: 'case::margin_vs_revenue_conflict_001'})-[r]->({customer_id: 'case::margin_vs_revenue_conflict_001'})
RETURN type(r) AS edge_type, count(*) AS n
ORDER BY edge_type;
