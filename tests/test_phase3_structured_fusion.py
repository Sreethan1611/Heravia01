import json
import os
import sys
import tempfile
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


class Phase3StructuredFusionTests(unittest.TestCase):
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
        self.orig_rewrite_model = main.REWRITE_MODEL
        self.orig_fast_model = main.FAST_MODEL
        self.orig_small_model = main.DRAFT_SMALL_MODEL
        self.orig_large_model = main.DRAFT_LARGE_MODEL
        self.orig_fuse_model = main.FUSE_MODEL
        self.orig_fuse_effort = main.FUSE_REASONING_EFFORT
        self.orig_fuse_max = main.FUSE_MAX_TOKENS
        self.orig_gemini_model = main.GEMINI_MODEL
        main.SERPER_API_KEY = "SERPER_SECRET_P3"
        main.GROQ_API_KEY = "GROQ_SECRET_P3"
        main.GEMINI_API_KEY = None
        main.GROQ_TIMEOUT_SECONDS = 5.0
        main.REWRITE_MODEL = "openai/gpt-oss-20b"
        main.FAST_MODEL = "openai/gpt-oss-20b"
        main.DRAFT_SMALL_MODEL = "openai/gpt-oss-20b"
        main.DRAFT_LARGE_MODEL = "openai/gpt-oss-120b"
        main.FUSE_MODEL = "openai/gpt-oss-120b"
        main.FUSE_REASONING_EFFORT = "low"
        main.FUSE_MAX_TOKENS = 2048
        main.GEMINI_MODEL = "gemini-2.5-flash"

    def tearDown(self):
        main.SERPER_API_KEY = self.orig_serper_key
        main.GROQ_API_KEY = self.orig_groq_key
        main.GEMINI_API_KEY = self.orig_gemini_key
        main.GROQ_TIMEOUT_SECONDS = self.orig_groq_timeout
        main.REWRITE_MODEL = self.orig_rewrite_model
        main.FAST_MODEL = self.orig_fast_model
        main.DRAFT_SMALL_MODEL = self.orig_small_model
        main.DRAFT_LARGE_MODEL = self.orig_large_model
        main.FUSE_MODEL = self.orig_fuse_model
        main.FUSE_REASONING_EFFORT = self.orig_fuse_effort
        main.FUSE_MAX_TOKENS = self.orig_fuse_max
        main.GEMINI_MODEL = self.orig_gemini_model

    def _consume_sse(self, resp):
        try:
            return parse_sse_response(resp.get_data())
        finally:
            resp.close()

    def test_strict_json_schema_payload_and_followups_persistence(self):
        captured_groq_payloads = []

        def fake_post(url, headers=None, json=None, timeout=None):
            if "serper.dev" in url:
                return FakeResponse(200, {
                    "organic": [
                        {
                            "title": "CodeRabbit — AI Reviewer",
                            "link": "https://coderabbit.ai/pricing",
                            "snippet": "Automated PR reviews with REST API.",
                        },
                        {
                            "title": "PR-Agent",
                            "link": "https://github.com/Codium-ai/pr-agent",
                            "snippet": "Open source PR reviewer tool.",
                        },
                    ]
                })
            captured_groq_payloads.append(json)
            if (json or {}).get("response_format"):
                structured = {
                    "summary": "CodeRabbit fits hosted teams; PR-Agent offers open-source self-hosting.",
                    "tools": [
                        {
                            "name": "CodeRabbit",
                            "url": "https://coderabbit.ai/pricing",
                            "pricing_model": "freemium",
                            "open_source": False,
                            "has_api": True,
                            "best_for": "Teams wanting turnkey PR comments",
                            "pros": ["Fast GitHub integration", "Hosted zero setup"],
                            "cons": ["Paid tiers for large private teams"],
                        },
                        {
                            "name": "PR-Agent",
                            "url": "https://github.com/Codium-ai/pr-agent",
                            "pricing_model": "open-source",
                            "open_source": True,
                            "has_api": None,
                            "best_for": "Self-hosted open-source workflows",
                            "pros": ["Apache/MIT transparency"],
                            "cons": ["Requires own LLM key"],
                        },
                    ],
                    "followups": ["Compare CodeRabbit and PR-Agent", "Only open-source ones"],
                }
                return FakeResponse(200, {"choices": [{"message": {"content": __import__("json").dumps(structured)}}]})
            return FakeResponse(200, {"choices": [{"message": {"content": "Draft analysis"}}]})

        client = main.app.test_client()
        with patch("main.requests.post", side_effect=fake_post):
            resp = client.post("/api/discover", json={"question": "code review AI tools", "engine": "deep"})
            events = self._consume_sse(resp)

        # Verify draft & fusion GPT-OSS payloads
        draft_payloads = [p for p in captured_groq_payloads if not p.get("response_format")]
        fuse_payloads = [p for p in captured_groq_payloads if p.get("response_format")]
        self.assertEqual(len(draft_payloads), 3)
        for dp in draft_payloads:
            self.assertEqual(dp["reasoning_effort"], "low")
            self.assertEqual(dp["reasoning_format"], "hidden")
            self.assertEqual(dp["max_completion_tokens"], 768)
            self.assertNotIn("max_tokens", dp)

        self.assertEqual(len(fuse_payloads), 1)
        fp = fuse_payloads[0]
        self.assertEqual(fp["model"], "openai/gpt-oss-120b")
        self.assertEqual(fp["reasoning_effort"], "low")
        self.assertEqual(fp["reasoning_format"], "hidden")
        self.assertEqual(fp["max_completion_tokens"], 2048)
        self.assertNotIn("max_tokens", fp)
        rf = fp["response_format"]
        self.assertEqual(rf["type"], "json_schema")
        self.assertTrue(rf["json_schema"]["strict"])
        self.assertFalse(rf["json_schema"]["schema"]["additionalProperties"])

        done = events[-1][1]
        self.assertEqual(done["answer"], "CodeRabbit fits hosted teams; PR-Agent offers open-source self-hosting.")
        self.assertEqual(done["followups"], ["Compare CodeRabbit and PR-Agent", "Only open-source ones"])
        self.assertEqual(len(done["snippets"]), 2)
        self.assertTrue(done["snippets"][0]["structured"])
        self.assertEqual(done["snippets"][0]["pricing_model"], "freemium")
        self.assertTrue(done["snippets"][0]["has_api"])
        self.assertFalse(done["snippets"][0]["open_source"])

        # Followups persisted inside conversations[sid] turn
        with client.session_transaction() as sess:
            sid = sess["sid"]
        self.assertEqual(main.conversations[sid][-1]["followups"], ["Compare CodeRabbit and PR-Agent", "Only open-source ones"])

        # Cache hit preserves structured cards and followups
        with patch("main.requests.post", side_effect=AssertionError("Should hit cache")):
            resp_cached = client.post("/api/discover", json={"question": "code review AI tools", "engine": "deep"})
            cached_events = self._consume_sse(resp_cached)
        self.assertTrue(cached_events[0][1]["cached"])
        self.assertEqual(cached_events[0][1]["followups"], ["Compare CodeRabbit and PR-Agent", "Only open-source ones"])

        # Non-gpt-oss FUSE_MODEL switches response_format to json_object fallback
        main.FUSE_MODEL = "meta-llama/llama-4-maverick-17b-128e-instruct"
        non_oss_payloads = []

        def fake_non_oss(url, headers=None, json=None, timeout=None):
            non_oss_payloads.append(json)
            return FakeResponse(200, {"choices": [{"message": {"content": '{"summary":"ok","tools":[{"name":"CodeRabbit","url":"https://coderabbit.ai/pricing","pricing_model":"free","open_source":null,"has_api":null,"best_for":"reviews","pros":[],"cons":[]}],"followups":[]}'}}]})

        with patch("main.requests.post", side_effect=fake_non_oss):
            main.ask_groq_llama_fuse("q", "m", "l", "g", serper_results=[{"name": "CodeRabbit", "url": "https://coderabbit.ai/pricing", "snippet": "PR"}])
        self.assertEqual(non_oss_payloads[0]["response_format"], {"type": "json_object"})
        self.assertNotIn("reasoning_effort", non_oss_payloads[0])

    def test_url_normalization_strips_hallucinated_and_unsafe_urls_and_coerces_types(self):
        serper_items = [
            main._enrich_snippet({"title": "Safe Tool", "link": "https://safetool.io/docs", "snippet": "Docs and API"}),
        ]
        # Model returns wrapped markdown fence, tracking params/www/uppercase/trailing slash,
        # an invalid enum, string/int booleans, extra pros/cons, and two ungrounded/XSS tools.
        fenced_json = """```json
        {
          "summary": "Safe Tool matches cleanly.",
          "tools": [
            {
              "name": "Safe Tool",
              "url": "HTTPS://WWW.SafeTool.io/docs/?utm_source=google&ref=heravia&fbclid=123#top",
              "pricing_model": "CUSTOM-ENTERPRISE",
              "open_source": "yes",
              "has_api": 1,
              "best_for": "Developer docs search",
              "pros": ["Fast", "Clean", "Reliable", "Fourth should drop"],
              "cons": ["None listed", "A", "B", "Extra con"]
            },
            {
              "name": "Hallucinated Tool",
              "url": "https://never-returned-by-serper.example.com",
              "pricing_model": "free",
              "open_source": true,
              "has_api": true,
              "best_for": "Invented",
              "pros": [],
              "cons": []
            },
            {
              "name": "XSS Tool",
              "url": "javascript:alert(1)",
              "pricing_model": "free",
              "open_source": false,
              "has_api": false,
              "best_for": "Bad",
              "pros": [],
              "cons": []
            }
          ],
          "followups": ["Follow 1", "Follow 2", "Follow 3", "Follow 4 dropped"]
        }
        ```"""

        validated = main._validate_and_ground_fusion(fenced_json, serper_items)
        self.assertIsNotNone(validated)
        self.assertEqual(len(validated["tools"]), 1)
        tool = validated["tools"][0]
        # Canonical Serper URL restored without tracking params
        self.assertEqual(tool["url"], "https://safetool.io/docs")
        self.assertEqual(tool["pricing_model"], "unknown")
        self.assertIsNone(tool["open_source"])
        self.assertIsNone(tool["has_api"])
        self.assertEqual(len(tool["pros"]), 3)
        self.assertEqual(len(tool["cons"]), 3)
        self.assertEqual(validated["followups"], ["Follow 1", "Follow 2", "Follow 3"])

    def test_bounded_retry_recovery_and_fallback_to_enriched_snippets(self):
        serper_items = [main._enrich_snippet({"title": "EnrichedTool - Fast API", "link": "https://enriched.example.com", "snippet": "Open source AI tool"})]

        # 1. Recover on attempt 2 after attempt 1 malformed JSON
        calls_recover = []

        def post_recover(url, headers=None, json=None, timeout=None):
            calls_recover.append(json)
            if len(calls_recover) == 1:
                return FakeResponse(200, {"choices": [{"message": {"content": "{not valid json"}}]})
            valid = '{"summary":"Recovered on retry.","tools":[{"name":"EnrichedTool","url":"https://enriched.example.com","pricing_model":"free","open_source":true,"has_api":true,"best_for":"Devs","pros":["Good"],"cons":[]}],"followups":["Next"]}'
            return FakeResponse(200, {"choices": [{"message": {"content": valid}}]})

        with patch("main.requests.post", side_effect=post_recover):
            res = main.ask_groq_llama_fuse("q", "m", "l", "g", serper_results=serper_items)
        self.assertEqual(len(calls_recover), 2)
        parsed = main._try_parse_validated_fusion_json(res)
        self.assertEqual(parsed["summary"], "Recovered on retry.")

        # 2. All tools dropped / malformed twice -> cap at 1 retry & degrade cleanly to surviving draft + _enrich_snippet cards
        fuse_call_count = {"n": 0}

        def post_double_bad(url, headers=None, json=None, timeout=None):
            if "serper.dev" in url:
                return FakeResponse(200, {"organic": [{"title": "EnrichedTool - Fast API", "link": "https://enriched.example.com", "snippet": "Open source AI tool"}]})
            if (json or {}).get("response_format"):
                fuse_call_count["n"] += 1
                # Hallucinated URL not in Serper triggers drop -> all dropped -> retry -> all dropped
                bad = '{"summary":"Bad","tools":[{"name":"Fake","url":"https://fake.example.com","pricing_model":"free","open_source":true,"has_api":true,"best_for":"X","pros":[],"cons":[]}],"followups":[]}'
                return FakeResponse(200, {"choices": [{"message": {"content": bad}}]})
            return FakeResponse(200, {"choices": [{"message": {"content": "Surviving draft fallback summary."}}]})

        client = main.app.test_client()
        with patch("main.requests.post", side_effect=post_double_bad):
            resp = client.post("/api/discover", json={"question": "fallback test", "engine": "deep"})
            events = self._consume_sse(resp)
        self.assertEqual(fuse_call_count["n"], 2, "Must perform at most 1 retry on validation failure")
        done = events[-1][1]
        self.assertEqual(done["answer"], "Surviving draft fallback summary.")
        self.assertEqual(len(done["snippets"]), 1)
        self.assertFalse(done["snippets"][0]["structured"])
        self.assertEqual(done["snippets"][0]["url"], "https://enriched.example.com")

        # 3. Skip retry immediately on HTTP 429 rate limit
        rate_calls = {"n": 0}

        def post_429(url, headers=None, json=None, timeout=None):
            rate_calls["n"] += 1
            return FakeResponse(429, text="rate limit")

        with patch("main.requests.post", side_effect=post_429):
            err_res = main.ask_groq_llama_fuse("q", "m", "l", "g", serper_results=serper_items)
        self.assertEqual(rate_calls["n"], 1)
        self.assertTrue(err_res.startswith("Fusion Error: 429"))

    def test_gemini_draft_x_goog_api_key_and_fallback_without_leaking_keys(self):
        main.GEMINI_API_KEY = "GEMINI_SECRET_DO_NOT_LEAK"
        seen = []

        # 1. Gemini succeeds using x-goog-api-key header ONLY (never Bearer)
        def post_gemini_ok(url, headers=None, json=None, timeout=None):
            seen.append((url, headers))
            return FakeResponse(200, {"candidates": [{"content": {"parts": [{"text": "Gemini draft response."}]}}]})

        with patch("main.requests.post", side_effect=post_gemini_ok):
            ans = main.ask_groq_gpt("AI dev tools")
        self.assertEqual(ans, "Gemini draft response.")
        self.assertIn("generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent", seen[0][0])
        self.assertEqual(seen[0][1].get("x-goog-api-key"), "GEMINI_SECRET_DO_NOT_LEAK")
        self.assertNotIn("Authorization", seen[0][1])

        # 2. Gemini fails 401 -> falls back cleanly to Groq DRAFT_SMALL_MODEL without leaking key in logs or output
        fallback_calls = []

        def post_gemini_fail_then_groq(url, headers=None, json=None, timeout=None):
            fallback_calls.append((url, json))
            if "googleapis.com" in url:
                return FakeResponse(401, text=f"API_KEY_SERVICE_BLOCKED {main.GEMINI_API_KEY}")
            return FakeResponse(200, {"choices": [{"message": {"content": "Groq fallback draft."}}]})

        with patch("main.requests.post", side_effect=post_gemini_fail_then_groq), \
             self.assertLogs("heravia", level="WARNING") as logs:
            ans2 = main.ask_groq_gpt("AI dev tools")

        self.assertEqual(ans2, "Groq fallback draft.")
        self.assertEqual(len(fallback_calls), 2)
        self.assertEqual(fallback_calls[1][1]["model"], main.DRAFT_SMALL_MODEL)
        self.assertEqual(fallback_calls[1][1]["max_completion_tokens"], 768)
        for rec in logs.output:
            self.assertNotIn("GEMINI_SECRET_DO_NOT_LEAK", rec)
            self.assertNotIn("GROQ_SECRET_P3", rec)

    def test_dotenv_loader_respects_existing_env_vars(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            env_file = os.path.join(tmpdir, ".env")
            with open(env_file, "w", encoding="utf-8") as fh:
                fh.write("# comment\nHERAVIA_TEST_NEW=from_dotenv\nHERAVIA_TEST_EXISTING=overridden\n")
            fake_main_file = os.path.join(tmpdir, "sub", "main.py")
            os.makedirs(os.path.dirname(fake_main_file), exist_ok=True)
            with patch.dict(os.environ, {"HERAVIA_TEST_EXISTING": "from_shell"}, clear=False):
                os.environ.pop("HERAVIA_TEST_NEW", None)
                os.environ.pop("HERAVIA_SKIP_DOTENV", None)
                with patch.object(main, "__file__", fake_main_file):
                    main._load_local_env()
                self.assertEqual(os.environ.get("HERAVIA_TEST_NEW"), "from_dotenv")
                self.assertEqual(os.environ.get("HERAVIA_TEST_EXISTING"), "from_shell")
                os.environ.pop("HERAVIA_TEST_NEW", None)
                os.environ["HERAVIA_SKIP_DOTENV"] = "1"

    def test_ssr_renders_structured_and_fallback_cards_cleanly(self):
        def fake_post(url, headers=None, json=None, timeout=None):
            if "serper.dev" in url:
                return FakeResponse(200, {
                    "organic": [
                        {"title": "Cursor", "link": "https://cursor.com", "snippet": "AI IDE for developers"},
                        {"title": "GenericTool", "link": "https://generic.example.com", "snippet": "AI utility"},
                    ]
                })
            if (json or {}).get("response_format"):
                payload = {
                    "summary": "Cursor stands out for IDE coding.",
                    "tools": [
                        {
                            "name": "Cursor",
                            "url": "https://cursor.com",
                            "pricing_model": "freemium",
                            "open_source": False,
                            "has_api": True,
                            "best_for": "Full-project AI editing",
                            "pros": ["Codebase indexing", "Inline edits"],
                            "cons": ["Closed source"],
                        },
                        {
                            "name": "GenericTool",
                            "url": "https://generic.example.com",
                            "pricing_model": "unknown",
                            "open_source": None,
                            "has_api": None,
                            "best_for": "",
                            "pros": [],
                            "cons": [],
                        },
                    ],
                    "followups": ["Compare Cursor pricing"],
                }
                return FakeResponse(200, {"choices": [{"message": {"content": __import__("json").dumps(payload)}}]})
            return FakeResponse(200, {"choices": [{"message": {"content": "Draft note"}}]})

        client = main.app.test_client()
        with patch("main.requests.post", side_effect=fake_post):
            resp = client.post("/", data={"question": "AI code editors", "engine": "deep"})

        self.assertEqual(resp.status_code, 200)
        html = resp.data.decode("utf-8")
        self.assertIn("Cursor stands out for IDE coding.", html)
        self.assertIn("Best for", html)
        self.assertIn("Full-project AI editing", html)
        self.assertIn("Codebase indexing", html)
        self.assertIn("Closed source", html)
        self.assertIn("Freemium", html)
        self.assertIn("Web Result", html)  # fallback badge on GenericTool when unknown/null


if __name__ == "__main__":
    unittest.main()
