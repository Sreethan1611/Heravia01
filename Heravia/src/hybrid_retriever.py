import math
import os
from pathlib import Path
from urllib.parse import urlparse
import requests

try:
    import chromadb
except ImportError:
    chromadb = None

try:
    from dotenv import load_dotenv
except ImportError:
    def load_dotenv(*_args, **_kwargs):
        return False

APP_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = APP_DIR.parent

load_dotenv(APP_DIR / ".env", override=False)
load_dotenv(REPO_ROOT / ".env", override=False)

try:
    from .research_adapter import resolve_chroma_path
except ImportError:
    from research_adapter import resolve_chroma_path

_neo4j_uri = os.getenv("NEO4J_URI", "").strip()
_parsed_host = urlparse(_neo4j_uri if "://" in _neo4j_uri else f"https://{_neo4j_uri}").hostname if _neo4j_uri else None
HOST = _parsed_host or "f6ef3ec6.databases.neo4j.io"
DATABASE = os.getenv("NEO4J_DATABASE", "f6ef3ec6")
USER = os.getenv("NEO4J_USERNAME") or os.getenv("NEO4J_USER") or DATABASE or "f6ef3ec6"
PASSWORD = os.getenv("NEO4J_PASSWORD")

URL = f"https://{HOST}/db/{DATABASE}/query/v2"
HEADERS = {"Content-Type": "application/json", "Accept": "application/json"}

RRF_K = 60
DRIFT_PENALTY_BETA = 0.85   # Suppresses ZOMBIE tools (drift=1.0 loses 85% of score)
DEV_REPEAT_PENALTY = 0.65   # Discount if same developer already in top-N
OSS_DIVERSITY_BOOST = 1.15  # Slight boost for open-source alternatives when underrepresented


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


def fetch_graph_metadata():
    """Fetch drift scores, developer, license, and graph degree for all tools."""
    data = run_cypher("""
        MATCH (t:Tool)
        WHERE t.name IS NOT NULL
        OPTIONAL MATCH (t)-[:LICENSED_UNDER]->(l:License)
        OPTIONAL MATCH (d:Developer)-[:BUILT]->(t)
        OPTIONAL MATCH (t)-[r:INTEGRATES_WITH|ALTERNATIVE_TO]-()
        RETURN t.tool_id, t.name, coalesce(t.drift_score, 0.0),
               coalesce(t.health_status, 'ACTIVE'), coalesce(l.type, 'Unknown'),
               coalesce(l.is_open_source, false), coalesce(d.name, 'Unknown'),
               coalesce(d.type, 'Unknown'), count(DISTINCT r) AS degree
    """)
    meta = {}
    for row in data.get("values", []):
        tid, name, drift, status, lic, is_oss, dev, dev_type, degree = row
        meta[tid] = {
            "tool_id": tid,
            "name": name,
            "drift_score": float(drift),
            "health_status": status,
            "license": lic,
            "is_open_source": bool(is_oss),
            "developer": dev,
            "developer_type": dev_type,
            "degree": int(degree),
        }
    return meta


def shannon_entropy(labels):
    """Measures diversity of developers/licenses in top-K results (higher = more diverse)."""
    if not labels:
        return 0.0
    counts = {}
    for lbl in labels:
        counts[lbl] = counts.get(lbl, 0) + 1
    total = len(labels)
    return round(-sum((c / total) * math.log2(c / total) for c in counts.values()), 3)


def evaluate_list(items):
    """Compute IEEE evaluation metrics: Zombie Rate (ZRR), OSS Ratio, and Developer Entropy."""
    if not items:
        return {"zrr": 0.0, "oss_ratio": 0.0, "dev_entropy": 0.0}
    zombies = sum(1 for x in items if x["health_status"] == "ZOMBIE")
    oss = sum(1 for x in items if x["is_open_source"])
    devs = [x["developer"] for x in items]
    return {
        "zrr": round((zombies / len(items)) * 100, 1),
        "oss_ratio": round((oss / len(items)) * 100, 1),
        "dev_entropy": shannon_entropy(devs),
    }


def get_chroma_collection(chroma_path=None, collection_name=None):
    """Open the ChromaDB collection resolved relative to APP_DIR regardless of CWD."""
    if chromadb is None:
        raise ImportError("chromadb is not installed")
    resolved_path = resolve_chroma_path(chroma_path)
    col_name = (
        collection_name
        or os.getenv("HERAVIA_CHROMA_COLLECTION", "heravia_tools").strip()
        or "heravia_tools"
    )
    client = chromadb.PersistentClient(path=resolved_path)
    return client.get_collection(col_name)


