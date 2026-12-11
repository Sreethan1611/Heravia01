"""Swappable persistence backend and stdlib SQLite implementation for Heravia.

Stdlib `sqlite3` is used intentionally to keep dependencies minimal while providing
WAL concurrency, foreign keys, parameterized queries, and easy drop-in replacement
with Postgres/Supabase via `StorageBackend`.
"""

from contextlib import contextmanager
import json
import os
import re
import sqlite3
import threading
import time
from typing import Any, Callable, Dict, List, Optional, Protocol, runtime_checkable
from urllib.parse import parse_qsl, urlencode, urlparse, urlunparse
import uuid

DEFAULT_COLLECTION_NAME = "Saved Tools"
DEFAULT_SESSION_TTL_DAYS = 14
MAX_COLLECTION_NAME_LEN = 60
MAX_ITEM_TITLE_LEN = 160
MAX_ITEM_TEXT_LEN = 400
MAX_TOOL_BULLETS = 3
_CLEANUP_THROTTLE_SECONDS = 300.0
_TRACKING_PARAMS = {"fbclid", "gclid", "mc_cid", "mc_eid", "ref"}


class StorageValidationError(ValueError):
    """Raised when user-supplied storage input fails validation rules."""


class StorageConflictError(ValueError):
    """Raised when an operation violates uniqueness or ownership constraints."""


def is_safe_http_url(url: Any) -> bool:
    """Return True only for well-formed http:// or https:// URLs."""
    if not isinstance(url, str):
        return False
    cleaned = url.strip()
    if not cleaned:
        return False
    try:
        parsed = urlparse(cleaned)
        return parsed.scheme.lower() in ("http", "https") and bool(parsed.netloc)
    except Exception:
        return False


def canonicalize_tool_url(url: Any) -> str:
    """Normalize an HTTP(S) URL for idempotent deduplication across bookmarks."""
    if not is_safe_http_url(url):
        return ""
    cleaned = str(url).strip()
    try:
        parsed = urlparse(cleaned)
        scheme = parsed.scheme.lower()
        host = parsed.netloc.lower()
        if host.startswith("www."):
            host = host[4:]
        path = parsed.path.rstrip("/")
        filtered_params = [
            (k, v)
            for k, v in parse_qsl(parsed.query, keep_blank_values=False)
            if not k.lower().startswith("utm_") and k.lower() not in _TRACKING_PARAMS
        ]
        filtered_params.sort()
        query = urlencode(filtered_params, doseq=True)
        return urlunparse((scheme, host, path, "", query, ""))
    except Exception:
        return ""


def _sanitize_text(raw: Any, max_len: int) -> str:
    if not isinstance(raw, str):
        return ""
    cleaned = re.sub(r"[\x00-\x1f\x7f]", " ", raw).strip()
    cleaned = re.sub(r"\s+", " ", cleaned)
    return cleaned[:max_len].strip()


def _extract_domain(url: str) -> str:
    try:
        host = urlparse(url).netloc.lower()
        return host[4:] if host.startswith("www.") else host
    except Exception:
        return ""


def _normalize_optional_bool(val: Any) -> Optional[int]:
    if isinstance(val, bool):
        return 1 if val else 0
    if val in (0, 1):
        return int(val)
    return None


def _normalize_bullets(raw: Any) -> List[str]:
    if not isinstance(raw, list):
        return []
    out: List[str] = []
    for entry in raw:
        clean = _sanitize_text(entry, 180)
        if clean and clean not in out:
            out.append(clean)
        if len(out) >= MAX_TOOL_BULLETS:
            break
    return out


