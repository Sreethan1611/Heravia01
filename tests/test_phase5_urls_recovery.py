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


class Phase5UrlsAndRecoveryTests(unittest.TestCase):
    def setUp(self):
        main.app.config["TESTING"] = True
        with main._cache_lock:
            main.cache.clear()
        with main._conv_lock:
            main.conversations.clear()
        self.orig_serper_key = main.SERPER_API_KEY
        self.orig_groq_key = main.GROQ_API_KEY
        self.orig_gemini_key = main.GEMINI_API_KEY
        main.SERPER_API_KEY = "SERPER_SECRET_P5_999"
        main.GROQ_API_KEY = "GROQ_SECRET_P5_999"
        main.GEMINI_API_KEY = None

    def tearDown(self):
        main.SERPER_API_KEY = self.orig_serper_key
        main.GROQ_API_KEY = self.orig_groq_key
        main.GEMINI_API_KEY = self.orig_gemini_key

    def _extract_initial_state(self, html_text):
        match = re.search(r'data-initial-state="([^"]+)"', html_text)
        self.assertIsNotNone(match, "Expected data-initial-state attribute on .h-canvas")
        import html as html_lib

        return json.loads(html_lib.unescape(match.group(1)))

    def test_get_shareable_url_valid_restore_and_prefill(self):
        serper_calls = []

        def fake_post(url, headers=None, json=None, timeout=None):
            if "serper.dev" in url:
                serper_calls.append(json)
                return FakeResponse(
                    200,
                    {
                        "organic": [
                            {
                                "title": "Qdrant — Vector Database",
                                "link": "https://qdrant.tech/",
                                "snippet": "Open-source vector search engine with REST and gRPC API.",
                            },
                            {
                                "title": "Weaviate",
                                "link": "https://weaviate.io/",
                                "snippet": "Open-source vector database with free cloud sandbox.",
                            },
                        ]
                    },
                )
            if "groq.com" in url:
                model = json.get("model", "")
                if json.get("response_format"):
                    payload = {
                        "summary": "Qdrant and Weaviate are solid vector databases.",
                        "tools": [
                            {
                                "name": "Qdrant",
                                "url": "https://qdrant.tech/",
                                "pricing_model": "open-source",
                                "open_source": True,
                                "has_api": True,
                                "best_for": "High-performance vector search",
                                "pros": ["Rust core"],
                                "cons": [],
                            }
                        ],
                        "followups": ["Compare top 2", "Show deployment guide"],
                    }
                    return FakeResponse(200, {"choices": [{"message": {"content": json_lib_dumps(payload)}}]})
                return FakeResponse(200, {"choices": [{"message": {"content": f"Draft from {model}"}}]})
            raise AssertionError(f"Unexpected URL {url}")

        import json as json_lib

        json_lib_dumps = json_lib.dumps

        client = main.app.test_client()
        with patch("main.requests.post", side_effect=fake_post):
            resp = client.get("/?q=vector+db&engine=deep&filters=api,free&category=coding")

        self.assertEqual(resp.status_code, 200)
        self.assertEqual(len(serper_calls), 1)
        body = resp.get_data(as_text=True)

        state = self._extract_initial_state(body)
        self.assertEqual(state["q"], "vector db")
        self.assertEqual(state["engine"], "deep")
        self.assertTrue(state["explicitEngine"])
        self.assertEqual(state["filters"], ["free", "api"])
        self.assertEqual(state["category"], "Coding")
        self.assertTrue(state["hasHydratedResults"])

        self.assertIn('id="engineInput" value="deep"', body)
        self.assertIn('id="filtersInput" value="free,api"', body)
        self.assertIn('id="categoryInput" value="Coding"', body)
        self.assertIn('<div class="h-user-prompt__bubble">vector db</div>', body)
        self.assertIn('></textarea>', body)
        self.assertNotIn('>vector db</textarea>', body)
        self.assertIn("Qdrant and Weaviate are solid vector databases.", body)
        self.assertNotIn("h-error-banner", body)

    def test_get_empty_q_prefills_controls_without_api_calls(self):
        client = main.app.test_client()
        with patch("main.requests.post", side_effect=AssertionError("Must not call external APIs when q is empty")):
            resp = client.get("/?engine=deep&filters=opensource,free&category=research")

        self.assertEqual(resp.status_code, 200)
        body = resp.get_data(as_text=True)
        state = self._extract_initial_state(body)
        self.assertEqual(state["q"], "")
        self.assertEqual(state["engine"], "deep")
        self.assertTrue(state["explicitEngine"])
        self.assertEqual(state["filters"], ["free", "opensource"])
        self.assertEqual(state["category"], "Research")
        self.assertFalse(state["hasHydratedResults"])
        self.assertIn("h-landing", body)
        self.assertIn('id="engineInput" value="deep"', body)
        self.assertIn('id="filtersInput" value="free,opensource"', body)
        self.assertIn('id="categoryInput" value="Research"', body)

    def test_get_malformed_and_xss_params_sanitized(self):
        client = main.app.test_client()
        oversized = "a" * 700

        def fake_post(url, headers=None, json=None, timeout=None):
            if "serper.dev" in url:
                return FakeResponse(200, {"organic": []})
            return FakeResponse(200, {"choices": [{"message": {"content": "Unused"}}]})

        with patch("main.requests.post", side_effect=fake_post):
            resp = client.get(
                "/?q=%3Cscript%3Ealert(1)%3C%2Fscript%3E&engine=bogus&filters=free,%3Cimg%20src%3Dx%3E,api&category=%3Cb%3Ehax%3C%2Fb%3E"
            )
        self.assertEqual(resp.status_code, 200)
        body = resp.get_data(as_text=True)
        self.assertNotIn("<script>alert(1)</script>", body)
        self.assertNotIn("<img src=x>", body)
        self.assertNotIn("<b>hax</b>", body)

        state = self._extract_initial_state(body)
        self.assertEqual(state["engine"], "fast")
        self.assertFalse(state["explicitEngine"])
        self.assertEqual(state["filters"], ["free", "api"])
        self.assertEqual(state["category"], "")

        with patch("main.requests.post", side_effect=fake_post):
            resp_long = client.get(f"/?q={oversized}")
        self.assertEqual(resp_long.status_code, 200)
        long_state = self._extract_initial_state(resp_long.get_data(as_text=True))
        self.assertEqual(len(long_state["q"]), main.MAX_QUERY_LENGTH)

    def test_get_new_1_clears_session_and_redirects(self):
        client = main.app.test_client()
        with patch("main.requests.post", return_value=FakeResponse(200, {"organic": []})):
            first = client.get("/?q=empty+query")
        self.assertEqual(first.status_code, 200)
        with client.session_transaction() as sess:
            sid = sess.get("sid")
        self.assertTrue(bool(sid))
        self.assertIn(sid, main.conversations)

        reset_resp = client.get("/?new=1")
        self.assertEqual(reset_resp.status_code, 302)
        self.assertTrue(reset_resp.headers["Location"].endswith("/"))
        self.assertNotIn(sid, main.conversations)

    def test_broaden_discovery_params_exact_step_down_order(self):
        q = "vector database"
        step1 = main._broaden_discovery_params(q, engine="fast", filters=["api", "free", "opensource"], category="Coding")
        self.assertEqual(step1["removed"], "opensource")
        self.assertEqual(step1["filters"], ["free", "api"])
        self.assertEqual(step1["category"], "Coding")
        self.assertEqual(step1["engine"], "fast")

        step2 = main._broaden_discovery_params(q, engine=step1["engine"], filters=step1["filters"], category=step1["category"])
        self.assertEqual(step2["removed"], "api")
        self.assertEqual(step2["filters"], ["free"])
        self.assertEqual(step2["category"], "Coding")

        step3 = main._broaden_discovery_params(q, engine=step2["engine"], filters=step2["filters"], category=step2["category"])
        self.assertEqual(step3["removed"], "free")
        self.assertEqual(step3["filters"], [])
        self.assertEqual(step3["category"], "Coding")

        step4 = main._broaden_discovery_params(q, engine=step3["engine"], filters=step3["filters"], category=step3["category"])
        self.assertEqual(step4["removed"], "Coding")
        self.assertEqual(step4["category"], "")
        self.assertEqual(step4["engine"], "fast")

        step5 = main._broaden_discovery_params(q, engine=step4["engine"], filters=step4["filters"], category=step4["category"])
        self.assertEqual(step5["removed"], "fast")
        self.assertEqual(step5["engine"], "deep")

        step6 = main._broaden_discovery_params(q, engine=step5["engine"], filters=step5["filters"], category=step5["category"])
        self.assertIsNone(step6)

    def test_ssr_recovery_controls_in_empty_and_error_states(self):
        client = main.app.test_client()

        # Empty state with filters & category renders both Retry and Broaden filters
        with patch("main.requests.post", return_value=FakeResponse(200, {"organic": []})):
            empty_resp = client.get("/?q=obscure+stack&engine=fast&filters=free,opensource&category=Coding")
        self.assertEqual(empty_resp.status_code, 200)
        empty_body = empty_resp.get_data(as_text=True)
        self.assertIn("h-empty", empty_body)
        self.assertIn("h-recovery__btn--retry", empty_body)
        self.assertIn("h-recovery__btn--broaden", empty_body)
        self.assertIn('aria-label="Remove Open Source filter and retry"', empty_body)

        # Deep mode with no filters and no category hides Broaden filters
        with patch("main.requests.post", return_value=FakeResponse(200, {"organic": []})):
            no_broaden_resp = client.get("/?q=obscure+stack&engine=deep")
        no_broaden_body = no_broaden_resp.get_data(as_text=True)
        self.assertIn("h-recovery__btn--retry", no_broaden_body)
        self.assertNotIn("h-recovery__btn--broaden", no_broaden_body)

        # Error state (fast draft model failure) renders Retry + Broaden filters and never leaks keys
        def failing_groq(url, headers=None, json=None, timeout=None):
            if "serper.dev" in url:
                return FakeResponse(200, {"organic": [{"title": "Tool", "link": "https://example.com/", "snippet": "S"}]})
            return FakeResponse(429, {"error": {"message": "Rate limit exceeded"}})

        with patch("main.requests.post", side_effect=failing_groq):
            err_resp = client.get("/?q=rate+limited&engine=fast&category=Coding")
        self.assertEqual(err_resp.status_code, 200)
        err_body = err_resp.get_data(as_text=True)
        self.assertIn("h-error-banner", err_body)
        self.assertIn("h-recovery__btn--retry", err_body)
        self.assertIn("h-recovery__btn--broaden", err_body)
        self.assertIn('aria-label="Clear Coding category and retry"', err_body)
        self.assertNotIn("SERPER_SECRET_P5_999", err_body)
        self.assertNotIn("GROQ_SECRET_P5_999", err_body)


if __name__ == "__main__":
    unittest.main()
