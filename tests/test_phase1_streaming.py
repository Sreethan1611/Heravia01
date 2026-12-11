import json
import os
import sys
import time
import unittest
from unittest.mock import patch

HERAVIA_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "Heravia"))
if HERAVIA_DIR not in sys.path:
    sys.path.insert(0, HERAVIA_DIR)

os.environ.setdefault("HERAVIA_SKIP_DOTENV", "1")
os.environ.setdefault("HERAVIA_DB_PATH", ":memory:")
import main  # noqa: E402


class FakeResponse:
    def __init__(self, status_code=200, json_data=None, text=""):
        self.status_code = status_code
        self._json_data = json_data
        self.text = text

    def json(self):
        if self._json_data is None:
            raise ValueError("No JSON payload")
        return self._json_data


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


class Phase1StreamingTests(unittest.TestCase):
    def setUp(self):
        main.app.config["TESTING"] = True
        with main._cache_lock:
            main.cache.clear()
        with main._conv_lock:
            main.conversations.clear()
        self.orig_serper_key = main.SERPER_API_KEY
        self.orig_groq_key = main.GROQ_API_KEY
        self.orig_gemini_key = main.GEMINI_API_KEY
        self.orig_groq_timeout = main.GROQ_TIMEOUT_SECONDS
        self.orig_max_cache = main.MAX_CACHE_ENTRIES
        self.orig_fast_model = main.FAST_MODEL
        self.orig_small_model = main.DRAFT_SMALL_MODEL
        self.orig_large_model = main.DRAFT_LARGE_MODEL
        self.orig_fuse_model = main.FUSE_MODEL
        main.SERPER_API_KEY = "SERPER_SECRET_DO_NOT_LEAK"
        main.GROQ_API_KEY = "GROQ_SECRET_DO_NOT_LEAK"
        main.GEMINI_API_KEY = None
        main.GROQ_TIMEOUT_SECONDS = 5.0
        main.FAST_MODEL = "openai/gpt-oss-20b"
        main.DRAFT_SMALL_MODEL = "openai/gpt-oss-20b"
        main.DRAFT_LARGE_MODEL = "openai/gpt-oss-120b"
        main.FUSE_MODEL = "openai/gpt-oss-120b"

    def tearDown(self):
        main.SERPER_API_KEY = self.orig_serper_key
        main.GROQ_API_KEY = self.orig_groq_key
        main.GEMINI_API_KEY = self.orig_gemini_key
        main.GROQ_TIMEOUT_SECONDS = self.orig_groq_timeout
        main.MAX_CACHE_ENTRIES = self.orig_max_cache
        main.FAST_MODEL = self.orig_fast_model
        main.DRAFT_SMALL_MODEL = self.orig_small_model
        main.DRAFT_LARGE_MODEL = self.orig_large_model
        main.FUSE_MODEL = self.orig_fuse_model

    def _consume_sse(self, resp):
        try:
            return parse_sse_response(resp.get_data())
        finally:
            resp.close()

    def test_deep_parallel_fanout_timing_and_sse_stages(self):
        serper_calls = []

        def fake_post(url, headers=None, json=None, timeout=None):
            if "serper.dev" in url:
                serper_calls.append(json)
                return FakeResponse(
                    200,
                    {
                        "organic": [
                            {
                                "title": "CodeTool - Fast Assistant",
                                "link": "https://codetool.example.com/docs",
                                "snippet": "Open source AI code tool with REST API and free tier.",
                            },
                            {
                                "title": "LintBot",
                                "link": "https://github.com/example/lintbot",
                                "snippet": "Open-source automated PR reviewer.",
                            },
                        ]
                    },
                )
            model = (json or {}).get("model", "")
            if (json or {}).get("response_format"):
                return FakeResponse(200, {"choices": [{"message": {"content": "Fused concise answer."}}]})
            if model in (main.DRAFT_SMALL_MODEL, main.DRAFT_LARGE_MODEL):
                time.sleep(0.18)
                return FakeResponse(200, {"choices": [{"message": {"content": f"Draft from {model}"}}]})
            raise AssertionError(f"Unexpected URL/model: {url} / {model}")

        client = main.app.test_client()
        with patch("main.requests.post", side_effect=fake_post):
            t0 = time.perf_counter()
            resp = client.post(
                "/api/discover",
                json={"question": "best code review tools", "engine": "deep", "filters": ["api"], "category": "Coding"},
            )
            self.assertEqual(resp.status_code, 200)
            self.assertIn("text/event-stream", resp.content_type)
            self.assertEqual(resp.headers.get("Cache-Control"), "no-cache")
            self.assertEqual(resp.headers.get("X-Accel-Buffering"), "no")
            self.assertTrue(resp.headers.get("Set-Cookie"), "Session Set-Cookie must be sent cleanly before stream")
            self.assertEqual(len(serper_calls), 0, "Response headers must flush before stream body runs")

            events = self._consume_sse(resp)
            elapsed = time.perf_counter() - t0

        # 3 sequential calls at 0.18s each would take >= 0.54s; parallel must finish close to ~0.18s
        self.assertLess(elapsed, 0.45)
        self.assertEqual(len(serper_calls), 1)
        self.assertIn("API", serper_calls[0]["q"])
        self.assertIn("Coding AI tools", serper_calls[0]["q"])

        names = [e[0] for e in events]
        self.assertEqual(names[0], "searching")
        self.assertIn("drafting", names)
        self.assertIn("fusing", names)
        self.assertEqual(names[-1], "done")

        done_payload = events[-1][1]
        self.assertEqual(done_payload["answer"], "Fused concise answer.")
        self.assertFalse(done_payload["cached"])
        self.assertEqual(len(done_payload["snippets"]), 2)
        self.assertEqual(done_payload["models"], {"mistral": "ok", "lama": "ok", "gpt": "ok"})
        self.assertIn("t_serper_ms", done_payload["timings"])
        self.assertIn("t_draft_parallel_ms", done_payload["timings"])
        self.assertIn("t_fuse_ms", done_payload["timings"])
        self.assertIn("t_total_ms", done_payload["timings"])

        # Follow-up GET / confirms Set-Cookie persisted history in session
        home = client.get("/")
        self.assertEqual(home.status_code, 200)
        self.assertIn(b"best code review tools", home.data)

    def test_fast_engine_skips_fusing_stage_and_unused_models(self):
        called_models = []

        def fake_post(url, headers=None, json=None, timeout=None):
            if "serper.dev" in url:
                return FakeResponse(200, {"organic": [{"title": "FastTool", "link": "https://fast.example.com", "snippet": "Fast AI API"}]})
            called_models.append((json or {}).get("model"))
            return FakeResponse(200, {"choices": [{"message": {"content": "Fast mistral reply."}}]})

        client = main.app.test_client()
        with patch("main.requests.post", side_effect=fake_post):
            resp = client.post("/api/discover", json={"question": "fast ai tool", "engine": "fast"})
            self.assertEqual(resp.status_code, 200)
            events = self._consume_sse(resp)

        stages = [e[0] for e in events]
        self.assertEqual(stages, ["searching", "drafting", "done"])
        self.assertNotIn("fusing", stages)
        self.assertEqual(called_models, [main.FAST_MODEL])
        self.assertEqual(events[-1][1]["answer"], "Fast mistral reply.")

    def test_partial_degradation_on_timeout_and_error(self):
        main.GROQ_TIMEOUT_SECONDS = 0.2

        def fake_serper(q, num=6):
            return [main._enrich_snippet({"title": "ToolA", "link": "https://toola.example.com", "snippet": "Helpful tool"})]

        def slow_gpt(question):
            time.sleep(1.2)
            return "Slow GPT response"

        def failing_lama(question, snippets):
            raise RuntimeError("Simulated crash")

        fuse_inputs = {}

        def fake_fuse(question, m, l, g):
            fuse_inputs["args"] = (m, l, g)
            return "Fused from surviving draft."

        client = main.app.test_client()
        t0 = time.perf_counter()
        with patch("main.serper_search", side_effect=fake_serper), \
             patch("main.ask_groq_mistral", return_value="Surviving mistral draft"), \
             patch("main.ask_groq_lama", side_effect=failing_lama), \
             patch("main.ask_groq_gpt", side_effect=slow_gpt), \
             patch("main.ask_groq_llama_fuse", side_effect=fake_fuse):
            resp = client.post("/api/discover", json={"question": "resilient tools", "engine": "deep"})
            self.assertEqual(resp.status_code, 200)
            events = self._consume_sse(resp)
        elapsed = time.perf_counter() - t0

        # Must NOT block on slow_gpt's 1.2s sleep after timeout hits
        self.assertLess(elapsed, 0.7)
        self.assertEqual(events[-1][0], "done")
        done = events[-1][1]
        self.assertEqual(done["answer"], "Fused from surviving draft.")
        self.assertEqual(done["models"]["mistral"], "ok")
        self.assertEqual(done["models"]["lama"], "error")
        self.assertEqual(done["models"]["gpt"], "timeout")
        self.assertEqual(fuse_inputs["args"][0], "Surviving mistral draft")

    def test_all_models_fail_emits_error_without_secret_leak(self):
        def fake_post(url, headers=None, json=None, timeout=None):
            if "serper.dev" in url:
                return FakeResponse(200, {"organic": [{"title": "ToolB", "link": "https://toolb.example.com", "snippet": "Some tool"}]})
            return FakeResponse(429, text=f"Rate limit hit with token {main.GROQ_API_KEY}")

        client = main.app.test_client()
        with patch("main.requests.post", side_effect=fake_post), \
             self.assertLogs("heravia", level="WARNING") as logs:
            resp = client.post("/api/discover", json={"question": "rate limited query", "engine": "deep"})
            events = self._consume_sse(resp)

        self.assertEqual(events[-1][0], "error")
        err_msg = events[-1][1]["error"]
        self.assertIn("rate limit", err_msg.lower())
        self.assertNotIn(main.GROQ_API_KEY, err_msg)
        self.assertNotIn(main.SERPER_API_KEY, err_msg)
        for record in logs.output:
            self.assertNotIn(main.GROQ_API_KEY, record)
            self.assertNotIn(main.SERPER_API_KEY, record)

    def test_fusion_failure_falls_back_to_surviving_draft(self):
        def fake_serper(q, num=6):
            return [main._enrich_snippet({"title": "FallbackTool", "link": "https://fallback.example.com", "snippet": "Tool"})]

        client = main.app.test_client()
        with patch("main.serper_search", side_effect=fake_serper), \
             patch("main.ask_groq_mistral", return_value="Solid surviving draft"), \
             patch("main.ask_groq_lama", return_value="Error: rate limit"), \
             patch("main.ask_groq_gpt", return_value="Error: timeout"), \
             patch("main.ask_groq_llama_fuse", return_value="Fusion Error: 503 — provider down"):
            resp = client.post("/api/discover", json={"question": "fallback check", "engine": "deep"})
            events = self._consume_sse(resp)

        self.assertEqual(events[-1][0], "done")
        self.assertEqual(events[-1][1]["answer"], "Solid surviving draft")

    def test_cache_hit_and_bounded_eviction(self):
        main.MAX_CACHE_ENTRIES = 3
        for idx in range(5):
            main.set_cache(f"k{idx}", f"ans{idx}", [])
        self.assertEqual(len(main.cache), 3)
        self.assertIsNone(main.get_cached_response("k0"))
        self.assertIsNone(main.get_cached_response("k1"))
        self.assertIsNotNone(main.get_cached_response("k2"))

        call_count = {"serper": 0}

        def fake_post(url, headers=None, json=None, timeout=None):
            if "serper.dev" in url:
                call_count["serper"] += 1
                return FakeResponse(200, {"organic": [{"title": "CachedTool", "link": "https://cached.example.com", "snippet": "Cached snippet"}]})
            return FakeResponse(200, {"choices": [{"message": {"content": "Cached AI answer"}}]})

        client = main.app.test_client()
        with patch("main.requests.post", side_effect=fake_post):
            first = client.post("/api/discover", json={"question": "cache me", "engine": "fast"})
            first_events = self._consume_sse(first)
            second = client.post("/api/discover", json={"question": "cache me", "engine": "fast"})
            second_events = self._consume_sse(second)

        self.assertEqual(call_count["serper"], 1)
        self.assertFalse(first_events[-1][1]["cached"])
        self.assertEqual([e[0] for e in second_events], ["done"])
        self.assertTrue(second_events[0][1]["cached"])
        self.assertEqual(second_events[0][1]["answer"], "Cached AI answer")

    def test_post_fallback_shares_orchestration_and_renders_html(self):
        def fake_post(url, headers=None, json=None, timeout=None):
            if "serper.dev" in url:
                return FakeResponse(200, {"organic": [{"title": "HtmlTool", "link": "https://htmltool.example.com", "snippet": "Great tool"}]})
            return FakeResponse(200, {"choices": [{"message": {"content": "HTML fallback answer"}}]})

        client = main.app.test_client()
        with patch("main.requests.post", side_effect=fake_post):
            resp = client.post("/", data={"question": "no js test", "engine": "deep", "filters": "free", "category": "Coding"})

        self.assertEqual(resp.status_code, 200)
        self.assertIn(b"HTML fallback answer", resp.data)
        self.assertIn(b"HtmlTool", resp.data)
        self.assertIn(b"https://htmltool.example.com", resp.data)

    def test_input_validation_and_url_sanitization(self):
        bad_payloads = [
            {},
            {"question": "   "},
            {"question": 123},
            {"question": "x" * 501},
            {"question": "valid", "engine": "turbo"},
            {"question": "valid", "filters": ["unknown"]},
            {"question": "valid", "filters": 99},
            {"question": "valid", "category": "Hacking"},
        ]
        client = main.app.test_client()
        for body in bad_payloads:
            resp = client.post("/api/discover", json=body)
            self.assertEqual(resp.status_code, 400, f"Expected 400 for {body}")
            self.assertIn("error", resp.get_json())

        malicious = main._enrich_snippet({"title": "Evil", "link": "javascript:alert(1)", "snippet": "XSS"})
        data_url = main._enrich_snippet({"title": "Data", "link": "data:text/html,<script>", "snippet": "XSS"})
        valid = main._enrich_snippet({"title": "Safe", "link": "https://safe.example.com", "snippet": "OK"})
        self.assertEqual(malicious["url"], "")
        self.assertEqual(data_url["url"], "")
        self.assertEqual(valid["url"], "https://safe.example.com")

    def test_ask_groq_gpt_preserves_single_arg_signature(self):
        with patch("main.requests.post", return_value=FakeResponse(200, {"choices": [{"message": {"content": "Single arg ok"}}]})):
            res = main.ask_groq_gpt("test prompt")
        self.assertEqual(res, "Single arg ok")

    def test_serper_upstream_error_vs_genuine_empty(self):
        client = main.app.test_client()
        with patch("main.requests.post", return_value=FakeResponse(503, text="Service unavailable")):
            err_resp = client.post("/api/discover", json={"question": "serper outage", "engine": "deep"})
            err_events = self._consume_sse(err_resp)
        self.assertEqual(err_events[-1][0], "error")
        self.assertIn("unavailable", err_events[-1][1]["error"].lower())

        with patch("main.requests.post", return_value=FakeResponse(200, {"organic": []})):
            empty_resp = client.post("/api/discover", json={"question": "no matches query", "engine": "deep"})
            empty_events = self._consume_sse(empty_resp)
        self.assertEqual(empty_events[-1][0], "done")
        self.assertEqual(empty_events[-1][1]["answer"], "No search results found.")


if __name__ == "__main__":
    unittest.main()
