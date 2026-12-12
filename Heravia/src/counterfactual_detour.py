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


def find_counterfactual_detours(tool_id, require_oss=False, top_k=3):
    # 1. Fetch source tool details
    src_data = run_cypher("""
        MATCH (u:Tool {tool_id: $tid})
        OPTIONAL MATCH (u)-[:LICENSED_UNDER]->(l:License)
        RETURN u.name, coalesce(u.health_status, 'ACTIVE'),
               coalesce(u.drift_score, 0.0), coalesce(l.type, 'Unknown'),
               coalesce(l.is_open_source, false)
    """, {"tid": tool_id})

    rows = src_data.get("values", [])
    if not rows:
        return None, []

    src_name, src_status, src_drift, src_lic, src_oss = rows[0]
    source_info = {
        "tool_id": tool_id,
        "name": src_name,
        "health_status": src_status,
        "drift_score": float(src_drift),
        "license": src_lic,
        "is_open_source": bool(src_oss),
    }

    # 2. Traverse 1-hop ALTERNATIVE_TO and 2-hop shared SOLVES->Task paths
    #    Score by: direct alternative bonus + shared integrations - drift penalty
    cand_data = run_cypher("""
        MATCH (u:Tool {tool_id: $tid})
        MATCH (v:Tool)
        WHERE v.tool_id <> u.tool_id
          AND v.name IS NOT NULL
          AND coalesce(v.health_status, 'ACTIVE') = 'ACTIVE'
        OPTIONAL MATCH (v)-[:LICENSED_UNDER]->(vl:License)
        WITH u, v, coalesce(vl.type, 'Unknown') AS v_lic,
             coalesce(vl.is_open_source, false) AS v_oss
        WHERE ($require_oss = false OR v_oss = true)

        // Check 1-hop direct alternative
        OPTIONAL MATCH (u)-[alt:ALTERNATIVE_TO]-(v)
        WITH u, v, v_lic, v_oss, (count(alt) > 0) AS is_direct_alt

        // Check 2-hop shared tasks
        OPTIONAL MATCH (u)-[:SOLVES]->(task:Task)<-[:SOLVES]-(v)
        WITH u, v, v_lic, v_oss, is_direct_alt, collect(DISTINCT task.name) AS shared_tasks

        WHERE is_direct_alt OR size(shared_tasks) > 0

        // Count shared integrations (proxy for lower migration friction)
        OPTIONAL MATCH (u)-[:INTEGRATES_WITH]-(eco:Tool)-[:INTEGRATES_WITH]-(v)
        WITH v, v_lic, v_oss, is_direct_alt, shared_tasks,
             collect(DISTINCT eco.tool_id) AS shared_integrations

        RETURN v.tool_id, v.name, coalesce(v.drift_score, 0.0),
               v_lic, v_oss, is_direct_alt, shared_tasks, shared_integrations
    """, {"tid": tool_id, "require_oss": require_oss})

    detours = []
    for row in cand_data.get("values", []):
        vid, vname, vdrift, vlic, voss, is_alt, tasks, integrations = row
        # Composite detour score: higher = better replacement, lower migration friction
        score = (
            (2.0 if is_alt else 0.0)
            + (1.0 * len(tasks))
            + (0.5 * len(integrations))
            - (1.5 * float(vdrift))
        )
        detours.append({
            "tool_id": vid,
            "name": vname,
            "drift_score": float(vdrift),
            "license": vlic,
            "is_open_source": bool(voss),
            "path_type": "1-hop Direct Alternative" if is_alt else "2-hop Task Equivalent",
            "shared_tasks": tasks,
            "shared_integrations": integrations,
            "detour_score": round(score, 3),
        })

    detours.sort(key=lambda x: (-x["detour_score"], x["drift_score"], x["name"]))
    return source_info, detours[:top_k]


def main():
    scenarios = [
        ("agentgpt", False, "Zombie Framework Migration"),
        ("kuzu", False, "Archived Database Detour"),
        ("pinecone", True, "Proprietary -> Open-Source Detour"),
        ("cursor", True, "Proprietary IDE -> Open-Source Detour"),
    ]

    for tid, req_oss, label in scenarios:
        src, detours = find_counterfactual_detours(tid, require_oss=req_oss, top_k=3)
        print("=" * 74)
        print(f"SCENARIO: {label}")
        if not src:
            print(f"  [!] Tool '{tid}' not found.")
            continue

        print(f"  SOURCE: {src['name']} [{src['health_status']}, drift={src['drift_score']:.2f}, license={src['license']}]")
        print(f"  CONSTRAINT: Active only" + (" + Open-Source required" if req_oss else ""))
        print("-" * 74)

        if not detours:
            print("  No active detour found in graph.")
        else:
            for i, d in enumerate(detours, 1):
                eco_str = ", ".join(d["shared_integrations"]) if d["shared_integrations"] else "none"
                task_str = ", ".join(d["shared_tasks"]) if d["shared_tasks"] else "direct-alt"
                print(f"  {i}. {d['name']:<18} (score={d['detour_score']:>4.2f}, drift={d['drift_score']:.2f}, {d['license']})")
                print(f"     Path: {d['path_type']} | Shared tasks: [{task_str}] | Shared stack: [{eco_str}]")
        print()


if __name__ == "__main__":
    main()