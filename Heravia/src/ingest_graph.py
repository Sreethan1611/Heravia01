import json
import os
import requests
from dotenv import load_dotenv

load_dotenv()

HOST = "f6ef3ec6.databases.neo4j.io"
USER = os.getenv("NEO4J_USERNAME", "f6ef3ec6")
PASSWORD = os.getenv("NEO4J_PASSWORD")
DATABASE = os.getenv("NEO4J_DATABASE", "f6ef3ec6")

URL = f"https://{HOST}/db/{DATABASE}/query/v2"
HEADERS = {"Content-Type": "application/json", "Accept": "application/json"}

def run_cypher(statement, parameters=None):
    resp = requests.post(
        URL,
        auth=(USER, PASSWORD),
        headers=HEADERS,
        json={"statement": statement, "parameters": parameters or {}},
        timeout=30,
    )
    resp.raise_for_status()
    body = resp.json()
    if body.get("errors"):
        raise RuntimeError(body["errors"])
    return body.get("data", {})

with open("data/tools_enriched.json", "r", encoding="utf-8") as f:
    tools = json.load(f)

# 1. Test connection & create constraints
run_cypher("CREATE CONSTRAINT tool_id_unique IF NOT EXISTS FOR (t:Tool) REQUIRE t.tool_id IS UNIQUE")
run_cypher("CREATE CONSTRAINT task_name_unique IF NOT EXISTS FOR (t:Task) REQUIRE t.name IS UNIQUE")
print("[OK] Connected to Neo4j AuraDB over HTTPS")

# 2. Bulk-load tools
INGEST_QUERY = """
UNWIND $tools AS t
MERGE (tool:Tool {tool_id: t.tool_id})
SET tool.name = t.name,
    tool.description = t.description,
    tool.github_repo = t.github_repo,
    tool.last_commit_date = t.last_commit_date,
    tool.stars = coalesce(t.stars, 0),
    tool.is_deprecated = coalesce(t.is_deprecated, false)
MERGE (lic:License {type: coalesce(t.license, "Unknown")})
SET lic.is_open_source = coalesce(t.is_open_source, false)
MERGE (tool)-[:LICENSED_UNDER]->(lic)
MERGE (dev:Developer {name: coalesce(t.developer, "Unknown")})
SET dev.type = coalesce(t.developer_type, "Unknown")
MERGE (dev)-[:BUILT]->(tool)
FOREACH (task_name IN coalesce(t.tasks, []) |
    MERGE (task:Task {name: task_name})
    MERGE (tool)-[:SOLVES]->(task)
)
FOREACH (dep_id IN coalesce(t.depends_on, []) |
    MERGE (dep:Tool {tool_id: dep_id})
    MERGE (tool)-[:DEPENDS_ON {is_critical: true}]->(dep)
)
FOREACH (int_id IN coalesce(t.integrates_with, []) |
    MERGE (other:Tool {tool_id: int_id})
    MERGE (tool)-[:INTEGRATES_WITH]->(other)
)
FOREACH (alt_id IN coalesce(t.alternatives, []) |
    MERGE (alt:Tool {tool_id: alt_id})
    MERGE (tool)-[:ALTERNATIVE_TO]->(alt)
)
"""
run_cypher(INGEST_QUERY, {"tools": tools})
print(f"[OK] Ingested {len(tools)} tools into AuraDB")

# 3. Verify
data = run_cypher("""
MATCH (t:Tool)-[:LICENSED_UNDER]->(l:License {is_open_source: true})
OPTIONAL MATCH (t)-[:ALTERNATIVE_TO]->(alt:Tool)
RETURN t.name AS tool, l.type AS license, collect(alt.tool_id) AS alternatives
""")
print("\nGraph Verification:")
for row in data.get("values", []):
    print(f"  - {row[0]} ({row[1]}) -> alternatives: {row[2]}")