def _normalize_item_payload(
    raw_item: Any,
    url_normalizer: Callable[[Any], str] = canonicalize_tool_url,
) -> Dict[str, Any]:
    if not isinstance(raw_item, dict):
        raise StorageValidationError("Tool item must be a JSON object.")

    raw_url = raw_item.get("url")
    if not is_safe_http_url(raw_url):
        raise StorageValidationError("Tool 'url' must be a valid http:// or https:// URL.")
    safe_url = str(raw_url).strip()
    canonical_url = url_normalizer(safe_url) or safe_url

    domain = _sanitize_text(raw_item.get("domain"), 120) or _extract_domain(safe_url)
    name = _sanitize_text(raw_item.get("name"), MAX_ITEM_TITLE_LEN)
    title = _sanitize_text(raw_item.get("title"), MAX_ITEM_TITLE_LEN)
    display_title = title or name or domain or safe_url
    display_name = name or display_title

    pricing_model_raw = str(raw_item.get("pricing_model") or "unknown").strip().lower()
    if pricing_model_raw not in ("free", "freemium", "paid", "open-source", "unknown"):
        pricing_model_raw = "unknown"

    pricing = _sanitize_text(raw_item.get("pricing"), 120)
    tagline = _sanitize_text(raw_item.get("tagline"), MAX_ITEM_TEXT_LEN)
    best_for = _sanitize_text(raw_item.get("best_for"), MAX_ITEM_TEXT_LEN)
    open_source = _normalize_optional_bool(raw_item.get("open_source"))
    has_api = _normalize_optional_bool(raw_item.get("has_api"))
    pros = _normalize_bullets(raw_item.get("pros"))
    cons = _normalize_bullets(raw_item.get("cons"))

    saved_at = raw_item.get("savedAt") or raw_item.get("saved_at")
    extra_meta: Dict[str, Any] = {}
    if isinstance(saved_at, (int, float)) and saved_at > 0:
        extra_meta["saved_at"] = saved_at

    return {
        "canonical_url": canonical_url,
        "url": safe_url,
        "title": display_title,
        "name": display_name,
        "domain": domain,
        "tagline": tagline,
        "pricing": pricing,
        "pricing_model": pricing_model_raw,
        "open_source": open_source,
        "has_api": has_api,
        "best_for": best_for,
        "pros": pros,
        "cons": cons,
        "metadata_json": json.dumps(extra_meta, separators=(",", ":")),
    }


