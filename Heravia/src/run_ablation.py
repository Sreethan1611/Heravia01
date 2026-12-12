import csv
import statistics
import chromadb

from hybrid_retriever import (
    fetch_graph_metadata,
    evaluate_list,
    RRF_K,
    DRIFT_PENALTY_BETA,
    DEV_REPEAT_PENALTY,
    OSS_DIVERSITY_BOOST,
)
from run_benchmark import BENCHMARK_QUERIES, mean_drift, stale_or_zombie_rate


def retrieve_variant(collection, graph_meta, query, mode, top_k=5, pool_size=20):
    res = collection.query(query_texts=[query], n_results=pool_size)
    sem_ids = res["ids"][0]

    candidates = []
    for sem_rank, tid in enumerate(sem_ids, start=1):
        if tid not in graph_meta:
            continue
        info = dict(graph_meta[tid])
        info["sem_rank"] = sem_rank
        candidates.append(info)

    if mode == "vector_only":
        return candidates[:top_k]

    # Structural rank
    if mode == "rrf_only":
        by_graph = sorted(candidates, key=lambda x: x["degree"], reverse=True)
    else:
        by_graph = sorted(
            candidates,
            key=lambda x: (x["health_status"] != "ZOMBIE", x["degree"], -x["drift_score"]),
            reverse=True,
        )
    graph_rank_map = {c["tool_id"]: r for r, c in enumerate(by_graph, start=1)}

    for c in candidates:
        g_rank = graph_rank_map[c["tool_id"]]
        rrf = (1.0 / (RRF_K + c["sem_rank"])) + (1.0 / (RRF_K + g_rank))
        if mode == "rrf_only":
            c["score"] = rrf
        else:
            c["score"] = rrf * (1.0 - DRIFT_PENALTY_BETA * c["drift_score"])

    if mode in ("rrf_only", "rrf_drift"):
        return sorted(candidates, key=lambda x: x["score"], reverse=True)[:top_k]

    # Full Heravia: greedy diversity re-ranking
    selected, remaining, seen_devs, oss_count = [], list(candidates), set(), 0
    while len(selected) < top_k and remaining:
        best_idx, best_score = 0, -1.0
        for idx, c in enumerate(remaining):
            s = c["score"]
            if c["developer"] in seen_devs:
                s *= DEV_REPEAT_PENALTY
            if c["is_open_source"] and oss_count < (top_k // 2 + 1):
                s *= OSS_DIVERSITY_BOOST
            if s > best_score:
                best_score, best_idx = s, idx
        chosen = remaining.pop(best_idx)
        selected.append(chosen)
        seen_devs.add(chosen["developer"])
        if chosen["is_open_source"]:
            oss_count += 1
    return selected


def main():
    client = chromadb.PersistentClient(path="./chroma_db")
    collection = client.get_collection("heravia_tools")
    graph_meta = fetch_graph_metadata()

    variants = [
        ("vector_only", "1. Vector-Only (Baseline)"),
        ("rrf_only", "2. + Graph RRF"),
        ("rrf_drift", "3. + Drift Penalty"),
        ("full", "4. Full Heravia (+ Diversity)"),
    ]

    rows = []
    for mode, label in variants:
        zrrs, decays, drifts, osss, ents = [], [], [], [], []
        for q in BENCHMARK_QUERIES:
            items = retrieve_variant(collection, graph_meta, q, mode, top_k=5)
            m = evaluate_list(items)
            zrrs.append(m["zrr"])
            decays.append(stale_or_zombie_rate(items))
            drifts.append(mean_drift(items))
            osss.append(m["oss_ratio"])
            ents.append(m["dev_entropy"])

        rows.append([
            label,
            round(statistics.mean(zrrs), 2),
            round(statistics.mean(decays), 2),
            round(statistics.mean(drifts), 4),
            round(statistics.mean(osss), 2),
            round(statistics.mean(ents), 3),
        ])

    with open("data/ablation_results.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["Variant", "ZRR (%)", "Decay (%)", "Mean Drift", "OSS (%)", "Dev Entropy"])
        writer.writerows(rows)

    print("=" * 84)
    print(f"HERAVIA ABLATION STUDY (N = {len(BENCHMARK_QUERIES)} queries, Top-5)")
    print("=" * 84)
    print(f"  {'Variant':<30} {'ZRR%':>7} {'Decay%':>8} {'Drift':>8} {'OSS%':>7} {'Entropy':>9}")
    print("  " + "-" * 74)
    for r in rows:
        print(f"  {r[0]:<30} {r[1]:>7.2f} {r[2]:>8.2f} {r[3]:>8.4f} {r[4]:>7.2f} {r[5]:>9.3f}")
    print("=" * 84)
    print("[OK] Saved data/ablation_results.csv")


if __name__ == "__main__":
    main()