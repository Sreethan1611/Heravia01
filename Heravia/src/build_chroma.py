import json
import chromadb

# 1. Create a persistent local ChromaDB folder
client = chromadb.PersistentClient(path="./chroma_db")
collection = client.get_or_create_collection(
    name="heravia_tools",
    configuration={"hnsw": {"space": "cosine"}}
)

# 2. Load your enriched tools
with open("data/tools_enriched.json", "r", encoding="utf-8") as f:
    tools = json.load(f)

# 3. Upsert into ChromaDB (safe to re-run without duplicates)
collection.upsert(
    ids=[t["tool_id"] for t in tools],
    documents=[
        f"{t['name']}: {t['description']} Tasks: {', '.join(t.get('tasks', []))}"
        for t in tools
    ],
    metadatas=[
        {
            "name": t["name"],
            "license": t.get("license", "Unknown"),
            "is_open_source": bool(t.get("is_open_source", False)),
            "stars": int(t.get("stars", 0)),
            "is_deprecated": bool(t.get("is_deprecated", False)),
        }
        for t in tools
    ],
)

print(f"[OK] Indexed {collection.count()} tools into ./chroma_db")

# 4. Run a quick semantic test query
query = "fast open source vector database written in Rust"
results = collection.query(query_texts=[query], n_results=2)

print(f"\nQuery: '{query}'")
for rank, (tool_id, dist, meta) in enumerate(
    zip(results["ids"][0], results["distances"][0], results["metadatas"][0]), start=1
):
    print(f"  {rank}. {meta['name']} (id={tool_id}, distance={dist:.4f}, license={meta['license']})")