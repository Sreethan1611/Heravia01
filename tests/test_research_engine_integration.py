import builtins
import json
import os
import sys
import tempfile
import unittest
from unittest.mock import patch
import requests

HERAVIA_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "Heravia"))
if HERAVIA_DIR not in sys.path:
    sys.path.insert(0, HERAVIA_DIR)

os.environ.setdefault("HERAVIA_SKIP_DOTENV", "1")
os.environ.setdefault("HERAVIA_DB_PATH", ":memory:")
import main  # noqa: E402
from src import research_adapter  # noqa: E402


class FakeHttpResponse:
    def __init__(self, status_code=200, json_data=None, text=""):
        self.status_code = status_code
        self._json_data = json_data
        self.text = text

    def json(self):
        if self._json_data is None:
            raise ValueError("No JSON payload")
        return self._json_data


class FakeChromaCollection:
    def __init__(self, ids, docs=None, metas=None):
        self._ids = ids
        self._docs = docs or [f"{tid}: Description for {tid} Tasks: Semantic Search" for tid in ids]
        self._metas = metas or [{"name": tid, "license": "Apache-2.0", "is_open_source": True} for tid in ids]

    def count(self):
        return len(self._ids)

    def query(self, query_texts=None, n_results=20, include=None):
        limit = min(len(self._ids), n_results or len(self._ids))
        return {
            "ids": [self._ids[:limit]],
            "documents": [self._docs[:limit]],
            "metadatas": [self._metas[:limit]],
        }


def parse_sse_response(raw_bytes):
    text = raw_bytes.decode("utf-8").replace("\r\n", "\n")
    events = []
    for block in text.split("\n\n"):
        if not block.strip():
            continue
        ev_name = None
        data_lines = []
        for line in block.split("\n"):
            if line.startswith("event:"):
                ev_name = line[6:].strip()
            elif line.startswith("data:"):
                data_lines.append(line[5:].strip())
        if data_lines:
            events.append((ev_name, json.loads("\n".join(data_lines))))
    return events


