import json
import os
import sqlite3
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

HERAVIA_DIR = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "Heravia"))
if HERAVIA_DIR not in sys.path:
    sys.path.insert(0, HERAVIA_DIR)

os.environ.setdefault("HERAVIA_SKIP_DOTENV", "1")
os.environ.setdefault("HERAVIA_DB_PATH", ":memory:")
import main  # noqa: E402
from storage import SQLiteStorage  # noqa: E402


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


class Phase6PersistenceAndExportTests(unittest.TestCase):
    def setUp(self):
        main.app.config["TESTING"] = True
        self.tmp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.tmp_dir.name, "heravia_phase6.db")
        self.orig_storage = main.storage
        self.storage = SQLiteStorage(db_path=self.db_path, session_ttl_days=14)
        main.set_storage_backend(self.storage)

        with main._cache_lock:
            main.cache.clear()

        self.orig_serper_key = main.SERPER_API_KEY
        self.orig_groq_key = main.GROQ_API_KEY
        self.orig_gemini_key = main.GEMINI_API_KEY
        main.SERPER_API_KEY = "SERPER_SECRET_P6"
        main.GROQ_API_KEY = "GROQ_SECRET_P6"
        main.GEMINI_API_KEY = None

    def tearDown(self):
        self.storage.close()
        main.set_storage_backend(self.orig_storage)
        main.SERPER_API_KEY = self.orig_serper_key
        main.GROQ_API_KEY = self.orig_groq_key
        main.GEMINI_API_KEY = self.orig_gemini_key
        self.tmp_dir.cleanup()

    def test_sqlite_wal_persistence_across_restart_and_ttl_cleanup(self):
        # Verify WAL mode on file-backed DB
        conn = sqlite3.connect(self.db_path)
        journal_mode = conn.execute("PRAGMA journal_mode").fetchone()[0]
        conn.close()
        self.assertEqual(str(journal_mode).lower(), "wal")

        client = main.app.test_client()

        def fake_post(url, headers=None, json=None, timeout=None):
            if "serper.dev" in url:
                return FakeResponse(
                    200,
                    {
                        "organic": [
                            {
                                "title": "Qdrant — Vector Database",
                                "link": "https://qdrant.tech/",
                                "snippet": "Open-source vector search engine with REST API.",
                            }
                        ]
                    },
                )
            return FakeResponse(200, {"choices": [{"message": {"content": "Qdrant fits vector search cleanly."}}]})

        with patch("main.requests.post", side_effect=fake_post):
            sse_resp = client.post(
                "/api/discover",
                json={"question": "vector databases", "engine": "fast", "filters": [], "category": ""},
            )
            events = parse_sse_response(sse_resp.data)

        self.assertEqual(sse_resp.status_code, 200)
        done_payload = dict(events)["done"]
        sid = done_payload.get("sid")
        self.assertTrue(bool(sid))

        # Check HttpOnly anonymous cookie issued ahead of stream
        set_cookies = sse_resp.headers.getlist("Set-Cookie")
        uid_cookies = [c for c in set_cookies if "heravia_uid=" in c]
        self.assertTrue(uid_cookies, f"Expected heravia_uid cookie, got {set_cookies}")
        self.assertIn("HttpOnly", uid_cookies[0])
        self.assertIn("SameSite=Lax", uid_cookies[0])

        # Simulate full server restart by swapping in a fresh SQLiteStorage pointing at the same file
        self.storage.close()
        restarted_storage = SQLiteStorage(db_path=self.db_path, session_ttl_days=14)
        main.set_storage_backend(restarted_storage)
        self.storage = restarted_storage

        turns = restarted_storage.get_conversation_turns(sid)
        self.assertEqual(len(turns), 1)
        self.assertEqual(turns[0]["question"], "vector databases")

        # Test deterministic TTL purge
        restarted_storage.set_conversation_turns("expired-sid", "anon:old", [{"question": "old"}])
        purged = restarted_storage.cleanup_expired_sessions(now=time.time() + (15 * 86400))
        self.assertGreaterEqual(purged, 2)
        self.assertEqual(restarted_storage.get_conversation_turns(sid), [])
        self.assertFalse(restarted_storage.conversation_exists("expired-sid"))

    def test_collections_crud_validation_and_duplicate_idempotency(self):
        client = main.app.test_client()

        # Validation failures
        bad_empty = client.post("/api/collections", json={"name": "   "})
        self.assertEqual(bad_empty.status_code, 400)
        bad_long = client.post("/api/collections", json={"name": "x" * 65})
        self.assertEqual(bad_long.status_code, 400)

        # Create collection
        created = client.post("/api/collections", json={"name": "Coding Stack"})
        self.assertEqual(created.status_code, 201)
        col = created.get_json()["collection"]
        col_id = col["id"]
        self.assertEqual(col["name"], "Coding Stack")

        # Case-insensitive duplicate collection name rejected with 409
        dup_col = client.post("/api/collections", json={"name": "coding stack"})
        self.assertEqual(dup_col.status_code, 409)

        # Rename
        renamed = client.patch(f"/api/collections/{col_id}", json={"name": "Backend AI Stack"})
        self.assertEqual(renamed.status_code, 200)
        self.assertEqual(renamed.get_json()["collection"]["name"], "Backend AI Stack")

        # Reject unsafe URL scheme
        bad_item = client.post(
            f"/api/collections/{col_id}/items",
            json={"url": "javascript:alert(1)", "title": "Bad"},
        )
        self.assertEqual(bad_item.status_code, 400)

        # Add tool and verify canonical URL idempotency (www + utm params + trailing slash -> 1 row)
        add1 = client.post(
            f"/api/collections/{col_id}/items",
            json={
                "url": "https://www.qdrant.tech/?utm_source=heravia",
                "name": "Qdrant",
                "pricing_model": "open-source",
                "open_source": True,
                "has_api": True,
                "best_for": "Low-latency vector search",
                "pros": ["Fast Rust core"],
                "cons": [],
            },
        )
        self.assertEqual(add1.status_code, 200)
        item1_id = add1.get_json()["item"]["id"]

        add2 = client.post(
            f"/api/collections/{col_id}/items",
            json={"url": "https://qdrant.tech", "name": "Qdrant"},
        )
        self.assertEqual(add2.status_code, 200)
        self.assertEqual(add2.get_json()["item"]["id"], item1_id)

        listed = client.get("/api/collections").get_json()["collections"]
        self.assertEqual(len(listed), 1)
        self.assertEqual(listed[0]["item_count"], 1)
        self.assertTrue(listed[0]["items"][0]["open_source"])
        self.assertEqual(listed[0]["items"][0]["best_for"], "Low-latency vector search")

        # Delete item then collection
        del_item = client.delete(f"/api/collections/{col_id}/items/{item1_id}")
        self.assertEqual(del_item.status_code, 200)
        self.assertEqual(client.get("/api/collections").get_json()["collections"][0]["item_count"], 0)

        del_col = client.delete(f"/api/collections/{col_id}")
        self.assertEqual(del_col.status_code, 200)
        self.assertEqual(client.get("/api/collections").get_json()["collections"], [])

    def test_strict_idor_protection_across_users(self):
        client_a = main.app.test_client()
        client_b = main.app.test_client()

        # User A creates collection, item, and discovery session
        col_resp = client_a.post("/api/collections", json={"name": "User A Stack"})
        self.assertEqual(col_resp.status_code, 201)
        col_a_id = col_resp.get_json()["collection"]["id"]

        item_resp = client_a.post(
            f"/api/collections/{col_a_id}/items",
            json={"url": "https://weaviate.io/", "title": "Weaviate"},
        )
        item_a_id = item_resp.get_json()["item"]["id"]

        def fake_post(url, headers=None, json=None, timeout=None):
            if "serper.dev" in url:
                return FakeResponse(200, {"organic": [{"title": "Weaviate", "link": "https://weaviate.io/", "snippet": "DB"}]})
            return FakeResponse(200, {"choices": [{"message": {"content": "Private User A summary."}}]})

        with patch("main.requests.post", side_effect=fake_post):
            sse_a = client_a.post("/api/discover", json={"question": "secret architecture", "engine": "fast"})
            sid_a = dict(parse_sse_response(sse_a.data))["done"]["sid"]

        # User B gets an independent anonymous cookie and MUST NOT read/mutate/export User A resources
        self.assertEqual(client_b.get("/api/collections").get_json()["collections"], [])
        self.assertEqual(client_b.patch(f"/api/collections/{col_a_id}", json={"name": "Stolen"}).status_code, 404)
        self.assertEqual(client_b.delete(f"/api/collections/{col_a_id}").status_code, 404)
        self.assertEqual(
            client_b.post(f"/api/collections/{col_a_id}/items", json={"url": "https://example.com/", "title": "X"}).status_code,
            404,
        )
        self.assertEqual(client_b.delete(f"/api/collections/{col_a_id}/items/{item_a_id}").status_code, 404)
        self.assertEqual(client_b.get(f"/api/export/{col_a_id}?format=json").status_code, 404)
        self.assertEqual(client_b.get(f"/api/export/{sid_a}?type=session&format=md").status_code, 404)

        # Verify User A resources are completely intact
        cols_a = client_a.get("/api/collections").get_json()["collections"]
        self.assertEqual(len(cols_a), 1)
        self.assertEqual(cols_a[0]["name"], "User A Stack")
        self.assertEqual(cols_a[0]["item_count"], 1)

    def test_idempotent_legacy_bookmark_migration(self):
        client = main.app.test_client()
        legacy = [
            {"url": "https://www.weaviate.io/?utm_source=old", "title": "Weaviate"},
            {"url": "https://qdrant.tech/", "title": "Qdrant"},
            {"url": "javascript:alert(1)", "title": "Invalid"},
            {"url": "", "title": "Empty"},
        ]

        first = client.post("/api/collections/migrate-bookmarks", json={"items": legacy})
        self.assertEqual(first.status_code, 200)
        p1 = first.get_json()
        self.assertEqual(p1["collection"]["name"], "Saved Tools")
        self.assertEqual(p1["imported_count"], 2)
        self.assertEqual(p1["collection"]["item_count"], 2)

        # Second call with canonically matching URL must create zero duplicates
        second = client.post(
            "/api/collections/migrate-bookmarks",
            json={"items": [{"url": "https://weaviate.io", "title": "Weaviate"}]},
        )
        self.assertEqual(second.status_code, 200)
        p2 = second.get_json()
        self.assertEqual(p2["imported_count"], 0)
        self.assertEqual(p2["collection"]["item_count"], 2)

    def test_export_session_and_collection_md_and_json(self):
        client = main.app.test_client()

        col_resp = client.post("/api/collections", json={"name": 'ML / Stack\r\n"Test"'})
        col_id = col_resp.get_json()["collection"]["id"]
        client.post(
            f"/api/collections/{col_id}/items",
            json={
                "url": "https://example.com/tool(v1)?a=1",
                "name": "[Injected](Link)\nTool",
                "pricing_model": "freemium",
                "open_source": False,
                "has_api": True,
                "best_for": "Testing [md] escape & `code`",
                "pros": ["Fast (v2)"],
                "cons": ["Paid *tier*"],
            },
        )

        # Collection Markdown export
        col_md = client.get(f"/api/export/{col_id}?type=collection&format=md")
        self.assertEqual(col_md.status_code, 200)
        self.assertIn("text/markdown", col_md.content_type)
        disp = col_md.headers.get("Content-Disposition", "")
        self.assertIn("attachment; filename=", disp)
        self.assertNotIn("\r", disp)
        self.assertNotIn("\n", disp)
        self.assertTrue(disp.endswith('.md"'))

        md_text = col_md.get_data(as_text=True)
        self.assertIn("\\[Injected\\]\\(Link\\) Tool", md_text)
        self.assertIn("https://example.com/tool%28v1%29?a=1", md_text)
        self.assertNotIn("SERPER_SECRET_P6", md_text)

        # Collection JSON export
        col_json = client.get(f"/api/export/{col_id}?format=json")
        self.assertEqual(col_json.status_code, 200)
        self.assertIn("application/json", col_json.content_type)
        parsed_col = json.loads(col_json.get_data(as_text=True))
        self.assertEqual(parsed_col["type"], "collection")
        self.assertEqual(parsed_col["item_count"], 1)

        # Session export (MD & JSON)
        def fake_post(url, headers=None, json=None, timeout=None):
            if "serper.dev" in url:
                return FakeResponse(200, {"organic": [{"title": "Qdrant", "link": "https://qdrant.tech/", "snippet": "Vector engine"}]})
            return FakeResponse(200, {"choices": [{"message": {"content": "Qdrant recommendation [demo](x)."}}]})

        with patch("main.requests.post", side_effect=fake_post):
            sse_resp = client.post("/api/discover", json={"question": "best vector db", "engine": "fast"})
            sid = dict(parse_sse_response(sse_resp.data))["done"]["sid"]

        sess_md = client.get(f"/api/export/{sid}?type=session&format=md")
        self.assertEqual(sess_md.status_code, 200)
        sess_md_text = sess_md.get_data(as_text=True)
        self.assertIn("best vector db", sess_md_text)
        self.assertIn("https://qdrant.tech/", sess_md_text)
        self.assertNotIn("GROQ_SECRET_P6", sess_md_text)

        sess_json = client.get(f"/api/export/{sid}?format=json")
        self.assertEqual(sess_json.status_code, 200)
        parsed_sess = json.loads(sess_json.get_data(as_text=True))
        self.assertEqual(parsed_sess["type"], "session")
        self.assertEqual(parsed_sess["turn_count"], 1)

        # Invalid parameters rejected cleanly
        self.assertEqual(client.get(f"/api/export/{col_id}?format=xml").status_code, 400)
        self.assertEqual(client.get(f"/api/export/{col_id}?type=invalid&format=json").status_code, 400)
        self.assertEqual(client.get("/api/export/nonexistent-id-12345?format=json").status_code, 404)


if __name__ == "__main__":
    unittest.main()
