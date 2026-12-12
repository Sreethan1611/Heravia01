import csv
import json
import statistics
import chromadb

from hybrid_retriever import fetch_graph_metadata, hybrid_search, evaluate_list
from counterfactual_detour import find_counterfactual_detours

BENCHMARK_QUERIES = [
    # --- Legacy / Deprecated / Retired Triggers (10) ---
    "autonomous AI agent framework for coding",
    "OpenAI flagship reasoning LLM API model",
    "OpenAI image generation API model",
    "Anthropic Claude Sonnet API model for RAG",
    "Google Gemini Flash API endpoint",
    "OpenAI text to speech audio API",
    "early autonomous task driven AI agent script",
    "private local document chat script with ChromaDB",
    "embedded property graph database for Graph-RAG",
    "Gradio web UI for running local LLMs",

    # --- Vector DB & Search (6) ---
    "fast vector database for RAG semantic search",
    "serverless embedded vector database for multimodal search",
    "PostgreSQL extension for vector similarity search",
    "hybrid BM25 and semantic vector search engine",
    "lightweight approximate nearest neighbor C++ library",
    "distributed billion-scale open-source vector database",

    # --- Orchestration, Serving & Routing (7) ---
    "stateful cyclic multi-agent workflow orchestration",
    "algorithmic prompt optimization framework for RAG",
    "high-throughput LLM inference server with PagedAttention",
    "unified Python gateway to route 100+ LLM APIs",
    "local quantized LLM runner for macOS and Windows",
    "structured JSON output validation for LLMs",
    "visual drag and drop LLM workflow builder",

    # --- Coding, Eval, Parsing & Fine-Tuning (7) ---
    "open-source AI coding agent for VS Code",
    "terminal based AI pair programming CLI with git",
    "LLM observability tracing and prompt evaluation",
    "RAG faithfulness and relevance evaluation framework",
    "parse PDFs and DOCX into clean Markdown for RAG",
    "fast low-VRAM LoRA fine-tuning library for LLMs",
    "programmable safety guardrails for LLM applications",
]


def mean_drift(items):
    if not items:
        return 0.0
    return round(sum(x["drift_score"] for x in items) / len(items), 4)


def stale_or_zombie_rate(items):
    if not items:
        return 0.0
    bad = sum(1 for x in items if x["health_status"] in ("ZOMBIE", "STALE"))
    return round((bad / len(items)) * 100, 1)


def main():
    client = chromadb.PersistentClient(path="./chroma_db")
    collection = client.get_collection("heravia_tools")
    graph_meta = fetch_graph_metadata()

    per_query = []
    b_zrr, h_zrr = [], []
    b_decay, h_decay = [], []
    b_drift, h_drift = [], []
    b_oss, h_oss = [], []
    b_ent, h_ent = [], []

    for q in BENCHMARK_QUERIES:
        baseline, heravia = hybrid_search(collection, graph_meta, q, top_k=5)
        bm = evaluate_list(baseline)
        hm = evaluate_list(heravia)

        bd, hd = mean_drift(baseline), mean_drift(heravia)
        bsz, hsz = stale_or_zombie_rate(baseline), stale_or_zombie_rate(heravia)

        b_zrr.append(bm["zrr"])
        h_zrr.append(hm["zrr"])
        b_decay.append(bsz)
        h_decay.append(hsz)
        b_drift.append(bd)
        h_drift.append(hd)
        b_oss.append(bm["oss_ratio"])
        h_oss.append(hm["oss_ratio"])
        b_ent.append(bm["dev_entropy"])
        h_ent.append(hm["dev_entropy"])

        per_query.append({
            "query": q,
            "baseline_zrr": bm["zrr"],
            "heravia_zrr": hm["zrr"],
            "baseline_decay_rate": bsz,
            "heravia_decay_rate": hsz,
            "baseline_mean_drift": bd,
            "heravia_mean_drift": hd,
            "baseline_oss": bm["oss_ratio"],
            "heravia_oss": hm["oss_ratio"],
            "baseline_entropy": bm["dev_entropy"],
            "heravia_entropy": hm["dev_entropy"],
            "baseline_top5": [x["name"] for x in baseline],
            "heravia_top5": [x["name"] for x in heravia],
        })

    # Pillar 3 Audit: Counterfactual Detour Coverage across ALL ZOMBIE tools
    zombies = [t for t in graph_meta.values() if t["health_status"] == "ZOMBIE"]
    detour_found = 0
    detour_details = []
    for z in zombies:
        _, detours = find_counterfactual_detours(z["tool_id"], require_oss=False, top_k=1)
        has_detour = len(detours) > 0
        if has_detour:
            detour_found += 1
        detour_details.append({
            "zombie_tool": z["name"],
            "detour_found": has_detour,
            "top_detour": detours[0]["name"] if has_detour else None,
            "path_type": detours[0]["path_type"] if has_detour else None,
        })

    detour_coverage = round((detour_found / len(zombies)) * 100, 1) if zombies else 0.0

    summary = [
        ("Zombie Recommendation Rate (ZRR %)", round(statistics.mean(b_zrr), 2), round(statistics.mean(h_zrr), 2)),
        ("Stale + Zombie Decay Rate (%)", round(statistics.mean(b_decay), 2), round(statistics.mean(h_decay), 2)),
        ("Mean Topological Drift Score", round(statistics.mean(b_drift), 4), round(statistics.mean(h_drift), 4)),
        ("Open-Source Representation (%)", round(statistics.mean(b_oss), 2), round(statistics.mean(h_oss), 2)),
        ("Developer Shannon Entropy (bits)", round(statistics.mean(b_ent), 3), round(statistics.mean(h_ent), 3)),
    ]

    # Save outputs
    with open("data/benchmark_results.json", "w", encoding="utf-8") as f:
        json.dump({
            "num_queries": len(BENCHMARK_QUERIES),
            "summary": [{"metric": m, "baseline": b, "heravia": h} for m, b, h in summary],
            "zombie_detour_coverage_pct": detour_coverage,
            "zombie_detour_count": f"{detour_found}/{len(zombies)}",
            "per_query": per_query,
            "detour_audit": detour_details,
        }, f, indent=2)

    with open("data/benchmark_summary.csv", "w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["Metric", "Baseline (Vector-Only)", "Heravia (Hybrid RRF + Drift)"])
        for row in summary:
            writer.writerow(row)

    # Print IEEE-ready table
    print("=" * 74)
    print(f"HERAVIA IEEE BENCHMARK RESULTS (N = {len(BENCHMARK_QUERIES)} queries, Top-5)")
    print("=" * 74)
    print(f"  {'Metric':<38} {'Baseline':>12} {'Heravia':>12}")
    print("  " + "-" * 64)
    for m, b, h in summary:
        print(f"  {m:<38} {b:>12} {h:>12}")
    print("-" * 74)
    print(f"  Pillar 3 Counterfactual Detour Coverage (All ZOMBIE tools): {detour_found}/{len(zombies)} ({detour_coverage}%)")
    print("=" * 74)
    print("[OK] Saved data/benchmark_results.json and data/benchmark_summary.csv")


if __name__ == "__main__":
    main()