def _row_to_item_dict(row: sqlite3.Row) -> Dict[str, Any]:
    try:
        pros = json.loads(row["pros_json"]) if row["pros_json"] else []
    except (ValueError, TypeError):
        pros = []
    try:
        cons = json.loads(row["cons_json"]) if row["cons_json"] else []
    except (ValueError, TypeError):
        cons = []
    open_source = None if row["open_source"] is None else bool(row["open_source"])
    has_api = None if row["has_api"] is None else bool(row["has_api"])
    return {
        "id": row["id"],
        "collection_id": row["collection_id"],
        "canonical_url": row["canonical_url"],
        "url": row["url"],
        "title": row["title"],
        "name": row["name"],
        "domain": row["domain"],
        "tagline": row["tagline"],
        "pricing": row["pricing"],
        "pricing_model": row["pricing_model"] or "unknown",
        "open_source": open_source,
        "has_api": has_api,
        "best_for": row["best_for"],
        "pros": pros if isinstance(pros, list) else [],
        "cons": cons if isinstance(cons, list) else [],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


@runtime_checkable
class StorageBackend(Protocol):
    """Protocol implemented by pluggable Heravia persistence backends (SQLite, Postgres, etc.)."""

    def get_conversation_turns(self, sid: str, owner_id: Optional[str] = None) -> List[Dict[str, Any]]: ...

    def get_owned_conversation_turns(self, sid: str, owner_id: str) -> Optional[List[Dict[str, Any]]]: ...

    def set_conversation_turns(self, sid: str, owner_id: str, turns: List[Dict[str, Any]]) -> None: ...

    def append_conversation_turn(
        self,
        sid: str,
        owner_id: str,
        turn: Dict[str, Any],
        max_turns: int = 20,
    ) -> List[Dict[str, Any]]: ...

    def delete_conversation(self, sid: str, owner_id: Optional[str] = None) -> bool: ...

    def conversation_exists(self, sid: str) -> bool: ...

    def list_conversation_ids(self) -> List[str]: ...

    def clear_all_conversations(self) -> None: ...

    def cleanup_expired_sessions(self, now: Optional[float] = None) -> int: ...

    def list_collections(self, owner_id: str) -> List[Dict[str, Any]]: ...

    def get_collection(self, collection_id: str, owner_id: str) -> Optional[Dict[str, Any]]: ...

    def create_collection(self, owner_id: str, name: str) -> Dict[str, Any]: ...

    def rename_collection(self, collection_id: str, owner_id: str, name: str) -> Optional[Dict[str, Any]]: ...

    def delete_collection(self, collection_id: str, owner_id: str) -> bool: ...

    def add_collection_item(
        self, collection_id: str, owner_id: str, item: Dict[str, Any]
    ) -> Optional[Dict[str, Any]]: ...

    def remove_collection_item(self, collection_id: str, owner_id: str, item_id: str) -> bool: ...

    def migrate_legacy_bookmarks(
        self,
        owner_id: str,
        items: List[Dict[str, Any]],
        default_name: str = DEFAULT_COLLECTION_NAME,
    ) -> Dict[str, Any]: ...

    def close(self) -> None: ...


class SQLiteStorage:
    """Thread-safe SQLite implementation of StorageBackend with WAL mode and TTL cleanup."""

    def __init__(
        self,
        db_path: Optional[str] = None,
        session_ttl_days: Optional[int] = None,
        url_normalizer: Optional[Callable[[Any], str]] = None,
    ) -> None:
        base_dir = os.path.dirname(os.path.abspath(__file__))
        default_path = os.path.join(base_dir, "data", "heravia.db")
        chosen_path = db_path if db_path is not None else os.environ.get("HERAVIA_DB_PATH", default_path)
        self.db_path = str(chosen_path).strip() or default_path
        self._is_memory = self.db_path == ":memory:"

        if session_ttl_days is None:
            raw_ttl = os.environ.get("HERAVIA_SESSION_TTL_DAYS", str(DEFAULT_SESSION_TTL_DAYS))
            try:
                parsed_ttl = int(raw_ttl)
            except (TypeError, ValueError):
                parsed_ttl = DEFAULT_SESSION_TTL_DAYS
        else:
            parsed_ttl = int(session_ttl_days)
        self.session_ttl_days = parsed_ttl if parsed_ttl > 0 else DEFAULT_SESSION_TTL_DAYS
        self.session_ttl_seconds = float(self.session_ttl_days * 86400)
        self._url_normalizer = url_normalizer or canonicalize_tool_url

        if not self._is_memory and not self.db_path.startswith("file:"):
            parent = os.path.dirname(os.path.abspath(self.db_path))
            if parent:
                os.makedirs(parent, exist_ok=True)

        self._lock = threading.Lock()
        self._mem_conn: Optional[sqlite3.Connection] = None
        self._last_cleanup_at = 0.0

        self._init_schema()
        self.cleanup_expired_sessions()

    @contextmanager
    def _connect(self):
        if self._is_memory:
            with self._lock:
                if self._mem_conn is None:
                    self._mem_conn = sqlite3.connect(":memory:", check_same_thread=False)
                    self._mem_conn.row_factory = sqlite3.Row
                    self._mem_conn.execute("PRAGMA foreign_keys = ON")
                try:
                    yield self._mem_conn
                    self._mem_conn.commit()
                except Exception:
                    self._mem_conn.rollback()
                    raise
            return

        # Open a dedicated short-lived connection per operation so concurrent SSE/threads never share sqlite connections.
        conn = sqlite3.connect(self.db_path, timeout=10.0)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA foreign_keys = ON")
            conn.execute("PRAGMA busy_timeout = 5000")
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._connect() as conn:
            if not self._is_memory:
                conn.execute("PRAGMA journal_mode = WAL")
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS conversation_sessions (
                    sid TEXT PRIMARY KEY,
                    owner_id TEXT NOT NULL,
                    turns_json TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL,
                    expires_at REAL NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_conv_expires
                    ON conversation_sessions(expires_at);
                CREATE INDEX IF NOT EXISTS idx_conv_owner
                    ON conversation_sessions(owner_id);

                CREATE TABLE IF NOT EXISTS collections (
                    id TEXT PRIMARY KEY,
                    owner_id TEXT NOT NULL,
                    name TEXT NOT NULL,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL,
                    UNIQUE(owner_id, name COLLATE NOCASE)
                );
                CREATE INDEX IF NOT EXISTS idx_collections_owner
                    ON collections(owner_id, updated_at DESC);

                CREATE TABLE IF NOT EXISTS collection_items (
                    id TEXT PRIMARY KEY,
                    collection_id TEXT NOT NULL,
                    canonical_url TEXT NOT NULL,
                    url TEXT NOT NULL,
                    title TEXT NOT NULL,
                    name TEXT NOT NULL,
                    domain TEXT NOT NULL DEFAULT '',
                    tagline TEXT NOT NULL DEFAULT '',
                    pricing TEXT NOT NULL DEFAULT '',
                    pricing_model TEXT NOT NULL DEFAULT 'unknown',
                    open_source INTEGER,
                    has_api INTEGER,
                    best_for TEXT NOT NULL DEFAULT '',
                    pros_json TEXT NOT NULL DEFAULT '[]',
                    cons_json TEXT NOT NULL DEFAULT '[]',
                    metadata_json TEXT NOT NULL DEFAULT '{}',
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL,
                    FOREIGN KEY (collection_id) REFERENCES collections(id) ON DELETE CASCADE,
                    UNIQUE(collection_id, canonical_url)
                );
                CREATE INDEX IF NOT EXISTS idx_items_collection
                    ON collection_items(collection_id, updated_at DESC);
                """
            )

    def _maybe_cleanup_expired(self, now: Optional[float] = None) -> None:
        ts = time.time() if now is None else float(now)
        if (ts - self._last_cleanup_at) < _CLEANUP_THROTTLE_SECONDS:
            return
        self.cleanup_expired_sessions(now=ts)

    def cleanup_expired_sessions(self, now: Optional[float] = None) -> int:
        ts = time.time() if now is None else float(now)
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM conversation_sessions WHERE expires_at <= ?", (ts,))
            self._last_cleanup_at = ts
            return cur.rowcount

    def get_conversation_turns(self, sid: str, owner_id: Optional[str] = None) -> List[Dict[str, Any]]:
        if not sid:
            return []
        now = time.time()
        with self._connect() as conn:
            row = conn.execute(
                "SELECT owner_id, turns_json, expires_at FROM conversation_sessions WHERE sid = ?",
                (sid,),
            ).fetchone()
            if not row or float(row["expires_at"]) <= now:
                return []
            row_owner = row["owner_id"] or ""
            # Enforce strict owner separation whenever both session row and caller carry an identity
            if owner_id is not None and row_owner and row_owner != owner_id:
                return []
            try:
                parsed = json.loads(row["turns_json"])
                return parsed if isinstance(parsed, list) else []
            except (ValueError, TypeError):
                return []

    def get_owned_conversation_turns(self, sid: str, owner_id: str) -> Optional[List[Dict[str, Any]]]:
        """Strict IDOR-safe conversation read requiring a non-empty matching owner_id."""
        if not sid or not owner_id:
            return None
        now = time.time()
        with self._connect() as conn:
            row = conn.execute(
                "SELECT turns_json FROM conversation_sessions WHERE sid = ? AND owner_id = ? AND expires_at > ?",
                (sid, owner_id, now),
            ).fetchone()
            if not row:
                return None
            try:
                parsed = json.loads(row["turns_json"])
                return parsed if isinstance(parsed, list) else []
            except (ValueError, TypeError):
                return None

    def set_conversation_turns(self, sid: str, owner_id: str, turns: List[Dict[str, Any]]) -> None:
        if not sid:
            return
        now = time.time()
        expires_at = now + self.session_ttl_seconds
        safe_turns = list(turns) if isinstance(turns, list) else []
        payload = json.dumps(safe_turns, ensure_ascii=False, separators=(",", ":"))
        clean_owner = str(owner_id or "")
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO conversation_sessions (sid, owner_id, turns_json, created_at, updated_at, expires_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(sid) DO UPDATE SET
                    owner_id = CASE
                        WHEN conversation_sessions.owner_id = '' THEN excluded.owner_id
                        WHEN excluded.owner_id != '' THEN excluded.owner_id
                        ELSE conversation_sessions.owner_id
                    END,
                    turns_json = excluded.turns_json,
                    updated_at = excluded.updated_at,
                    expires_at = excluded.expires_at
                """,
                (sid, clean_owner, payload, now, now, expires_at),
            )
        self._maybe_cleanup_expired(now)

    def append_conversation_turn(
        self,
        sid: str,
        owner_id: str,
        turn: Dict[str, Any],
        max_turns: int = 20,
    ) -> List[Dict[str, Any]]:
        if not sid or not isinstance(turn, dict):
            return []
        now = time.time()
        expires_at = now + self.session_ttl_seconds
        clean_owner = str(owner_id or "")
        with self._connect() as conn:
            row = conn.execute(
                "SELECT owner_id, turns_json, created_at, expires_at FROM conversation_sessions WHERE sid = ?",
                (sid,),
            ).fetchone()
            existing_turns: List[Dict[str, Any]] = []
            created_at = now
            target_owner = clean_owner
            if row and float(row["expires_at"]) > now:
                row_owner = row["owner_id"] or ""
                if row_owner and clean_owner and row_owner != clean_owner:
                    raise StorageConflictError("Conversation ownership mismatch.")
                target_owner = row_owner or clean_owner
                created_at = float(row["created_at"])
                try:
                    decoded = json.loads(row["turns_json"])
                    if isinstance(decoded, list):
                        existing_turns = decoded
                except (ValueError, TypeError):
                    existing_turns = []

            if existing_turns:
                last = existing_turns[-1]
                if (
                    last.get("question") == turn.get("question")
                    and last.get("filters") == turn.get("filters")
                    and last.get("category") == turn.get("category")
                    and last.get("engine") == turn.get("engine")
                ):
                    return existing_turns

            existing_turns.append(turn)
            bounded = existing_turns[-max_turns:] if max_turns > 0 else existing_turns
            payload = json.dumps(bounded, ensure_ascii=False, separators=(",", ":"))
            conn.execute(
                """
                INSERT INTO conversation_sessions (sid, owner_id, turns_json, created_at, updated_at, expires_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(sid) DO UPDATE SET
                    owner_id = CASE
                        WHEN conversation_sessions.owner_id = '' THEN excluded.owner_id
                        ELSE conversation_sessions.owner_id
                    END,
                    turns_json = excluded.turns_json,
                    updated_at = excluded.updated_at,
                    expires_at = excluded.expires_at
                """,
                (sid, target_owner, payload, created_at, now, expires_at),
            )
        self._maybe_cleanup_expired(now)
        return bounded

    def delete_conversation(self, sid: str, owner_id: Optional[str] = None) -> bool:
        if not sid:
            return False
        with self._connect() as conn:
            if owner_id is not None:
                cur = conn.execute(
                    "DELETE FROM conversation_sessions WHERE sid = ? AND (owner_id = ? OR owner_id = '')",
                    (sid, owner_id),
                )
            else:
                cur = conn.execute("DELETE FROM conversation_sessions WHERE sid = ?", (sid,))
            return cur.rowcount > 0

    def conversation_exists(self, sid: str) -> bool:
        if not sid:
            return False
        now = time.time()
        with self._connect() as conn:
            row = conn.execute(
                "SELECT 1 FROM conversation_sessions WHERE sid = ? AND expires_at > ?",
                (sid, now),
            ).fetchone()
            return row is not None

    def list_conversation_ids(self) -> List[str]:
        now = time.time()
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT sid FROM conversation_sessions WHERE expires_at > ?",
                (now,),
            ).fetchall()
            return [r["sid"] for r in rows]

    def clear_all_conversations(self) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM conversation_sessions")

    def _validate_collection_name(self, raw_name: Any) -> str:
        if not isinstance(raw_name, str):
            raise StorageValidationError("Collection name must be a string.")
        cleaned = re.sub(r"[\x00-\x1f\x7f]", " ", raw_name).strip()
        cleaned = re.sub(r"\s+", " ", cleaned)
        if not cleaned:
            raise StorageValidationError("Collection name must not be empty.")
        if len(cleaned) > MAX_COLLECTION_NAME_LEN:
            raise StorageValidationError(
                f"Collection name must not exceed {MAX_COLLECTION_NAME_LEN} characters."
            )
        return cleaned

    def list_collections(self, owner_id: str) -> List[Dict[str, Any]]:
        if not owner_id:
            return []
        with self._connect() as conn:
            col_rows = conn.execute(
                """
                SELECT id, owner_id, name, created_at, updated_at
                FROM collections
                WHERE owner_id = ?
                ORDER BY updated_at DESC, created_at DESC
                """,
                (owner_id,),
            ).fetchall()
            if not col_rows:
                return []

            col_ids = [r["id"] for r in col_rows]
            placeholders = ",".join("?" for _ in col_ids)
            item_rows = conn.execute(
                f"""
                SELECT id, collection_id, canonical_url, url, title, name, domain,
                       tagline, pricing, pricing_model, open_source, has_api,
                       best_for, pros_json, cons_json, created_at, updated_at
                FROM collection_items
                WHERE collection_id IN ({placeholders})
                ORDER BY updated_at DESC, created_at DESC
                """,
                tuple(col_ids),
            ).fetchall()

            items_by_col: Dict[str, List[Dict[str, Any]]] = {cid: [] for cid in col_ids}
            for item_row in item_rows:
                items_by_col[item_row["collection_id"]].append(_row_to_item_dict(item_row))

            out: List[Dict[str, Any]] = []
            for row in col_rows:
                col_items = items_by_col.get(row["id"], [])
                out.append(
                    {
                        "id": row["id"],
                        "name": row["name"],
                        "created_at": row["created_at"],
                        "updated_at": row["updated_at"],
                        "item_count": len(col_items),
                        "items": col_items,
                    }
                )
            return out

    def get_collection(self, collection_id: str, owner_id: str) -> Optional[Dict[str, Any]]:
        if not collection_id or not owner_id:
            return None
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT id, owner_id, name, created_at, updated_at
                FROM collections
                WHERE id = ? AND owner_id = ?
                """,
                (collection_id, owner_id),
            ).fetchone()
            if not row:
                return None
            item_rows = conn.execute(
                """
                SELECT id, collection_id, canonical_url, url, title, name, domain,
                       tagline, pricing, pricing_model, open_source, has_api,
                       best_for, pros_json, cons_json, created_at, updated_at
                FROM collection_items
                WHERE collection_id = ?
                ORDER BY updated_at DESC, created_at DESC
                """,
                (collection_id,),
            ).fetchall()
            items = [_row_to_item_dict(r) for r in item_rows]
            return {
                "id": row["id"],
                "name": row["name"],
                "created_at": row["created_at"],
                "updated_at": row["updated_at"],
                "item_count": len(items),
                "items": items,
            }

    def create_collection(self, owner_id: str, name: str) -> Dict[str, Any]:
        if not owner_id:
            raise StorageValidationError("Owner identity is required.")
        clean_name = self._validate_collection_name(name)
        now = time.time()
        col_id = uuid.uuid4().hex
        with self._connect() as conn:
            try:
                conn.execute(
                    """
                    INSERT INTO collections (id, owner_id, name, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (col_id, owner_id, clean_name, now, now),
                )
            except sqlite3.IntegrityError as exc:
                raise StorageConflictError("A collection with that name already exists.") from exc
        return {
            "id": col_id,
            "name": clean_name,
            "created_at": now,
            "updated_at": now,
            "item_count": 0,
            "items": [],
        }

    def rename_collection(self, collection_id: str, owner_id: str, name: str) -> Optional[Dict[str, Any]]:
        if not collection_id or not owner_id:
            return None
        clean_name = self._validate_collection_name(name)
        now = time.time()
        with self._connect() as conn:
            try:
                cur = conn.execute(
                    """
                    UPDATE collections
                    SET name = ?, updated_at = ?
                    WHERE id = ? AND owner_id = ?
                    """,
                    (clean_name, now, collection_id, owner_id),
                )
            except sqlite3.IntegrityError as exc:
                raise StorageConflictError("A collection with that name already exists.") from exc
            if cur.rowcount == 0:
                return None
        return self.get_collection(collection_id, owner_id)

    def delete_collection(self, collection_id: str, owner_id: str) -> bool:
        if not collection_id or not owner_id:
            return False
        with self._connect() as conn:
            cur = conn.execute(
                "DELETE FROM collections WHERE id = ? AND owner_id = ?",
                (collection_id, owner_id),
            )
            return cur.rowcount > 0

    def _upsert_item_with_conn(
        self, conn: sqlite3.Connection, collection_id: str, norm_item: Dict[str, Any], now: float
    ) -> str:
        item_id = uuid.uuid4().hex
        pros_json = json.dumps(norm_item["pros"], ensure_ascii=False, separators=(",", ":"))
        cons_json = json.dumps(norm_item["cons"], ensure_ascii=False, separators=(",", ":"))
        conn.execute(
            """
            INSERT INTO collection_items (
                id, collection_id, canonical_url, url, title, name, domain,
                tagline, pricing, pricing_model, open_source, has_api,
                best_for, pros_json, cons_json, metadata_json, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ON CONFLICT(collection_id, canonical_url) DO UPDATE SET
                url = excluded.url,
                title = COALESCE(NULLIF(excluded.title, ''), collection_items.title),
                name = COALESCE(NULLIF(excluded.name, ''), collection_items.name),
                domain = COALESCE(NULLIF(excluded.domain, ''), collection_items.domain),
                tagline = CASE WHEN excluded.tagline != '' THEN excluded.tagline ELSE collection_items.tagline END,
                pricing = CASE WHEN excluded.pricing != '' THEN excluded.pricing ELSE collection_items.pricing END,
                pricing_model = CASE
                    WHEN excluded.pricing_model != 'unknown' THEN excluded.pricing_model
                    ELSE collection_items.pricing_model
                END,
                open_source = COALESCE(excluded.open_source, collection_items.open_source),
                has_api = COALESCE(excluded.has_api, collection_items.has_api),
                best_for = CASE WHEN excluded.best_for != '' THEN excluded.best_for ELSE collection_items.best_for END,
                pros_json = CASE WHEN excluded.pros_json != '[]' THEN excluded.pros_json ELSE collection_items.pros_json END,
                cons_json = CASE WHEN excluded.cons_json != '[]' THEN excluded.cons_json ELSE collection_items.cons_json END,
                metadata_json = excluded.metadata_json,
                updated_at = excluded.updated_at
            """,
            (
                item_id,
                collection_id,
                norm_item["canonical_url"],
                norm_item["url"],
                norm_item["title"],
                norm_item["name"],
                norm_item["domain"],
                norm_item["tagline"],
                norm_item["pricing"],
                norm_item["pricing_model"],
                norm_item["open_source"],
                norm_item["has_api"],
                norm_item["best_for"],
                pros_json,
                cons_json,
                norm_item["metadata_json"],
                now,
                now,
            ),
        )
        row = conn.execute(
            "SELECT id FROM collection_items WHERE collection_id = ? AND canonical_url = ?",
            (collection_id, norm_item["canonical_url"]),
        ).fetchone()
        return row["id"] if row else item_id

    def add_collection_item(
        self, collection_id: str, owner_id: str, item: Dict[str, Any]
    ) -> Optional[Dict[str, Any]]:
        if not collection_id or not owner_id:
            return None
        norm_item = _normalize_item_payload(item, url_normalizer=self._url_normalizer)
        now = time.time()
        with self._connect() as conn:
            col = conn.execute(
                "SELECT id FROM collections WHERE id = ? AND owner_id = ?",
                (collection_id, owner_id),
            ).fetchone()
            if not col:
                return None
            actual_id = self._upsert_item_with_conn(conn, collection_id, norm_item, now)
            conn.execute(
                "UPDATE collections SET updated_at = ? WHERE id = ? AND owner_id = ?",
                (now, collection_id, owner_id),
            )
            saved_row = conn.execute(
                """
                SELECT id, collection_id, canonical_url, url, title, name, domain,
                       tagline, pricing, pricing_model, open_source, has_api,
                       best_for, pros_json, cons_json, created_at, updated_at
                FROM collection_items
                WHERE id = ?
                """,
                (actual_id,),
            ).fetchone()
            return _row_to_item_dict(saved_row) if saved_row else None

    def remove_collection_item(self, collection_id: str, owner_id: str, item_id: str) -> bool:
        if not collection_id or not owner_id or not item_id:
            return False
        now = time.time()
        with self._connect() as conn:
            cur = conn.execute(
                """
                DELETE FROM collection_items
                WHERE id = ? AND collection_id IN (
                    SELECT id FROM collections WHERE id = ? AND owner_id = ?
                )
                """,
                (item_id, collection_id, owner_id),
            )
            if cur.rowcount > 0:
                conn.execute(
                    "UPDATE collections SET updated_at = ? WHERE id = ? AND owner_id = ?",
                    (now, collection_id, owner_id),
                )
                return True
            return False

    def migrate_legacy_bookmarks(
        self,
        owner_id: str,
        items: List[Dict[str, Any]],
        default_name: str = DEFAULT_COLLECTION_NAME,
    ) -> Dict[str, Any]:
        if not owner_id:
            raise StorageValidationError("Owner identity is required.")
        if not isinstance(items, list):
            raise StorageValidationError("Parameter 'items' must be a list.")

        clean_name = self._validate_collection_name(default_name or DEFAULT_COLLECTION_NAME)
        now = time.time()
        processed = 0
        seen_urls = set()

        with self._connect() as conn:
            existing_col = conn.execute(
                "SELECT id FROM collections WHERE owner_id = ? AND lower(name) = lower(?)",
                (owner_id, clean_name),
            ).fetchone()
            if existing_col:
                col_id = existing_col["id"]
            else:
                col_id = uuid.uuid4().hex
                conn.execute(
                    """
                    INSERT INTO collections (id, owner_id, name, created_at, updated_at)
                    VALUES (?, ?, ?, ?, ?)
                    """,
                    (col_id, owner_id, clean_name, now, now),
                )

            existing_count_row = conn.execute(
                "SELECT COUNT(*) AS cnt FROM collection_items WHERE collection_id = ?",
                (col_id,),
            ).fetchone()
            before_count = int(existing_count_row["cnt"]) if existing_count_row else 0

            for raw_item in items[:200]:
                try:
                    norm_item = _normalize_item_payload(raw_item, url_normalizer=self._url_normalizer)
                except StorageValidationError:
                    continue
                if norm_item["canonical_url"] in seen_urls:
                    continue
                seen_urls.add(norm_item["canonical_url"])
                self._upsert_item_with_conn(conn, col_id, norm_item, now)
                processed += 1

            after_count_row = conn.execute(
                "SELECT COUNT(*) AS cnt FROM collection_items WHERE collection_id = ?",
                (col_id,),
            ).fetchone()
            after_count = int(after_count_row["cnt"]) if after_count_row else 0

            if processed > 0:
                conn.execute(
                    "UPDATE collections SET updated_at = ? WHERE id = ?",
                    (now, col_id),
                )

        collection = self.get_collection(col_id, owner_id)
        return {
            "collection": collection,
            "imported_count": max(0, after_count - before_count),
            "processed_count": processed,
        }

    def close(self) -> None:
        with self._lock:
            if self._mem_conn is not None:
                try:
                    self._mem_conn.close()
                finally:
                    self._mem_conn = None
