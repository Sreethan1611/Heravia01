import math
import os
from datetime import datetime, timezone
import requests
from dotenv import load_dotenv

load_dotenv()

HOST = "f6ef3ec6.databases.neo4j.io"
USER = os.getenv("NEO4J_USERNAME", "f6ef3ec6")
PASSWORD = os.getenv("NEO4J_PASSWORD")
DATABASE = os.getenv("NEO4J_DATABASE", "f6ef3ec6")

URL = f"https://{HOST}/db/{DATABASE}/query/v2"
HEADERS = {"Content-Type": "application/json", "Accept": "application/json"}

HALF_LIFE_DAYS = 180.0
LAMBDA = math.log(2) / HALF_LIFE_DAYS
ALPHA = 0.7  # Weight on self-decay vs. 0.3 on upstream dependency contagion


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


def compute_self_decay(is_deprecated, last_commit_date, now):
    if is_deprecated:
        return 1.0
    if not last_commit_date:
        # Active proprietary tools without a GitHub repo default to 0.0 unless flagged deprecated
        return 0.0
    try:
        dt = datetime.fromisoformat(last_commit_date.replace("Z", "+00:00"))
        days_stale = max(0.0, (now - dt).total_seconds() / 86400.0)
        return round(1.0 - math.exp(-LAMBDA * days_stale), 4)
    except ValueError:
        return 0.0


def classify_health(score):
    if score >= 0.75:
        return "ZOMBIE"
    if score >= 0.40:
        return "STALE"
    return "ACTIVE"


def main():
    now = datetime.now(timezone.utc)

    # 1. Fetch all tools and their upstream dependencies from Neo4j
    data = run_cypher("""
        MATCH (t:Tool)
        OPTIONAL MATCH (t)-[:DEPENDS_ON]->(dep:Tool)
        RETURN t.tool_id, t.name, t.is_deprecated, t.last_commit_date, collect(dep.tool_id)
    """)

    nodes = {}
    for row in data.get("values", []):
        tool_id, name, is_dep, last_commit, deps = row
        # Skip placeholder dependency nodes that weren't in RAW_TOOLS (no name)
        if not name:
            continue
        nodes[tool_id] = {
            "tool_id": tool_id,
            "name": name,
            "is_deprecated": bool(is_dep),
            "last_commit_date": last_commit,
            "depends_on": [d for d in deps if d],
        }

    # 2. Pass 1: Direct temporal decay
    for tid, info in nodes.items():
        info["self_decay"] = compute_self_decay(
            info["is_deprecated"], info["last_commit_date"], now
        )

    # 3. Pass 2: Topological propagation across DEPENDS_ON edges
    updates = []
    for tid, info in nodes.items():
        dep_risks = [nodes[d]["self_decay"] for d in info["depends_on"] if d in nodes]
        max_dep_risk = max(dep_risks) if dep_risks else 0.0

        if info["self_decay"] >= 1.0:
            drift = 1.0
        else:
            drift = min(1.0, round(ALPHA * info["self_decay"] + (1.0 - ALPHA) * max_dep_risk, 4))

        status = classify_health(drift)
        info["dep_risk"] = max_dep_risk
        info["drift_score"] = drift
        info["health_status"] = status

        updates.append({
            "tool_id": tid,
            "drift_score": drift,
            "self_decay": info["self_decay"],
            "dep_risk": max_dep_risk,
            "health_status": status,
        })

    # 4. Write drift scores back to Neo4j AuraDB
    run_cypher("""
        UNWIND $updates AS u
        MATCH (t:Tool {tool_id: u.tool_id})
        SET t.drift_score = u.drift_score,
            t.self_decay = u.self_decay,
            t.dep_risk = u.dep_risk,
            t.health_status = u.health_status
    """, {"updates": updates})

    print(f"[OK] Computed and saved Topological Drift for {len(updates)} tools.\n")

    # 5. Summary Report
    counts = {"ACTIVE": 0, "STALE": 0, "ZOMBIE": 0}
    for u in updates:
        counts[u["health_status"]] += 1

    print("=== ECOSYSTEM HEALTH SUMMARY ===")
    for k, v in counts.items():
        pct = (v / len(updates)) * 100
        print(f"  {k:<8}: {v:>3} tools ({pct:5.1f}%)")

    # Top 15 Highest-Drift Tools
    ranked = sorted(nodes.values(), key=lambda x: (-x["drift_score"], x["name"]))
    print("\n=== TOP 15 HIGHEST-DRIFT TOOLS ===")
    print(f"  {'Tool':<28} {'Drift':>6}  {'Self':>6}  {'Dep':>6}  {'Status'}")
    print("  " + "-" * 60)
    for t in ranked[:15]:
        print(f"  {t['name'][:27]:<28} {t['drift_score']:>6.3f}  {t['self_decay']:>6.3f}  {t['dep_risk']:>6.3f}  {t['health_status']}")

    # Tools affected by upstream dependency contagion
    contagion = [t for t in nodes.values() if t["dep_risk"] > 0.2 and t["self_decay"] < 0.75]
    if contagion:
        print("\n=== UPSTREAM DEPENDENCY CONTAGION DETECTED ===")
        for t in sorted(contagion, key=lambda x: -x["dep_risk"])[:10]:
            print(f"  - {t['name']} (self={t['self_decay']:.2f}, dep_risk={t['dep_risk']:.2f} -> drift={t['drift_score']:.2f})")


if __name__ == "__main__":
    main()