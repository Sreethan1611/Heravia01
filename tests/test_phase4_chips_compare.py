import html as html_lib
import json
import os
import re
import sys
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


class Phase4ChipsAndCompareTests(unittest.TestCase):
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
        self.orig_rewrite_timeout = main.REWRITE_TIMEOUT_SECONDS
        self.orig_rewrite_model = main.REWRITE_MODEL
        self.orig_fast_model = main.FAST_MODEL
        self.orig_small_model = main.DRAFT_SMALL_MODEL
        self.orig_large_model = main.DRAFT_LARGE_MODEL
        self.orig_fuse_model = main.FUSE_MODEL
        main.SERPER_API_KEY = "SERPER_SECRET_P4"
        main.GROQ_API_KEY = "GROQ_SECRET_P4"
        main.GEMINI_API_KEY = None
        main.GROQ_TIMEOUT_SECONDS = 5.0
        main.REWRITE_TIMEOUT_SECONDS = 2.0
        main.REWRITE_MODEL = "openai/gpt-oss-20b"
        main.FAST_MODEL = "openai/gpt-oss-20b"
        main.DRAFT_SMALL_MODEL = "openai/gpt-oss-20b"
        main.DRAFT_LARGE_MODEL = "openai/gpt-oss-120b"
        main.FUSE_MODEL = "openai/gpt-oss-120b"

    def tearDown(self):
        main.SERPER_API_KEY = self.orig_serper_key
        main.GROQ_API_KEY = self.orig_groq_key
        main.GEMINI_API_KEY = self.orig_gemini_key
        main.GROQ_TIMEOUT_SECONDS = self.orig_groq_timeout
        main.REWRITE_TIMEOUT_SECONDS = self.orig_rewrite_timeout
        main.REWRITE_MODEL = self.orig_rewrite_model
        main.FAST_MODEL = self.orig_fast_model
        main.DRAFT_SMALL_MODEL = self.orig_small_model
        main.DRAFT_LARGE_MODEL = self.orig_large_model
        main.FUSE_MODEL = self.orig_fuse_model

    def _consume_sse(self, resp):
        try:
            return parse_sse_response(resp.get_data())
        finally:
            resp.close()

    def test_normalize_followups_dedup_and_static_backfill(self):
        self.assertEqual(main._normalize_followups([], has_results=False), [])
        self.assertEqual(
            main._normalize_followups(None, has_results=True),
            ["Compare top 2", "Filter to free tier", "Show API docs"],
        )

        # Semantically equivalent single chip should not duplicate fallback
        backfilled = main._normalize_followups(["Filter to only free tier options"], has_results=True)
        self.assertEqual(len(backfilled), 3)
        self.assertEqual(backfilled[0], "Filter to only free tier options")
        self.assertIn("Compare top 2", backfilled)
        self.assertIn("Show API docs", backfilled)
        self.assertNotIn("Filter to free tier", backfilled)

        # Model returns 3 distinct after deduplication (capped at 3 items and 80 chars)
        long_pill = "Compare telemetry and security options across " + ("extra " * 15)
        model_pills = main._normalize_followups(
            ["Self-hosted alternatives", "self-hosted alternatives", long_pill, "Fourth suggestion", "Fifth ignored"],
            has_results=True,
        )
        self.assertEqual(len(model_pills), 3)
        self.assertEqual(model_pills[0], "Self-hosted alternatives")
        self.assertIn("Fourth suggestion", model_pills)
        self.assertNotIn("Fifth ignored", model_pills)
        self.assertTrue(all(len(p) <= 80 for p in model_pills))

    def test_sse_and_ssr_followups_in_fast_and_fallback_modes(self):
        def fake_post(url, headers=None, json=None, timeout=None):
            if "serper.dev" in url:
                return FakeResponse(200, {
                    "organic": [
                        {"title": "FastTool - Quick AI", "link": "https://fasttool.example.com", "snippet": "AI automation tool"},
                        {"title": "SecondTool", "link": "https://secondtool.example.com", "snippet": "Another tool"},
                    ]
                })
            if (json or {}).get("response_format"):
                # Force structured fusion JSON failure so deep falls back to _enrich_snippet()
                return FakeResponse(200, {"choices": [{"message": {"content": "{broken"}}]})
            return FakeResponse(200, {"choices": [{"message": {"content": "Concise tool summary"}}]})

        client = main.app.test_client()
        with patch("main.requests.post", side_effect=fake_post):
            # 1. Fast mode SSE + cache hit
            r_fast = client.post("/api/discover", json={"question": "ai workflow tools", "engine": "fast"})
            ev_fast = self._consume_sse(r_fast)
            self.assertEqual(
                ev_fast[-1][1]["followups"],
                ["Compare top 2", "Filter to free tier", "Show API docs"],
            )

            # Cached hit retains backfilled followups
            r_fast_cached = client.post("/api/discover", json={"question": "ai workflow tools", "engine": "fast"})
            ev_fast_cached = self._consume_sse(r_fast_cached)
            self.assertTrue(ev_fast_cached[0][1]["cached"])
            self.assertEqual(
                ev_fast_cached[0][1]["followups"],
                ["Compare top 2", "Filter to free tier", "Show API docs"],
            )

            # 2. Deep mode fallback SSR HTML renders no-JS follow-up submit buttons
            r_ssr = client.post("/", data={"question": "ai workflow tools fallback", "engine": "deep"})
            self.assertEqual(r_ssr.status_code, 200)
            html_body = r_ssr.data.decode("utf-8")
            self.assertIn('class="h-followups"', html_body)
            self.assertIn('class="h-followup-pill"', html_body)
            self.assertIn("Compare top 2", html_body)
            self.assertIn("Filter to free tier", html_body)
            self.assertIn("Show API docs", html_body)

            # 3. GET /?q=... SSR history load also renders follow-up pills
            r_hist = client.get("/?q=ai+workflow+tools&engine=fast")
            self.assertEqual(r_hist.status_code, 200)
            hist_html = r_hist.data.decode("utf-8")
            self.assertIn('class="h-followup-pill"', hist_html)
            self.assertIn("Compare top 2", hist_html)

    def test_ssr_compare_toggle_and_xss_safe_metadata_serialization(self):
        def fake_post(url, headers=None, json=None, timeout=None):
            if "serper.dev" in url:
                return FakeResponse(200, {
                    "organic": [
                        {"title": "XSS Tool", "link": "https://xsstool.example.com", "snippet": "Tool snippet"},
                    ]
                })
            if (json or {}).get("response_format"):
                payload = {
                    "summary": "Safe comparison check.",
                    "tools": [
                        {
                            "name": 'XssTool " onfocus="alert(9)',
                            "url": "https://xsstool.example.com",
                            "pricing_model": "freemium",
                            "open_source": False,
                            "has_api": True,
                            "best_for": "<script>alert(1)</script> teams",
                            "pros": ['Fast & "quoted" <tag>'],
                            "cons": ["Needs config"],
                        }
                    ],
                    "followups": [],
                }
                return FakeResponse(200, {"choices": [{"message": {"content": __import__("json").dumps(payload)}}]})
            return FakeResponse(200, {"choices": [{"message": {"content": "Draft note"}}]})

        client = main.app.test_client()
        with patch("main.requests.post", side_effect=fake_post):
            resp = client.post("/", data={"question": "compare xss safety", "engine": "deep"})

        self.assertEqual(resp.status_code, 200)
        html_body = resp.data.decode("utf-8")
        self.assertIn('class="h-card__btn h-card__compare"', html_body)
        self.assertIn('aria-pressed="false"', html_body)
        self.assertNotIn("<script>alert(1)</script>", html_body)
        self.assertNotIn('" onfocus="alert(9)"', html_body)

        match = re.search(r'data-compare="([^"]+)"', html_body)
        self.assertIsNotNone(match)
        decoded_json = html_lib.unescape(match.group(1))
        meta = json.loads(decoded_json)
        self.assertEqual(meta["url"], "https://xsstool.example.com")
        self.assertEqual(meta["pricing_model"], "freemium")
        self.assertIs(meta["open_source"], False)
        self.assertIs(meta["has_api"], True)
        self.assertIn("pros", meta)
        self.assertIn("cons", meta)

    def test_submitting_static_followup_chips_triggers_phase2_context_injection(self):
        serper_queries = []
        draft_prompts = []

        def fake_post(url, headers=None, json=None, timeout=None):
            if "serper.dev" in url:
                serper_queries.append(json["q"])
                return FakeResponse(200, {
                    "organic": [
                        {"title": "CodeRabbit", "link": "https://coderabbit.ai", "snippet": "Hosted PR reviewer with free open-source tier."},
                        {"title": "PR-Agent", "link": "https://github.com/Codium-ai/pr-agent", "snippet": "Open-source PR automation tool."},
                    ]
                })
            messages = (json or {}).get("messages", [])
            user_msg = messages[-1]["content"] if messages else ""
            if user_msg.startswith("Rewrite the follow-up query"):
                if "free" in user_msg.lower():
                    return FakeResponse(200, {"choices": [{"message": {"content": "AI code review tools CodeRabbit PR-Agent free tier"}}]})
                return FakeResponse(200, {"choices": [{"message": {"content": "Compare CodeRabbit vs PR-Agent AI code review tools"}}]})
            draft_prompts.append(user_msg)
            if (json or {}).get("response_format"):
                payload = {
                    "summary": "CodeRabbit and PR-Agent compared.",
                    "tools": [
                        {
                            "name": "CodeRabbit",
                            "url": "https://coderabbit.ai",
                            "pricing_model": "freemium",
                            "open_source": False,
                            "has_api": True,
                            "best_for": "Turnkey PR reviews",
                            "pros": ["Fast setup"],
                            "cons": ["Hosted SaaS"],
                        },
                        {
                            "name": "PR-Agent",
                            "url": "https://github.com/Codium-ai/pr-agent",
                            "pricing_model": "open-source",
                            "open_source": True,
                            "has_api": True,
                            "best_for": "Self-hosted PR workflows",
                            "pros": ["Open source"],
                            "cons": ["Needs own API key"],
                        },
                    ],
                    "followups": [],
                }
                return FakeResponse(200, {"choices": [{"message": {"content": __import__("json").dumps(payload)}}]})
            return FakeResponse(200, {"choices": [{"message": {"content": "Draft comparison response"}}]})

        client = main.app.test_client()
        with patch("main.requests.post", side_effect=fake_post):
            # Turn 1 establishes CodeRabbit + PR-Agent in session context
            r1 = client.post("/api/discover", json={"question": "best AI code review tools", "engine": "deep"})
            ev1 = self._consume_sse(r1)
            self.assertEqual(ev1[-1][1]["followups"], ["Compare top 2", "Filter to free tier", "Show API docs"])
            draft_prompts.clear()

            # Click/submit static fallback pill 1: "Compare top 2"
            r2 = client.post("/api/discover", json={"question": "Compare top 2", "engine": "deep"})
            ev2 = self._consume_sse(r2)
            self.assertTrue(ev2[-1][1]["rewritten"])
            self.assertIn("CodeRabbit", ev2[-1][1]["effective_query"])
            self.assertTrue(any("<previous_context>" in p and "CodeRabbit" in p for p in draft_prompts))

            draft_prompts.clear()
            # Click/submit static fallback pill 2: "Filter to free tier"
            r3 = client.post("/api/discover", json={"question": "Filter to free tier", "engine": "deep"})
            ev3 = self._consume_sse(r3)
            self.assertTrue(ev3[-1][1]["rewritten"])
            self.assertIn("free tier", ev3[-1][1]["effective_query"].lower())
            self.assertTrue(any("<previous_context>" in p and "PR-Agent" in p for p in draft_prompts))


if __name__ == "__main__":
    unittest.main()