class ResearchEngineIntegrationTests(unittest.TestCase):
    def setUp(self):
        main.app.config["TESTING"] = True
        with main._cache_lock:
            main.cache.clear()
        with main._conv_lock:
            main.conversations.clear()
        research_adapter.reset_research_state_for_tests()

        self.orig_env = {
            k: os.environ.get(k)
            for k in (
                "NEO4J_URI",
                "NEO4J_USERNAME",
                "NEO4J_USER",
                "NEO4J_PASSWORD",
                "NEO4J_DATABASE",
                "HERAVIA_CHROMA_PATH",
                "HERAVIA_CHROMA_COLLECTION",
                "HERAVIA_CHROMA_AUTO_BUILD",
                "HERAVIA_TOOLS_JSON_PATH",
                "HERAVIA_RESEARCH_BACKEND",
            )
        }
        self.orig_serper = main.SERPER_API_KEY
        self.orig_groq = main.GROQ_API_KEY
        self.orig_gemini = main.GEMINI_API_KEY
        main.SERPER_API_KEY = "SERPER_SECRET_RES"
        main.GROQ_API_KEY = "GROQ_SECRET_RES"
        main.GEMINI_API_KEY = None

        self.tmp_chroma = tempfile.TemporaryDirectory()
        os.environ["HERAVIA_CHROMA_PATH"] = self.tmp_chroma.name
        os.environ["HERAVIA_CHROMA_COLLECTION"] = "heravia_tools"
        os.environ["NEO4J_URI"] = "neo4j+s://mockgraph.databases.neo4j.io"
        os.environ["NEO4J_DATABASE"] = "mockgraph"
        os.environ["NEO4J_PASSWORD"] = "SUPER_SECRET_NEO4J_PW_XYZ"

    def tearDown(self):
        research_adapter.reset_research_state_for_tests()
        self.tmp_chroma.cleanup()
        main.SERPER_API_KEY = self.orig_serper
        main.GROQ_API_KEY = self.orig_groq
        main.GEMINI_API_KEY = self.orig_gemini
        for k, v in self.orig_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v

    def _mock_chroma_module(self, collection):
        class FakeClient:
            def __init__(self, path=None):
                self.path = path

            def get_collection(self, name):
                return collection

        class FakeChromaMod:
            @staticmethod
            def PersistentClient(path=None):
                return FakeClient(path=path)

        return FakeChromaMod

    def test_strict_model_isolation_fast_deep_vs_research(self):
        # 1) Fast / Deep MUST NEVER touch research_adapter
        def fake_standard_post(url, headers=None, json=None, timeout=None):
            if "serper.dev" in url:
                return FakeHttpResponse(200, {"organic": [{"title": "StandardTool", "link": "https://std.example.com/", "snippet": "Standard result."}]})
            if "groq.com" in url:
                return FakeHttpResponse(200, {"choices": [{"message": {"content": "Standard draft."}}]})
            raise AssertionError(f"Unexpected call in standard mode: {url}")

        client = main.app.test_client()
        with patch.object(main, "_load_research_adapter", side_effect=AssertionError("Standard mode touched research adapter")), \
             patch("main.requests.post", side_effect=fake_standard_post):
            fast_resp = client.post("/api/discover", json={"question": "coding assistants", "engine": "fast"})
            events = dict(parse_sse_response(fast_resp.data))

        self.assertEqual(fast_resp.status_code, 200)
        done = events["done"]
        self.assertEqual(done["engine"], "fast")
        self.assertNotIn("research_telemetry", done)
        self.assertNotIn("research_meta", done["snippets"][0])

        # 2) Research MUST NEVER call Serper, Groq, or Gemini
        fake_col = FakeChromaCollection(["qdrant", "agentgpt"])
        fake_neo4j_rows = [
            ["qdrant", "Qdrant", 0.05, "ACTIVE", "Apache-2.0", True, "Qdrant", "Open-Source", 4, "Rust vector engine with REST API.", "qdrant/qdrant", 30000, ["Vector Storage"], ""],
            ["agentgpt", "AgentGPT", 0.92, "ZOMBIE", "GPL-3.0", True, "Reworkd", "Open-Source", 2, "Legacy autonomous agent.", "reworkd/AgentGPT", 35000, ["Autonomous Agent"], ""],
        ]

        def fake_research_cypher(stmt, params=None):
            return {"values": fake_neo4j_rows}

        with patch.dict(sys.modules, {"chromadb": self._mock_chroma_module(fake_col)}), \
             patch.object(research_adapter, "_run_neo4j_cypher", side_effect=fake_research_cypher), \
             patch.object(main, "serper_search", side_effect=AssertionError("Research called serper_search")), \
             patch.object(main, "ask_groq_mistral", side_effect=AssertionError("Research called mistral")), \
             patch.object(main, "ask_groq_lama", side_effect=AssertionError("Research called lama")), \
             patch.object(main, "ask_groq_gpt", side_effect=AssertionError("Research called gpt")), \
             patch.object(main, "ask_groq_llama_fuse", side_effect=AssertionError("Research called fusion")), \
             patch.object(main, "_post_gemini_chat", side_effect=AssertionError("Research called gemini")):
            res_resp = client.post("/api/discover", json={"question": "vector search", "engine": "research"})
            res_events = parse_sse_response(res_resp.data)

        names = [e[0] for e in res_events]
        self.assertEqual(names, ["searching", "fusing", "done"])
        res_done = res_events[-1][1]
        self.assertEqual(res_done["engine"], "research")
        self.assertIn("research_telemetry", res_done)
        self.assertEqual(res_done["snippets"][0]["name"], "Qdrant")
        self.assertIn("research_meta", res_done["snippets"][0])

    def test_cache_isolation_and_refresh_endpoint(self):
        client = main.app.test_client()
        serper_calls = []
        neo4j_calls = []

        def fake_std_post(url, headers=None, json=None, timeout=None):
            if "serper.dev" in url:
                serper_calls.append(json)
                return FakeHttpResponse(200, {"organic": [{"title": "WebPine", "link": "https://pinecone.io/", "snippet": "Web search tool."}]})
            if json and json.get("response_format"):
                payload = {
                    "summary": "Web fusion summary.",
                    "tools": [{"name": "WebPine", "url": "https://pinecone.io/", "pricing_model": "paid", "open_source": False, "has_api": True, "best_for": "Managed vector DB", "pros": ["Managed"], "cons": []}],
                    "followups": [],
                }
                return FakeHttpResponse(200, {"choices": [{"message": {"content": json_module.dumps(payload)}}]})
            return FakeHttpResponse(200, {"choices": [{"message": {"content": "Draft text"}}]})

        json_module = json
        fake_col = FakeChromaCollection(["qdrant"])
        fake_rows = [["qdrant", "Qdrant", 0.04, "ACTIVE", "Apache-2.0", True, "Qdrant", "Open-Source", 3, "Rust DB.", "qdrant/qdrant", 1000, ["Vector Storage"], ""]]

        def fake_cypher(stmt, params=None):
            neo4j_calls.append(stmt)
            return {"values": fake_rows}

        with patch("main.requests.post", side_effect=fake_std_post):
            deep_resp = client.post("/api/discover", json={"question": "vector database", "engine": "deep"})
            deep_done = dict(parse_sse_response(deep_resp.data))["done"]
        self.assertEqual(deep_done["engine"], "deep")
        self.assertEqual(len(serper_calls), 1)

        with patch.dict(sys.modules, {"chromadb": self._mock_chroma_module(fake_col)}), \
             patch.object(research_adapter, "_run_neo4j_cypher", side_effect=fake_cypher):
            res1 = client.post("/api/discover", json={"question": "vector database", "engine": "research"})
            done1 = dict(parse_sse_response(res1.data))["done"]
            self.assertEqual(done1["engine"], "research")
            self.assertFalse(done1["cached"])
            self.assertEqual(len(neo4j_calls), 1)

            # Second identical query hits research cache without re-querying Neo4j
            res2 = client.post("/api/discover", json={"question": "vector database", "engine": "research"})
            done2 = dict(parse_sse_response(res2.data))["done"]
            self.assertTrue(done2["cached"])
            self.assertEqual(len(neo4j_calls), 1)

            # Refresh invalidates research cache cleanly while leaving deep cache untouched
            ref = client.post("/api/research/refresh")
            self.assertEqual(ref.status_code, 200)
            self.assertTrue(ref.get_json()["refreshed"])

            res3 = client.post("/api/discover", json={"question": "vector database", "engine": "research"})
            done3 = dict(parse_sse_response(res3.data))["done"]
            self.assertFalse(done3["cached"])
            self.assertEqual(len(neo4j_calls), 2)

        # Deep query still hits its own isolated cache cleanly
        with patch("main.requests.post", side_effect=AssertionError("Deep cache must stay warm")):
            deep2 = client.post("/api/discover", json={"question": "vector database", "engine": "deep"})
            self.assertTrue(dict(parse_sse_response(deep2.data))["done"]["cached"])

    def test_schema_telemetry_mapping_and_url_security(self):
        fake_col = FakeChromaCollection(["badurl_tool", "stale_tool", "oss_tool"])
        fake_rows = [
            ["badurl_tool", "XSS Tool", 0.05, "ACTIVE", "MIT", True, "DevA", "Open-Source", 5, "API SDK engine.", "", 100, ["Vector Storage"], "javascript:alert(1)"],
            ["stale_tool", "StaleDB", 0.55, "STALE", "Proprietary", False, "DevB", "Corporate", 3, "Legacy database.", "", 50, ["Database"], "https://stale.example.com"],
            ["oss_tool", "Qdrant", 0.02, "ACTIVE", "Apache-2.0", True, "Qdrant", "Open-Source", 8, "Vector search REST API.", "qdrant/qdrant", 30000, ["Vector Storage"], ""],
        ]
        with patch.dict(sys.modules, {"chromadb": self._mock_chroma_module(fake_col)}), \
             patch.object(research_adapter, "_run_neo4j_cypher", return_value={"values": fake_rows}):
            res = research_adapter.run_research_discovery("vector database", top_k=5)

        tel = res["research_telemetry"]
        self.assertEqual(tel["engine"], "research")
        self.assertEqual(tel["zrr"], 0.0)
        self.assertGreater(tel["oss_ratio"], 0.5)
        self.assertGreater(tel["dev_entropy"], 1.0)

        by_id = {c["research_meta"]["tool_id"]: c for c in res["cards"]}
        self.assertEqual(by_id["badurl_tool"]["url"], "")
        self.assertEqual(by_id["oss_tool"]["url"], "https://github.com/qdrant/qdrant")
        self.assertEqual(by_id["stale_tool"]["research_meta"]["health_status"], "STALE")
        self.assertIn("research_meta", main._serialize_compare_card(by_id["stale_tool"]))

    def test_detour_endpoint_hops_oss_filter_and_validation(self):
        client = main.app.test_client()

        # Validation checks (400)
        self.assertEqual(client.post("/api/research/detour", json={}).status_code, 400)
        self.assertEqual(client.post("/api/research/detour", json={"tool_name": "a" * 205}).status_code, 400)
        self.assertEqual(client.post("/api/research/detour", json={"tool_name": "AgentGPT", "open_source_only": "yes"}).status_code, 400)

        captured_params = []

        def fake_cypher(stmt, params=None):
            captured_params.append(params or {})
            if "LIMIT 1" in stmt:
                return {"values": [["agentgpt", "AgentGPT", "ZOMBIE", 0.92, "GPL-3.0", True]]}
            return {
                "values": [
                    ["dify", "Dify", 0.05, "ACTIVE", "Apache-2.0", True, "LangGenius", True, ["Autonomous Agent"], ["langchain", "openai"], "langgenius/dify", ""],
                    ["langgraph", "LangGraph", 0.08, "ACTIVE", "MIT", True, "LangChain", False, ["Autonomous Agent"], ["langchain"], "langchain-ai/langgraph", ""],
                ]
            }

        with patch.object(research_adapter, "_run_neo4j_cypher", side_effect=fake_cypher):
            resp = client.post(
                "/api/research/detour",
                json={"tool_name": "AgentGPT", "tool_id": "agentgpt", "open_source_only": True},
            )
        self.assertEqual(resp.status_code, 200)
        data = resp.get_json()
        self.assertEqual(data["source_tool"], "AgentGPT")
        self.assertTrue(data["open_source_only"])
        self.assertTrue(captured_params[-1]["require_oss"])
        self.assertEqual(data["detours"][0]["hop_type"], "1-hop Direct")
        self.assertEqual(data["detours"][1]["hop_type"], "2-hop Task Equivalent")
        self.assertIn("ALTERNATIVE_TO", data["detours"][0]["graph_path"])
        self.assertIn("SOLVES", data["detours"][1]["graph_path"])
        self.assertIn("langchain", data["detours"][0]["shared_integrations"])

    def test_graceful_degradation_missing_chroma_neo4j_and_timeouts(self):
        client = main.app.test_client()

        # 1) Missing ./chroma_db with auto-build disabled
        os.environ["HERAVIA_CHROMA_AUTO_BUILD"] = "0"
        os.environ["HERAVIA_CHROMA_PATH"] = os.path.join(self.tmp_chroma.name, "nonexistent_dir")
        resp_chroma = client.post("/api/discover", json={"question": "test", "engine": "research"})
        ev_chroma = parse_sse_response(resp_chroma.data)
        self.assertEqual(ev_chroma[-1][0], "error")
        self.assertIn("chroma_db", ev_chroma[-1][1]["error"].lower())
        os.environ.pop("HERAVIA_CHROMA_AUTO_BUILD", None)

        # Restore existing dir but clear Neo4j credentials
        os.environ["HERAVIA_CHROMA_PATH"] = self.tmp_chroma.name
        os.environ["NEO4J_PASSWORD"] = ""
        os.environ["NEO4J_URI"] = ""
        detour_unconf = client.post("/api/research/detour", json={"tool_name": "Pinecone"})
        self.assertEqual(detour_unconf.status_code, 503)
        self.assertIn("not configured", detour_unconf.get_json()["error"].lower())
        self.assertNotIn("SUPER_SECRET_NEO4J_PW_XYZ", detour_unconf.get_data(as_text=True))

        # 2) Neo4j Timeout -> clean 503 without leaking secrets, standard fast route still works
        os.environ["NEO4J_URI"] = "neo4j+s://mockgraph.databases.neo4j.io"
        os.environ["NEO4J_PASSWORD"] = "SUPER_SECRET_NEO4J_PW_XYZ"
        with patch("src.research_adapter.requests.post", side_effect=requests.Timeout("timed out")):
            detour_to = client.post("/api/research/detour", json={"tool_name": "Pinecone"})
        self.assertEqual(detour_to.status_code, 503)
        self.assertIn("timed out", detour_to.get_json()["error"].lower())
        self.assertNotIn("SUPER_SECRET_NEO4J_PW_XYZ", detour_to.get_data(as_text=True))

        # Standard fast route keeps working cleanly
        def fake_fast(url, headers=None, json=None, timeout=None):
            if "serper.dev" in url:
                return FakeHttpResponse(200, {"organic": [{"title": "OK", "link": "https://ok.example.com", "snippet": "Works"}]})
            return FakeHttpResponse(200, {"choices": [{"message": {"content": "Fast still works."}}]})

        with patch("main.requests.post", side_effect=fake_fast):
            fast_ok = client.post("/api/discover", json={"question": "quick check", "engine": "fast"})
            fast_raw = fast_ok.data
        self.assertEqual(dict(parse_sse_response(fast_raw))["done"]["answer"], "Fast still works.")

    def test_broaden_guardrail_and_ssr_research_hydration(self):
        # _broaden_discovery_params relaxes filters/category while keeping engine='research'
        s1 = main._broaden_discovery_params("vector db", engine="research", filters=["opensource", "free"], category="Coding")
        self.assertEqual(s1["engine"], "research")
        self.assertEqual(s1["filters"], ["free"])
        s2 = main._broaden_discovery_params("vector db", engine="research", filters=[], category="Coding")
        self.assertEqual(s2["engine"], "research")
        self.assertEqual(s2["category"], "")
        s3 = main._broaden_discovery_params("vector db", engine="research", filters=[], category="")
        self.assertIsNone(s3)

        # SSR GET /?q=...&engine=research renders telemetry + drift badge + Find Active Detour button
        client = main.app.test_client()
        fake_col = FakeChromaCollection(["kuzu"])
        fake_rows = [["kuzu", "Kuzu", 0.90, "ZOMBIE", "MIT", True, "KuzuDB", "Open-Source", 3, "Archived graph DB.", "kuzudb/kuzu", 2500, ["Graph Database"], ""]]
        with patch.dict(sys.modules, {"chromadb": self._mock_chroma_module(fake_col)}), \
             patch.object(research_adapter, "_run_neo4j_cypher", return_value={"values": fake_rows}):
            ssr = client.get("/?q=graph+database&engine=research")
        self.assertEqual(ssr.status_code, 200)
        body = ssr.get_data(as_text=True)
        self.assertIn("h-research-telemetry", body)
        self.assertIn("ZOMBIE · Drift 0.90", body)
        self.assertIn("Find Active Detour", body)

    def test_detour_open_source_filter_surfaces_lower_ranked_oss(self):
        # Ranks 1..5 are all proprietary (high integration overlap); rank 6 is open-source.
        # Unfiltered top_k=5 clips out rank 6, while open_source_only=True surfaces it.
        all_rows = [
            ["prop1", "PropTool 1", 0.01, "ACTIVE", "Proprietary", False, "VendorA", True, ["LLM API"], ["a", "b", "c"], "", "https://p1.example.com"],
            ["prop2", "PropTool 2", 0.02, "ACTIVE", "Proprietary", False, "VendorB", True, ["LLM API"], ["a", "b"], "", "https://p2.example.com"],
            ["prop3", "PropTool 3", 0.03, "ACTIVE", "Proprietary", False, "VendorC", True, ["LLM API"], ["a"], "", "https://p3.example.com"],
            ["prop4", "PropTool 4", 0.04, "ACTIVE", "Proprietary", False, "VendorD", True, ["LLM API"], [], "", "https://p4.example.com"],
            ["prop5", "PropTool 5", 0.05, "ACTIVE", "Proprietary", False, "VendorE", False, ["LLM API"], ["a"], "", "https://p5.example.com"],
            ["oss6", "OpenRank6", 0.10, "ACTIVE", "Apache-2.0", True, "OpenOrg", False, ["LLM API"], [], "openorg/openrank6", ""],
        ]

        captured = []

        def fake_cypher(stmt, params=None):
            captured.append((stmt, dict(params or {})))
            if "LIMIT 1" in stmt:
                return {"values": [["src_prop", "SourceProp", "ACTIVE", 0.0, "Proprietary", False]]}
            if params and params.get("require_oss"):
                return {"values": [row for row in all_rows if row[5] is True]}
            return {"values": all_rows}

        with patch.object(research_adapter, "_run_neo4j_cypher", side_effect=fake_cypher):
            unfiltered = research_adapter.find_counterfactual_detours("SourceProp", "src_prop", open_source_only=False, top_k=5)
            oss_only = research_adapter.find_counterfactual_detours("SourceProp", "src_prop", open_source_only=True, top_k=5)

        self.assertEqual(len(unfiltered["detours"]), 5)
        self.assertTrue(all(not d["is_open_source"] for d in unfiltered["detours"]))
        self.assertEqual([d["tool_id"] for d in oss_only["detours"]], ["oss6"])
        self.assertTrue(oss_only["detours"][0]["is_open_source"])
        self.assertTrue(captured[-1][1]["require_oss"])
        self.assertIn("($require_oss = false OR v_oss = true)", captured[-1][0])

        # Defense-in-depth: even if mocked/downstream rows include proprietary items, filter before top_k slice
        def fake_unfiltered_mock(stmt, params=None):
            if "LIMIT 1" in stmt:
                return {"values": [["src_prop", "SourceProp", "ACTIVE", 0.0, "Proprietary", False]]}
            return {"values": all_rows}

        with patch.object(research_adapter, "_run_neo4j_cypher", side_effect=fake_unfiltered_mock):
            guarded = research_adapter.find_counterfactual_detours("SourceProp", "src_prop", open_source_only=True, top_k=5)
        self.assertEqual([d["tool_id"] for d in guarded["detours"]], ["oss6"])

    def test_chroma_path_resolution_cwd_independence(self):
        from src import hybrid_retriever

        expected = os.path.normpath(str(research_adapter.APP_DIR / "chroma_db"))
        orig_cwd = os.getcwd()
        try:
            for probe_cwd in (str(research_adapter.REPO_ROOT), tempfile.gettempdir()):
                os.chdir(probe_cwd)
                os.environ.pop("HERAVIA_CHROMA_PATH", None)
                self.assertEqual(research_adapter.resolve_chroma_path(), expected)
                self.assertEqual(hybrid_retriever.resolve_chroma_path(), expected)

                os.environ["HERAVIA_CHROMA_PATH"] = "./chroma_db"
                self.assertEqual(research_adapter.resolve_chroma_path(), expected)
                self.assertEqual(hybrid_retriever.resolve_chroma_path(), expected)
        finally:
            os.chdir(orig_cwd)

    def test_chroma_auto_bootstrap_and_disable_guard(self):
        empty_dir = os.path.join(self.tmp_chroma.name, "auto_bootstrap_store")
        os.makedirs(empty_dir, exist_ok=True)
        os.environ["HERAVIA_CHROMA_PATH"] = empty_dir
        os.environ["HERAVIA_CHROMA_AUTO_BUILD"] = "1"
        os.environ.pop("HERAVIA_TOOLS_JSON_PATH", None)

        upserts = []
        client_paths = []

        class BootstrapFakeCollection:
            def __init__(self):
                self._ids = []
                self._docs = []
                self._metas = []

            def count(self):
                return len(self._ids)

            def upsert(self, ids, documents, metadatas):
                self._ids = list(ids)
                self._docs = list(documents)
                self._metas = list(metadatas)
                upserts.append((self._ids, self._docs, self._metas))

            def query(self, query_texts=None, n_results=20, include=None):
                limit = min(len(self._ids), n_results or len(self._ids))
                return {
                    "ids": [self._ids[:limit]],
                    "documents": [self._docs[:limit]],
                    "metadatas": [self._metas[:limit]],
                }

        shared_col = BootstrapFakeCollection()

        class BootstrapChromaClient:
            def __init__(self, path=None):
                client_paths.append(path)

            def get_collection(self, name):
                raise RuntimeError("Collection does not exist yet")

            def get_or_create_collection(self, name=None, configuration=None):
                return shared_col

        class BootstrapChromaModule:
            @staticmethod
            def PersistentClient(path=None):
                return BootstrapChromaClient(path=path)

            @staticmethod
            def Client():
                return BootstrapChromaClient(path=":memory:")

        # 1) Auto-build populates from APP_DIR/data/tools_enriched.json cleanly
        research_adapter.reset_research_state_for_tests()
        with patch.dict(sys.modules, {"chromadb": BootstrapChromaModule}):
            col = research_adapter._state._ensure_chroma_collection()

        self.assertGreater(col.count(), 100)
        self.assertEqual(client_paths[-1], os.path.normpath(empty_dir))
        ids, docs, metas = upserts[0]
        self.assertIn("Tasks:", docs[0])
        self.assertIn("is_open_source", metas[0])
        self.assertIn("stars", metas[0])
        self.assertIn("is_deprecated", metas[0])

        # 2) Read-only primary path falls back to temp dir cleanly without crashing
        class ReadOnlyChromaModule:
            @staticmethod
            def PersistentClient(path=None):
                client_paths.append(path)
                if path == os.path.normpath(empty_dir):
                    raise PermissionError("Read-only filesystem")
                return BootstrapChromaClient(path=path)

            @staticmethod
            def Client():
                return BootstrapChromaClient(path=":memory:")

        research_adapter.reset_research_state_for_tests()
        shared_col._ids = []
        with patch.dict(sys.modules, {"chromadb": ReadOnlyChromaModule}):
            col_ro = research_adapter._state._ensure_chroma_collection()
        self.assertGreater(col_ro.count(), 100)
        self.assertEqual(client_paths[-1], os.path.join(tempfile.gettempdir(), "heravia_chroma_db"))

        # 3) HERAVIA_CHROMA_AUTO_BUILD=0 raises sanitized error with zero path leaks
        missing_dir = os.path.join(self.tmp_chroma.name, "strict_missing_store")
        os.environ["HERAVIA_CHROMA_PATH"] = missing_dir
        os.environ["HERAVIA_CHROMA_AUTO_BUILD"] = "0"
        research_adapter.reset_research_state_for_tests()
        with self.assertRaises(research_adapter.ResearchUnavailableError) as ctx:
            research_adapter._state._ensure_chroma_collection()
        msg = str(ctx.exception)
        self.assertIn("./chroma_db", msg)
        self.assertNotIn(missing_dir, msg)
        self.assertNotIn(tempfile.gettempdir(), msg)

    def test_ssr_get_query_leaves_composer_blank_and_populates_prompt(self):
        client = main.app.test_client()
        fake_col = FakeChromaCollection(["qdrant"])
        fake_rows = [["qdrant", "Qdrant", 0.03, "ACTIVE", "Apache-2.0", True, "Qdrant", "Open-Source", 5, "Rust vector DB.", "qdrant/qdrant", 30000, ["Vector Storage"], ""]]

        with patch.dict(sys.modules, {"chromadb": self._mock_chroma_module(fake_col)}), \
             patch.object(research_adapter, "_run_neo4j_cypher", return_value={"values": fake_rows}):
            ssr = client.get("/?q=vector+db&engine=research")

        self.assertEqual(ssr.status_code, 200)
        body = ssr.get_data(as_text=True)
        self.assertIn('<div class="h-user-prompt__bubble">vector db</div>', body)
        self.assertIn('></textarea>', body)
        self.assertNotIn('>vector db</textarea>', body)

    def test_simulated_render_no_chromadb_uses_lexical_bm25_and_detours(self):
        client = main.app.test_client()
        os.environ.pop("HERAVIA_RESEARCH_BACKEND", None)
        os.environ.pop("HERAVIA_TOOLS_JSON_PATH", None)
        research_adapter.reset_research_state_for_tests()

        real_import = builtins.__import__

        def fake_import_no_chroma(name, globals=None, locals=None, fromlist=(), level=0):
            if name == "chromadb" or name.startswith("chromadb."):
                raise ModuleNotFoundError("No module named 'chromadb'")
            return real_import(name, globals, locals, fromlist, level)

        # Subset of Neo4j AuraDB metadata matching real tool_ids inside Heravia/data/tools_enriched.json
        fake_neo4j_rows = [
            ["ollama", "Ollama", 0.0, "ACTIVE", "MIT", True, "Ollama", "Open-Source", 8, "Developer-friendly local LLM runner and server.", "ollama/ollama", 120000, ["Local Inference", "Model Serving"], ""],
            ["llama-cpp", "llama.cpp", 0.01, "ACTIVE", "MIT", True, "ggerganov", "Open-Source", 7, "LLM inference in C/C++ with minimal setup.", "ggml-org/llama.cpp", 80000, ["LLM Inference", "Quantization"], ""],
            ["gpt-6-luna", "GPT-6 Luna", 0.0, "ACTIVE", "Proprietary", False, "OpenAI", "Corporate", 6, "Proprietary flagship LLM reasoning model.", "", 0, ["LLM API", "Foundation Model"], "https://openai.com/api"],
            ["agentgpt", "AgentGPT", 0.92, "ZOMBIE", "GPL-3.0", True, "Reworkd", "Open-Source", 2, "Autonomous AI agents in your browser.", "reworkd/AgentGPT", 35000, ["Autonomous Agent"], ""],
        ]

        def fake_cypher(stmt, params=None):
            if "LIMIT 1" in stmt:
                return {"values": [["gpt-6-luna", "GPT-6 Luna", "ACTIVE", 0.0, "Proprietary", False]]}
            if "ALTERNATIVE_TO" in stmt and "shared_integrations" in stmt:
                return {
                    "values": [
                        ["ollama", "Ollama", 0.0, "ACTIVE", "MIT", True, "Ollama", False, ["Model Serving"], ["langchain"], "ollama/ollama", ""],
                    ]
                }
            return {"values": fake_neo4j_rows}

        with patch.dict(sys.modules, {"chromadb": None}), \
             patch("builtins.__import__", side_effect=fake_import_no_chroma), \
             patch.object(research_adapter, "_run_neo4j_cypher", side_effect=fake_cypher):
            res_resp = client.post("/api/discover", json={"question": "gpt oss", "engine": "research"})
            events = parse_sse_response(res_resp.data)

            self.assertEqual(res_resp.status_code, 200)
            self.assertEqual([ev[0] for ev in events], ["searching", "fusing", "done"])
            done = events[-1][1]
            self.assertEqual(done["engine"], "research")
            tel = done["research_telemetry"]
            self.assertEqual(tel["retrieval_backend"], "lexical_bm25")
            self.assertIn("zrr", tel)
            self.assertIn("oss_ratio", tel)
            self.assertIn("dev_entropy", tel)
            self.assertGreater(len(done["snippets"]), 0)
            self.assertEqual(done["snippets"][0]["research_meta"]["health_status"], "ACTIVE")

            # Detour endpoint remains 100% independent of chromadb
            detour_resp = client.post(
                "/api/research/detour",
                json={"tool_name": "GPT-6 Luna", "tool_id": "gpt-6-luna", "open_source_only": True},
            )
            self.assertEqual(detour_resp.status_code, 200)
            self.assertEqual(detour_resp.get_json()["detours"][0]["tool_id"], "ollama")

            # Explicit HERAVIA_RESEARCH_BACKEND="chroma" still errors when chromadb is missing
            os.environ["HERAVIA_RESEARCH_BACKEND"] = "chroma"
            research_adapter.reset_research_state_for_tests()
            strict_resp = client.post("/api/discover", json={"question": "gpt oss", "engine": "research"})
            strict_events = parse_sse_response(strict_resp.data)
            self.assertEqual(strict_events[-1][0], "error")
            self.assertIn("chromadb", strict_events[-1][1]["error"].lower())

    def test_lexical_bm25_scores_exact_and_multi_field_queries(self):
        col = research_adapter.LexicalBM25Collection(research_adapter.APP_DIR / "data" / "tools_enriched.json")
        self.assertGreater(col.count(), 100)

        vec_res = col.query(query_texts=["fast open source vector database written in Rust"], n_results=5)
        vec_ids = vec_res["ids"][0]
        self.assertIn("qdrant", vec_ids[:3])

        gpt_res = col.query(query_texts=["gpt oss"], n_results=6)
        self.assertEqual(len(gpt_res["ids"][0]), 6)
        self.assertEqual(len(gpt_res["documents"][0]), 6)

    def test_safe_markdown_prose_rendering_and_xss_escape(self):
        sample = (
            "Top picks include **GPT-OSS** with `REST` API:\n"
            "- **Fast**: low latency\n"
            "- <script>alert(1)</script> and **<img src=x onerror=alert(1)>**"
        )
        rendered = str(main.render_safe_prose_filter(sample))
        self.assertIn("<strong>GPT-OSS</strong>", rendered)
        self.assertIn('<code class="h-prose__code">REST</code>', rendered)
        self.assertIn('<ul class="h-prose__list">', rendered)
        self.assertIn("<li><strong>Fast</strong>: low latency</li>", rendered)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", rendered)
        self.assertIn("<strong>&lt;img src=x onerror=alert(1)&gt;</strong>", rendered)
        self.assertNotIn("<script>", rendered)
        self.assertNotIn("<img ", rendered)

        # SSR GET / escapes raw XSS tags while rendering structured emphasis safely
        client = main.app.test_client()
        payload_answer = "Use **SafeTool** now.\n- `<script>bad</script>`\n- <img src=x onerror=1>"
        with patch("main._run_discovery_with_telemetry", return_value=([], payload_answer, [], None)):
            resp = client.get("/?q=safe+tool&engine=fast")
        self.assertEqual(resp.status_code, 200)
        html_body = resp.get_data(as_text=True)
        self.assertIn("<strong>SafeTool</strong>", html_body)
        self.assertIn("&lt;img src=x onerror=1&gt;", html_body)
        self.assertNotIn("<img src=x onerror=1>", html_body)
        self.assertNotIn("<script>bad</script>", html_body)


if __name__ == "__main__":
    unittest.main()