def hybrid_search(
    collection,
    graph_meta,
    query,
    top_k=5,
    pool_size=20,
    chroma_path=None,
    collection_name=None,
):
    if collection is None:
        collection = get_chroma_collection(
            chroma_path=chroma_path,
            collection_name=collection_name,
        )
    # 1. Semantic retrieval from ChromaDB
    res = collection.query(query_texts=[query], n_results=pool_size)
    sem_ids = res["ids"][0]

    # Build candidate pool with graph metadata
    candidates = []
    for sem_rank, tid in enumerate(sem_ids, start=1):
        if tid not in graph_meta:
            continue
        info = dict(graph_meta[tid])
        info["sem_rank"] = sem_rank
        candidates.append(info)

    # Baseline: Top-K pure semantic (ChromaDB only)
    baseline = candidates[:top_k]

    # 2. Structural rank within candidate pool (higher graph degree + lower drift)
    by_graph = sorted(
        candidates,
        key=lambda x: (x["health_status"] != "ZOMBIE", x["degree"], -x["drift_score"]),
        reverse=True,
    )
    graph_rank_map = {c["tool_id"]: rank for rank, c in enumerate(by_graph, start=1)}

    # 3. Compute Drift-Penalized RRF score
    for c in candidates:
        g_rank = graph_rank_map[c["tool_id"]]
        rrf = (1.0 / (RRF_K + c["sem_rank"])) + (1.0 / (RRF_K + g_rank))
        drift_mult = 1.0 - (DRIFT_PENALTY_BETA * c["drift_score"])
        c["base_hybrid_score"] = rrf * drift_mult

    # 4. Greedy Diversity Re-ranking (Anti-Echo-Chamber)
    selected = []
    remaining = list(candidates)
    seen_devs = set()
    oss_count = 0

    while len(selected) < top_k and remaining:
        best_idx = 0
        best_score = -1.0
        for idx, c in enumerate(remaining):
            score = c["base_hybrid_score"]
            if c["developer"] in seen_devs:
                score *= DEV_REPEAT_PENALTY
            if c["is_open_source"] and oss_count < (top_k // 2 + 1):
                score *= OSS_DIVERSITY_BOOST
            if score > best_score:
                best_score = score
                best_idx = idx

        chosen = remaining.pop(best_idx)
        chosen["final_score"] = round(best_score, 5)
        selected.append(chosen)
        seen_devs.add(chosen["developer"])
        if chosen["is_open_source"]:
            oss_count += 1

    return baseline, selected


def main():
    collection = get_chroma_collection()
    graph_meta = fetch_graph_metadata()
    print(f"[OK] Loaded {len(graph_meta)} tools from Neo4j + ChromaDB.\n")

    test_queries = [
        "autonomous AI agent framework for coding",
        "OpenAI flagship reasoning LLM API model",
        "fast vector database for RAG semantic search",
    ]

    for q in test_queries:
        baseline, heravia = hybrid_search(collection, graph_meta, q, top_k=5)
        b_metrics = evaluate_list(baseline)
        h_metrics = evaluate_list(heravia)

        print("=" * 74)
        print(f"QUERY: \"{q}\"")
        print("-" * 74)
        print(f"  [Baseline Vector-Only]  ZRR: {b_metrics['zrr']:5.1f}% | OSS: {b_metrics['oss_ratio']:5.1f}% | Dev Entropy: {b_metrics['dev_entropy']}")
        for i, t in enumerate(baseline, 1):
            print(f"    {i}. {t['name']:<28} [{t['health_status']:<6}] dev={t['developer']:<14} oss={str(t['is_open_source']):<5}")

        print(f"\n  [Heravia Hybrid RRF]    ZRR: {h_metrics['zrr']:5.1f}% | OSS: {h_metrics['oss_ratio']:5.1f}% | Dev Entropy: {h_metrics['dev_entropy']}")
        for i, t in enumerate(heravia, 1):
            print(f"    {i}. {t['name']:<28} [{t['health_status']:<6}] dev={t['developer']:<14} oss={str(t['is_open_source']):<5}")
        print()


if __name__ == "__main__":
    main()