"""Isolated Research Engine adapter wrapping local ChromaDB + Neo4j AuraDB (Pillars 1-3).

All Graph-RAG retrieval, drift scoring metadata, and counterfactual detour logic stays
strictly encapsulated inside this module so standard `fast`/`deep` pipelines and Flask
startup never depend on Neo4j credentials, ChromaDB files, or optional libraries.
"""

from collections import Counter
import hashlib
import json
import logging
import math
import os
from pathlib import Path
import re
import tempfile
import threading
import time
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlparse
import requests

logger = logging.getLogger("heravia.research")

APP_DIR = Path(__file__).resolve().parent.parent   # .../Heravia/Heravia
REPO_ROOT = APP_DIR.parent                         # .../Heravia

DEFAULT_CHROMA_COLLECTION = "heravia_tools"
DEFAULT_META_TTL_SECONDS = 900.0
DEFAULT_NEO4J_TIMEOUT_SECONDS = 10.0
VALID_HEALTH_STATUSES = ("ACTIVE", "STALE", "ZOMBIE")
_GITHUB_REPO_RE = re.compile(r"^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$")


class ResearchUnavailableError(RuntimeError):
    """Raised with a sanitized user-safe message when research infrastructure is unavailable."""


class ResearchValidationError(ValueError):
    """Raised when research API inputs fail validation checks."""


def _env_float(name: str, default: float) -> float:
    try:
        val = float(os.environ.get(name, default))
        return val if val > 0 else float(default)
    except (TypeError, ValueError):
        return float(default)


def _is_safe_http_url(url: Any) -> bool:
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


def _sanitize_url(url: Any) -> str:
    return url.strip() if _is_safe_http_url(url) else ""


def _extract_domain(url: str) -> str:
    if not url:
        return ""
    try:
        host = urlparse(url).netloc.lower()
        return host[4:] if host.startswith("www.") else host
    except Exception:
        return ""


def _sanitize_text(raw: Any, max_len: int = 300) -> str:
    if not isinstance(raw, str):
        return ""
    cleaned = re.sub(r"[\x00-\x1f\x7f]", " ", raw).strip()
    cleaned = re.sub(r"\s+", " ", cleaned)
    return cleaned[:max_len].strip()


def _resolve_neo4j_config() -> Tuple[str, str, str]:
    """Read Neo4j AuraDB Query API v2 URL, user, and password dynamically from env."""
    explicit_url = os.environ.get("HERAVIA_NEO4J_QUERY_URL", "").strip()
    uri = os.environ.get("NEO4J_URI", "").strip()
    password = os.environ.get("NEO4J_PASSWORD", "").strip()
    database = os.environ.get("NEO4J_DATABASE", "").strip()
    username = (
        os.environ.get("NEO4J_USERNAME", "").strip()
        or os.environ.get("NEO4J_USER", "").strip()
    )

    if not password or (not uri and not explicit_url and not database):
        raise ResearchUnavailableError(
            "Research Engine unavailable: Neo4j AuraDB credentials are not configured. "
            "Switch to Fast or Deep Discovery to continue."
        )

    host = ""
    scheme = "https"
    if uri:
        parsed = urlparse(uri if "://" in uri else f"https://{uri}")
        host = parsed.hostname or ""
        if parsed.scheme.lower() == "http":
            scheme = "http"
    elif database:
        host = f"{database}.databases.neo4j.io"

    if not host and not explicit_url:
        raise ResearchUnavailableError(
            "Research Engine unavailable: Neo4j AuraDB host is not configured. "
            "Switch to Fast or Deep Discovery to continue."
        )

    db_name = database or (host.split(".")[0] if host else "neo4j")
    user = username or db_name
    if explicit_url:
        query_url = explicit_url
    else:
        port_part = ""
        if uri:
            parsed = urlparse(uri if "://" in uri else f"https://{uri}")
            if parsed.port and parsed.scheme.lower() in ("http", "https"):
                port_part = f":{parsed.port}"
        query_url = f"{scheme}://{host}{port_part}/db/{db_name}/query/v2"

    return query_url, user, password


def _run_neo4j_cypher(statement: str, parameters: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
    """Execute a parameterized Cypher statement via AuraDB HTTPS Query API v2 with strict timeout."""
    query_url, user, password = _resolve_neo4j_config()
    timeout_s = _env_float("HERAVIA_NEO4J_TIMEOUT", DEFAULT_NEO4J_TIMEOUT_SECONDS)
    headers = {"Content-Type": "application/json", "Accept": "application/json"}

    try:
        resp = requests.post(
            query_url,
            auth=(user, password),
            headers=headers,
            json={"statement": statement, "parameters": parameters or {}},
            timeout=timeout_s,
        )
    except requests.Timeout as exc:
        logger.warning("Neo4j query timed out after %.1fs", timeout_s)
        raise ResearchUnavailableError(
            "Research Engine unavailable: Neo4j AuraDB timed out. Please retry or switch to Fast/Deep Discovery."
        ) from exc
    except requests.RequestException as exc:
        logger.warning("Neo4j query network error: %s", type(exc).__name__)
        raise ResearchUnavailableError(
            "Research Engine unavailable: Could not reach Neo4j AuraDB. Switch to Fast or Deep Discovery to continue."
        ) from exc

    if resp.status_code in (401, 403):
        logger.warning("Neo4j authorization rejected (HTTP %s)", resp.status_code)
        raise ResearchUnavailableError(
            "Research Engine unavailable: Neo4j AuraDB authentication failed. Switch to Fast or Deep Discovery to continue."
        )
    if resp.status_code >= 500:
        logger.warning("Neo4j server error (HTTP %s)", resp.status_code)
        raise ResearchUnavailableError(
            "Research Engine unavailable: Neo4j AuraDB is temporarily unavailable."
        )
    if resp.status_code >= 400:
        logger.warning("Neo4j client error (HTTP %s)", resp.status_code)
        raise ResearchUnavailableError(
            "Research Engine encountered a graph query error."
        )

    try:
        body = resp.json()
    except (ValueError, TypeError) as exc:
        logger.warning("Neo4j returned non-JSON payload")
        raise ResearchUnavailableError("Research Engine received an invalid graph response.") from exc

    if body.get("errors"):
        logger.warning("Neo4j Cypher returned error count=%d", len(body["errors"]))
        raise ResearchUnavailableError("Research Engine query returned a graph database error.")

    return body.get("data", {}) or {}


def resolve_chroma_path(explicit_path: Optional[str] = None) -> str:
    """Resolve ChromaDB path anchored to APP_DIR rather than assuming CWD == APP_DIR."""
    raw = (explicit_path if explicit_path is not None else os.environ.get("HERAVIA_CHROMA_PATH", "")).strip()
    if raw:
        candidate = Path(raw).expanduser()
        if candidate.is_absolute():
            return os.path.normpath(str(candidate))
        for base in (APP_DIR, Path.cwd(), REPO_ROOT):
            probe = base / candidate
            if probe.is_dir():
                return os.path.normpath(str(probe))
            if candidate.name == "chroma_db":
                dot_probe = probe.parent / ".chroma_db"
                if dot_probe.is_dir():
                    return os.path.normpath(str(dot_probe))
        return os.path.normpath(str(APP_DIR / candidate))

    for default_cand in (
        APP_DIR / "chroma_db",
        APP_DIR / ".chroma_db",
        REPO_ROOT / "chroma_db",
        REPO_ROOT / ".chroma_db",
    ):
        if default_cand.is_dir():
            return os.path.normpath(str(default_cand))
    return os.path.normpath(str(APP_DIR / "chroma_db"))


def _resolve_chroma_path() -> str:
    return resolve_chroma_path()


def _is_auto_build_enabled() -> bool:
    raw = os.environ.get("HERAVIA_CHROMA_AUTO_BUILD", "1").strip().lower()
    return raw not in ("0", "false", "no", "off")


def _resolve_tools_json_path() -> Path:
    explicit = os.environ.get("HERAVIA_TOOLS_JSON_PATH", "").strip()
    if explicit:
        p = Path(explicit).expanduser()
        if not p.is_absolute():
            for base in (APP_DIR, Path.cwd(), REPO_ROOT):
                probe = base / p
                if probe.is_file():
                    return probe
            return APP_DIR / p
        return p
    return APP_DIR / "data" / "tools_enriched.json"


def get_requested_backend() -> str:
    """Return normalized retrieval backend mode: 'auto', 'chroma', or 'lexical'."""
    raw = os.environ.get("HERAVIA_RESEARCH_BACKEND", "auto").strip().lower()
    if raw in ("lexical", "lexical_bm25", "bm25", "python"):
        return "lexical"
    if raw in ("chroma", "chromadb"):
        return "chroma"
    return "auto"


def _load_seed_tools(tools_json_path: Path) -> Tuple[List[Dict[str, Any]], List[str], List[str], List[Dict[str, Any]]]:
    try:
        with open(tools_json_path, "r", encoding="utf-8") as fh:
            raw_tools = json.load(fh)
    except Exception as exc:
        logger.warning("Failed to read tools dataset at %s: %s", tools_json_path, type(exc).__name__)
        raise ResearchUnavailableError(
            "Research Engine unavailable: local tool index could not be initialized. "
            "Switch to Fast or Deep Discovery to continue."
        ) from exc

    if not isinstance(raw_tools, list):
        raise ResearchUnavailableError(
            "Research Engine unavailable: local tool dataset has an unexpected format. "
            "Switch to Fast or Deep Discovery to continue."
        )

    valid_tools = [t for t in raw_tools if isinstance(t, dict) and t.get("tool_id") and t.get("name")]
    if not valid_tools:
        raise ResearchUnavailableError(
            "Research Engine unavailable: local tool dataset is empty. "
            "Switch to Fast or Deep Discovery to continue."
        )

    ids = [str(t["tool_id"]) for t in valid_tools]
    documents = [
        f"{t['name']}: {t.get('description', '')} Tasks: {', '.join(t.get('tasks', []) or [])}"
        for t in valid_tools
    ]
    metadatas = [
        {
            "name": str(t["name"]),
            "license": str(t.get("license", "Unknown") or "Unknown"),
            "is_open_source": bool(t.get("is_open_source", False)),
            "stars": int(t.get("stars") or 0),
            "is_deprecated": bool(t.get("is_deprecated", False)),
        }
        for t in valid_tools
    ]
    return valid_tools, ids, documents, metadatas


_LEX_TOKEN_RE = re.compile(r"[a-z0-9]+(?:[._-][a-z0-9]+)*|[a-z0-9]+")
_LEX_SPLIT_RE = re.compile(r"[._-]+")


def _tokenize_lexical(text: str) -> List[str]:
    if not isinstance(text, str) or not text:
        return []
    tokens: List[str] = []
    for raw_tok in _LEX_TOKEN_RE.findall(text.lower()):
        tokens.append(raw_tok)
        if any(sep in raw_tok for sep in (".", "_", "-")):
            for part in _LEX_SPLIT_RE.split(raw_tok):
                if part and part != raw_tok:
                    tokens.append(part)
    return tokens


class LexicalBM25Collection:
    """Zero-dependency pure-Python field-weighted BM25 retriever implementing Chroma collection API."""

    def __init__(self, tools_json_path: Path) -> None:
        valid_tools, ids, documents, metadatas = _load_seed_tools(tools_json_path)
        self._records: List[Dict[str, Any]] = []
        self._df: Counter = Counter()
        total_len = 0.0

        for t, tid, doc_text, meta in zip(valid_tools, ids, documents, metadatas):
            name_str = str(t.get("name") or "")
            id_str = str(tid or "")
            tasks_list = t.get("tasks") if isinstance(t.get("tasks"), list) else []
            tags_list = t.get("tags") if isinstance(t.get("tags"), list) else []
            cat_str = str(t.get("category") or "")
            dev_str = str(t.get("developer") or "")
            lic_str = str(t.get("license") or "")
            desc_str = str(t.get("tagline") or t.get("description") or "")

            tf: Counter = Counter()
            field_specs = (
                (name_str, 4.0),
                (id_str, 3.0),
                (f"{cat_str} {' '.join(str(x) for x in tasks_list)} {' '.join(str(x) for x in tags_list)}", 2.5),
                (f"{dev_str} {lic_str}", 1.5),
                (desc_str, 1.5),
            )
            doc_len = 0.0
            all_terms = set()
            for field_text, weight in field_specs:
                ftoks = _tokenize_lexical(field_text)
                doc_len += len(ftoks) * weight
                for tok in ftoks:
                    tf[tok] += weight
                    all_terms.add(tok)

            for term in all_terms:
                self._df[term] += 1

            total_len += doc_len
            self._records.append({
                "tool_id": id_str,
                "name_low": name_str.strip().lower(),
                "id_low": id_str.strip().lower(),
                "body_low": f"{desc_str} {' '.join(str(x) for x in tasks_list)} {cat_str}".lower(),
                "is_open_source": bool(t.get("is_open_source", False)),
                "stars": int(t.get("stars") or 0),
                "tf": tf,
                "doc_len": doc_len,
                "document": doc_text,
                "metadata": meta,
            })

        self._n_docs = len(self._records)
        self._avg_dl = (total_len / self._n_docs) if self._n_docs > 0 else 1.0
        self._idf: Dict[str, float] = {
            term: math.log(1.0 + (self._n_docs - df + 0.5) / (df + 0.5))
            for term, df in self._df.items()
        }

    def count(self) -> int:
        return self._n_docs

    def query(
        self,
        query_texts: Optional[List[str]] = None,
        n_results: int = 20,
        include: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        _ = include
        raw_q = query_texts[0] if query_texts else ""
        norm_q = re.sub(r"\s+", " ", (raw_q or "").strip().lower())
        q_tokens = _tokenize_lexical(norm_q)
        unique_q = list(dict.fromkeys(q_tokens))
        wants_oss = any(phrase in norm_q for phrase in ("open source", "open-source", "oss"))

        k1 = 1.5
        b = 0.75
        scored: List[Tuple[float, float, int, Dict[str, Any]]] = []

        for idx, rec in enumerate(self._records):
            score = 0.0
            matched_terms = 0
            dl_norm = 1.0 - b + b * (rec["doc_len"] / max(1.0, self._avg_dl))
            rec_tf = rec["tf"]

            for term in unique_q:
                tf_val = rec_tf.get(term, 0.0)
                if tf_val <= 0.0:
                    continue
                matched_terms += 1
                idf_val = self._idf.get(term, 0.0)
                score += idf_val * ((tf_val * (k1 + 1.0)) / (tf_val + k1 * dl_norm))

            if norm_q:
                if norm_q == rec["name_low"] or norm_q == rec["id_low"]:
                    score += 8.0
                elif norm_q in rec["name_low"] or norm_q in rec["id_low"]:
                    score += 4.0
                elif norm_q in rec["body_low"]:
                    score += 2.0

            if unique_q:
                ratio = matched_terms / len(unique_q)
                score += 1.5 * ratio
                if matched_terms == len(unique_q) and len(unique_q) >= 2:
                    score += 2.5

            if wants_oss and rec["is_open_source"]:
                score += 1.2

            tie_stars = min(max(0, rec["stars"]), 100000) * 1e-6
            scored.append((score, tie_stars, -idx, rec))

        scored.sort(key=lambda tup: (-tup[0], -tup[1], -tup[2]))
        limit = max(1, min(int(n_results or 20), max(1, self._n_docs)))
        top_slice = scored[:limit]

        return {
            "ids": [[item[3]["tool_id"] for item in top_slice]],
            "documents": [[item[3]["document"] for item in top_slice]],
            "metadatas": [[item[3]["metadata"] for item in top_slice]],
            "distances": [[round(1.0 / (1.0 + max(0.0, item[0])), 4) for item in top_slice]],
        }


def _derive_tool_url(explicit_url: Any, github_repo: Any) -> Tuple[str, str]:
    safe_explicit = _sanitize_url(explicit_url)
    if safe_explicit:
        return safe_explicit, _extract_domain(safe_explicit)
    if isinstance(github_repo, str):
        repo = github_repo.strip().strip("/")
        if _GITHUB_REPO_RE.fullmatch(repo):
            gh_url = f"https://github.com/{repo}"
            return gh_url, "github.com"
    return "", ""


def _normalize_health_status(raw_status: Any) -> str:
    val = str(raw_status or "ACTIVE").strip().upper()
    return val if val in VALID_HEALTH_STATUSES else "ACTIVE"


def _infer_pricing_model(is_open_source: Optional[bool], license_name: str) -> Tuple[str, str]:
    if is_open_source is True:
        return "open-source", "Open Source"
    lic_low = (license_name or "").strip().lower()
    if "proprietary" in lic_low or "commercial" in lic_low:
        return "paid", "Proprietary"
    if "freemium" in lic_low:
        return "freemium", "Freemium"
    if lic_low and lic_low != "unknown":
        return "unknown", license_name
    return "unknown", ""


def _has_api_signal(description: str, tasks: List[str], tool_id: str) -> Optional[bool]:
    combined = f"{tool_id} {description} {' '.join(tasks)}".lower()
    if any(tok in combined for tok in (" api", "api ", "sdk", "rest", "graphql", "llm", "inference", "cloud")):
        return True
    return None


class ResearchEngineState:
    """Thread-safe lazy container holding ChromaDB collection and TTL-cached Neo4j metadata."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._chroma_path: Optional[str] = None
        self._chroma_collection_name: Optional[str] = None
        self._backend_name: Optional[str] = None
        self._tools_json_key: Optional[str] = None
        self._collection: Any = None
        self._graph_meta: Dict[str, Dict[str, Any]] = {}
        self._meta_loaded_at: float = 0.0
        self._meta_epoch: int = 0

    def reset_for_tests(self) -> None:
        with self._lock:
            self._chroma_path = None
            self._chroma_collection_name = None
            self._backend_name = None
            self._tools_json_key = None
            self._collection = None
            self._graph_meta = {}
            self._meta_loaded_at = 0.0
            self._meta_epoch += 1

    def _ensure_lexical_collection(self) -> Tuple[Any, str]:
        tools_json = _resolve_tools_json_path()
        tools_key = os.path.normpath(str(tools_json))
        if (
            self._collection is not None
            and self._backend_name == "lexical_bm25"
            and self._tools_json_key == tools_key
        ):
            return self._collection, "lexical_bm25"

        if not tools_json.is_file():
            logger.warning("Lexical BM25 fallback unavailable: seed file %s missing", tools_json)
            raise ResearchUnavailableError(
                "Research Engine unavailable: local tool index could not be loaded. "
                "Switch to Fast or Deep Discovery to continue."
            )

        collection = LexicalBM25Collection(tools_json)
        self._collection = collection
        self._backend_name = "lexical_bm25"
        self._tools_json_key = tools_key
        self._chroma_path = None
        self._chroma_collection_name = None
        return collection, "lexical_bm25"

    def _bootstrap_chroma_collection(self, chromadb_mod: Any, chroma_path: str, col_name: str, tools_json_path: Path):
        _, ids, documents, metadatas = _load_seed_tools(tools_json_path)

        def _create_and_populate(client: Any):
            try:
                col = client.get_or_create_collection(
                    name=col_name,
                    configuration={"hnsw": {"space": "cosine"}},
                )
            except TypeError:
                col = client.get_or_create_collection(name=col_name)
            col.upsert(ids=ids, documents=documents, metadatas=metadatas)
            if col.count() <= 0:
                raise RuntimeError("Empty collection after upsert")
            return col

        try:
            os.makedirs(chroma_path, exist_ok=True)
            client = chromadb_mod.PersistentClient(path=chroma_path)
            return _create_and_populate(client)
        except (PermissionError, OSError) as exc:
            logger.warning(
                "ChromaDB directory %s is not writable (%s); falling back to temporary directory",
                chroma_path,
                type(exc).__name__,
            )
            temp_dir = os.path.join(tempfile.gettempdir(), "heravia_chroma_db")
            try:
                os.makedirs(temp_dir, exist_ok=True)
                client = chromadb_mod.PersistentClient(path=temp_dir)
                return _create_and_populate(client)
            except (PermissionError, OSError) as temp_exc:
                logger.warning(
                    "Temporary ChromaDB directory unavailable (%s); falling back to in-memory client",
                    type(temp_exc).__name__,
                )
                mem_client = chromadb_mod.Client()
                return _create_and_populate(mem_client)
        except Exception as exc:
            logger.warning("ChromaDB auto-bootstrap failed at %s: %s", chroma_path, type(exc).__name__)
            raise ResearchUnavailableError(
                f"Research Engine unavailable: ChromaDB collection '{col_name}' could not be initialized. "
                "Switch to Fast or Deep Discovery to continue."
            ) from exc

    def _ensure_chroma_collection(self):
        collection, _ = self._ensure_retrieval_collection(force_backend="chroma")
        return collection

    def _ensure_retrieval_collection(self, force_backend: Optional[str] = None) -> Tuple[Any, str]:
        requested = force_backend or get_requested_backend()
        if requested == "lexical":
            return self._ensure_lexical_collection()

        chroma_path = resolve_chroma_path()
        col_name = os.environ.get("HERAVIA_CHROMA_COLLECTION", DEFAULT_CHROMA_COLLECTION).strip() or DEFAULT_CHROMA_COLLECTION

        if (
            self._collection is not None
            and self._backend_name == "chroma"
            and self._chroma_path == chroma_path
            and self._chroma_collection_name == col_name
        ):
            return self._collection, "chroma"

        try:
            import chromadb  # Lazy import so standard Flask startup never requires chromadb
        except ImportError as exc:
            if requested == "chroma":
                raise ResearchUnavailableError(
                    "Research Engine unavailable: 'chromadb' dependency is not installed. "
                    "Switch to Fast or Deep Discovery to continue."
                ) from exc
            logger.info("chromadb dependency missing; switching to pure-Python lexical_bm25 retriever")
            return self._ensure_lexical_collection()

        dir_exists = os.path.isdir(chroma_path)
        collection = None
        count = 0

        if dir_exists:
            try:
                client = chromadb.PersistentClient(path=chroma_path)
                collection = client.get_collection(col_name)
                count = collection.count()
            except Exception as exc:
                logger.warning("ChromaDB read failed at %s (%s)", chroma_path, type(exc).__name__)
                collection = None
                count = 0

        if collection is None or count <= 0:
            tools_json = _resolve_tools_json_path()
            if _is_auto_build_enabled() and tools_json.is_file():
                collection = self._bootstrap_chroma_collection(chromadb, chroma_path, col_name, tools_json)
            else:
                logger.warning("ChromaDB vector store unavailable at resolved path=%s", chroma_path)
                if not dir_exists:
                    raise ResearchUnavailableError(
                        "Research Engine unavailable: local './chroma_db' vector store was not found. "
                        "Switch to Fast or Deep Discovery to continue."
                    )
                if collection is None:
                    raise ResearchUnavailableError(
                        f"Research Engine unavailable: ChromaDB collection '{col_name}' is missing or unreadable. "
                        "Switch to Fast or Deep Discovery to continue."
                    )
                raise ResearchUnavailableError(
                    f"Research Engine unavailable: ChromaDB collection '{col_name}' is empty. "
                    "Switch to Fast or Deep Discovery to continue."
                )

        self._chroma_path = chroma_path
        self._chroma_collection_name = col_name
        self._backend_name = "chroma"
        self._tools_json_key = None
        self._collection = collection
        return collection, "chroma"

    def _fetch_graph_metadata_from_neo4j(self) -> Dict[str, Dict[str, Any]]:
        data = _run_neo4j_cypher(
            """
            MATCH (t:Tool)
            WHERE t.name IS NOT NULL
            OPTIONAL MATCH (t)-[:LICENSED_UNDER]->(l:License)
            OPTIONAL MATCH (d:Developer)-[:BUILT]->(t)
            OPTIONAL MATCH (t)-[r:INTEGRATES_WITH|ALTERNATIVE_TO]-()
            OPTIONAL MATCH (t)-[:SOLVES]->(task:Task)
            RETURN t.tool_id, t.name, coalesce(t.drift_score, 0.0),
                   coalesce(t.health_status, 'ACTIVE'), coalesce(l.type, 'Unknown'),
                   coalesce(l.is_open_source, false), coalesce(d.name, 'Unknown'),
                   coalesce(d.type, 'Unknown'), count(DISTINCT r) AS degree,
                   coalesce(t.description, ''), coalesce(t.github_repo, ''),
                   coalesce(t.stars, 0), collect(DISTINCT task.name) AS tasks,
                   coalesce(t.url, '')
            """
        )

        meta: Dict[str, Dict[str, Any]] = {}
        for row in data.get("values", []):
            if not isinstance(row, (list, tuple)) or len(row) < 9:
                continue
            tid = str(row[0] or "").strip()
            name = str(row[1] or "").strip()
            if not tid or not name:
                continue

            drift = float(row[2] if row[2] is not None else 0.0)
            status = _normalize_health_status(row[3])
            lic = str(row[4] or "Unknown").strip()
            is_oss = bool(row[5])
            dev = str(row[6] or "Unknown").strip()
            dev_type = str(row[7] or "Unknown").strip()
            degree = int(row[8] if row[8] is not None else 0)
            description = _sanitize_text(row[9], 320) if len(row) > 9 else ""
            github_repo = str(row[10] or "").strip() if len(row) > 10 else ""
            stars = int(row[11] or 0) if len(row) > 11 and row[11] is not None else 0
            raw_tasks = row[12] if len(row) > 12 and isinstance(row[12], list) else []
            tasks = [_sanitize_text(tk, 64) for tk in raw_tasks if isinstance(tk, str) and tk.strip()][:5]
            explicit_url = row[13] if len(row) > 13 else ""

            url, domain = _derive_tool_url(explicit_url, github_repo)
            meta[tid] = {
                "tool_id": tid,
                "name": name,
                "drift_score": round(max(0.0, min(1.0, drift)), 4),
                "health_status": status,
                "license": lic,
                "is_open_source": is_oss,
                "developer": dev,
                "developer_type": dev_type,
                "degree": degree,
                "description": description,
                "github_repo": github_repo,
                "stars": stars,
                "tasks": tasks,
                "url": url,
                "domain": domain,
            }
        return meta

    def get_resources(self, force_refresh: bool = False) -> Tuple[Any, Dict[str, Dict[str, Any]], bool]:
        collection, graph_meta, meta_cached, _ = self.get_resources_with_backend(force_refresh=force_refresh)
        return collection, graph_meta, meta_cached

    def get_resources_with_backend(self, force_refresh: bool = False) -> Tuple[Any, Dict[str, Dict[str, Any]], bool, str]:
        ttl_s = _env_float("HERAVIA_RESEARCH_META_TTL", DEFAULT_META_TTL_SECONDS)
        with self._lock:
            collection, backend_name = self._ensure_retrieval_collection()
            now = time.time()
            cache_valid = (
                not force_refresh
                and bool(self._graph_meta)
                and (now - self._meta_loaded_at) < ttl_s
            )
            if cache_valid:
                return collection, dict(self._graph_meta), True, backend_name

            fresh_meta = self._fetch_graph_metadata_from_neo4j()
            if not fresh_meta:
                raise ResearchUnavailableError(
                    "Research Engine unavailable: Neo4j AuraDB returned no indexed tools."
                )
            self._graph_meta = fresh_meta
            self._meta_loaded_at = time.time()
            if force_refresh:
                self._meta_epoch += 1
            return collection, dict(self._graph_meta), False, backend_name

    def refresh_metadata(self) -> Dict[str, Any]:
        with self._lock:
            fresh_meta = self._fetch_graph_metadata_from_neo4j()
            self._graph_meta = fresh_meta
            self._meta_loaded_at = time.time()
            self._meta_epoch += 1
            return {"tool_count": len(fresh_meta), "epoch": self._meta_epoch}

    def get_cache_epoch(self) -> int:
        with self._lock:
            return self._meta_epoch

    def lookup_tool_id_by_name(self, tool_name: str) -> str:
        target = (tool_name or "").strip().lower()
        if not target:
            return ""
        with self._lock:
            for tid, info in self._graph_meta.items():
                if info.get("name", "").strip().lower() == target or tid.lower() == target:
                    return tid
        return ""


_state = ResearchEngineState()


def reset_research_state_for_tests() -> None:
    _state.reset_for_tests()


def get_research_cache_epoch() -> int:
    return _state.get_cache_epoch()


def refresh_metadata() -> Dict[str, Any]:
    """Force-refresh cached Neo4j AuraDB metadata cleanly."""
    return _state.refresh_metadata()


def _import_hybrid_helpers():
    try:
        from src import hybrid_retriever
    except ImportError:
        from Heravia.src import hybrid_retriever
    return hybrid_retriever


def _matches_active_filters(info: Dict[str, Any], filters: List[str]) -> bool:
    if not filters:
        return True
    lic_low = str(info.get("license") or "").lower()
    desc_low = str(info.get("description") or "").lower()
    is_oss = bool(info.get("is_open_source"))
    tasks = info.get("tasks") or []

    if "opensource" in filters and not is_oss:
        return False
    if "free" in filters:
        if not is_oss and not any(tok in f"{lic_low} {desc_low}" for tok in ("free", "open", "mit", "apache", "bsd", "gpl")):
            return False
    if "api" in filters and _has_api_signal(desc_low, tasks, info.get("tool_id", "")) is not True:
        return False
    return True


def _extract_chroma_doc_hints(collection: Any, query: str, pool_size: int) -> Dict[str, Dict[str, str]]:
    """Inspect ChromaDB documents/metadatas cleanly as fallback context without calling any LLM."""
    hints: Dict[str, Dict[str, str]] = {}
    try:
        res = collection.query(query_texts=[query], n_results=pool_size, include=["metadatas", "documents"])
    except TypeError:
        # Backward compatibility if a fake test collection omits `include`
        res = collection.query(query_texts=[query], n_results=pool_size)
    except Exception:
        return hints

    ids = (res.get("ids") or [[]])[0]
    metas = (res.get("metadatas") or [[]])[0]
    docs = (res.get("documents") or [[]])[0]

    for idx, tid in enumerate(ids):
        doc_text = docs[idx] if idx < len(docs) and isinstance(docs[idx], str) else ""
        meta = metas[idx] if idx < len(metas) and isinstance(metas[idx], dict) else {}
        desc = ""
        if ":" in doc_text:
            after_colon = doc_text.split(":", 1)[1]
            if "Tasks:" in after_colon:
                desc = after_colon.split("Tasks:", 1)[0].strip()
            else:
                desc = after_colon.strip()
        hints[str(tid)] = {
            "description": _sanitize_text(desc, 240),
            "license": _sanitize_text(meta.get("license"), 64),
        }
    return hints


def _map_tool_to_heravia_card(item: Dict[str, Any], chroma_hints: Dict[str, str]) -> Dict[str, Any]:
    tid = str(item.get("tool_id") or "").strip()
    name = _sanitize_text(item.get("name") or tid or "Unknown Tool", 120)
    drift = round(max(0.0, min(1.0, float(item.get("drift_score", 0.0)))), 4)
    status = _normalize_health_status(item.get("health_status"))
    lic = _sanitize_text(item.get("license") or chroma_hints.get("license") or "Unknown", 64) or "Unknown"
    is_oss = bool(item.get("is_open_source"))
    developer = _sanitize_text(item.get("developer") or "Unknown", 80) or "Unknown"
    tasks = item.get("tasks") if isinstance(item.get("tasks"), list) else []
    description = _sanitize_text(item.get("description") or chroma_hints.get("description") or "", 260)
    url = _sanitize_url(item.get("url") or "")
    domain = item.get("domain") or _extract_domain(url)
    rrf_raw = item.get("final_score")
    rrf_score = round(float(rrf_raw), 5) if isinstance(rrf_raw, (int, float)) else None

    pricing_model, pricing_label = _infer_pricing_model(is_oss, lic)
    has_api = _has_api_signal(description, tasks, tid)

    pros: List[str] = []
    if status == "ACTIVE":
        pros.append(f"Maintained ACTIVE node (drift {drift:.2f})")
    if lic and lic != "Unknown":
        pros.append(f"License: {lic}")
    if developer and developer != "Unknown":
        pros.append(f"Developer: {developer}")

    cons: List[str] = []
    if status == "ZOMBIE":
        cons.append(f"High ZOMBIE drift risk ({drift:.2f}) — archived/deprecated dependency chain")
    elif status == "STALE":
        cons.append(f"Elevated STALE drift ({drift:.2f}) — consider an active detour")
    elif drift >= 0.25:
        cons.append(f"Moderate dependency drift ({drift:.2f})")

    best_for = ", ".join(tasks[:2]) if tasks else (description[:120] if description else "")
    tags = [tk for tk in tasks[:3] if tk]

    return {
        "name": name,
        "title": name,
        "url": url,
        "domain": domain,
        "tagline": description,
        "snippet": description,
        "pricing_model": pricing_model,
        "pricing": pricing_label,
        "open_source": is_oss,
        "has_api": has_api,
        "best_for": best_for,
        "pros": pros[:3],
        "cons": cons[:3],
        "tags": tags,
        "features": tasks[:3],
        "structured": True,
        "research_meta": {
            "tool_id": tid,
            "drift_score": drift,
            "health_status": status,
            "license": lic,
            "is_open_source": is_oss,
            "developer": developer,
            "rrf_score": rrf_score,
            "detour_eligible": True,
        },
    }


def _synthesize_research_summary(question: str, cards: List[Dict[str, Any]], telemetry: Dict[str, Any]) -> str:
    if not cards:
        return "No search results found."
    top_names = ", ".join(c["name"] for c in cards[:3])
    oss_pct = round(telemetry["oss_ratio"] * 100)
    zrr_pct = round(telemetry["zrr"] * 100, 1)
    flagged = [
        f"{c['name']} ({c['research_meta']['health_status']}, drift {c['research_meta']['drift_score']:.2f})"
        for c in cards
        if c["research_meta"]["health_status"] in ("STALE", "ZOMBIE")
    ]
    summary = (
        f"Graph-RAG ranked {len(cards)} tools for \"{question}\" using Drift-Penalized RRF "
        f"(top matches: {top_names}). Open-source share is {oss_pct}% across {telemetry['dev_entropy']:.2f} bits "
        f"of developer entropy with a {zrr_pct:.1f}% Zombie Recommendation Rate."
    )
    if flagged:
        summary += f" Drift warning: {'; '.join(flagged)} — use Find Active Detour for maintained replacements."
    return summary


def run_research_discovery(
    question: str,
    filters: Optional[List[str]] = None,
    category: str = "",
    top_k: int = 6,
) -> Dict[str, Any]:
    """Run Pillar 1 & 2 Graph-RAG discovery completely independent of Serper/Groq/Gemini."""
    t0 = time.perf_counter()
    clean_q = _sanitize_text(question, 500)
    active_filters = [f.strip().lower() for f in (filters or []) if isinstance(f, str) and f.strip()]
    clean_cat = _sanitize_text(category, 60)

    if not clean_q:
        default_backend = "lexical_bm25" if get_requested_backend() == "lexical" else "chroma"
        return {
            "summary": "No search results found.",
            "cards": [],
            "followups": [],
            "research_telemetry": {
                "engine": "research",
                "retrieval_backend": default_backend,
                "zrr": 0.0,
                "oss_ratio": 0.0,
                "dev_entropy": 0.0,
                "total_candidates": 0,
                "latency_ms": 0,
                "meta_cached": False,
            },
        }

    collection, graph_meta, meta_cached, retrieval_backend = _state.get_resources_with_backend()
    hybrid_retriever = _import_hybrid_helpers()

    search_text = f"{clean_q} {clean_cat}".strip() if clean_cat else clean_q
    pool_size = max(20, top_k * 4)

    filtered_meta = (
        {tid: info for tid, info in graph_meta.items() if _matches_active_filters(info, active_filters)}
        if active_filters
        else graph_meta
    )

    if not filtered_meta:
        latency_ms = int((time.perf_counter() - t0) * 1000)
        return {
            "summary": "No search results found.",
            "cards": [],
            "followups": [],
            "research_telemetry": {
                "engine": "research",
                "retrieval_backend": retrieval_backend,
                "zrr": 0.0,
                "oss_ratio": 0.0,
                "dev_entropy": 0.0,
                "total_candidates": 0,
                "latency_ms": latency_ms,
                "meta_cached": meta_cached,
            },
        }

    chroma_hints = _extract_chroma_doc_hints(collection, search_text, pool_size)
    _, selected = hybrid_retriever.hybrid_search(
        collection,
        filtered_meta,
        search_text,
        top_k=top_k,
        pool_size=pool_size,
    )

    # Normalize Pillar 1 evaluate_list percentages into [0.0, 1.0] floats for consistent UI formatting
    raw_metrics = hybrid_retriever.evaluate_list(selected)
    zrr_ratio = round(float(raw_metrics.get("zrr", 0.0)) / 100.0, 4)
    oss_ratio = round(float(raw_metrics.get("oss_ratio", 0.0)) / 100.0, 4)
    dev_entropy = round(float(raw_metrics.get("dev_entropy", 0.0)), 3)

    cards = [_map_tool_to_heravia_card(item, chroma_hints.get(str(item.get("tool_id", "")), {})) for item in selected]
    latency_ms = int((time.perf_counter() - t0) * 1000)

    telemetry = {
        "engine": "research",
        "retrieval_backend": retrieval_backend,
        "zrr": zrr_ratio,
        "oss_ratio": oss_ratio,
        "dev_entropy": dev_entropy,
        "total_candidates": len(filtered_meta),
        "latency_ms": latency_ms,
        "meta_cached": meta_cached,
    }

    summary = _synthesize_research_summary(clean_q, cards, telemetry)
    followups = [
        "Filter to open-source alternatives",
        "Compare top 2 tools",
    ]
    if cards:
        followups.append(f"What integrates with {cards[0]['name']}?")

    return {
        "summary": summary,
        "cards": cards,
        "followups": followups[:3],
        "research_telemetry": telemetry,
    }


def find_counterfactual_detours(
    tool_name: str,
    tool_id: str = "",
    open_source_only: bool = False,
    top_k: int = 5,
) -> Dict[str, Any]:
    """Pillar 3 counterfactual graph traversal returning active, low-friction replacement paths."""
    t0 = time.perf_counter()
    clean_name = _sanitize_text(tool_name, 200)
    clean_id = _sanitize_text(tool_id, 120)
    if not clean_name and not clean_id:
        raise ResearchValidationError("Either 'tool_name' or 'tool_id' must be provided.")
    if len(clean_name) > 200 or len(clean_id) > 120:
        raise ResearchValidationError("Tool identifier exceeds maximum length.")

    if not clean_id and clean_name:
        clean_id = _state.lookup_tool_id_by_name(clean_name)

    src_data = _run_neo4j_cypher(
        """
        MATCH (u:Tool)
        WHERE ($tid <> '' AND u.tool_id = $tid) OR toLower(u.name) = toLower($name)
        OPTIONAL MATCH (u)-[:LICENSED_UNDER]->(l:License)
        RETURN u.tool_id, u.name, coalesce(u.health_status, 'ACTIVE'),
               coalesce(u.drift_score, 0.0), coalesce(l.type, 'Unknown'),
               coalesce(l.is_open_source, false)
        LIMIT 1
        """,
        {"tid": clean_id, "name": clean_name},
    )

    src_rows = src_data.get("values", [])
    if not src_rows:
        return {
            "source_tool": clean_name or clean_id,
            "open_source_only": bool(open_source_only),
            "detours": [],
            "latency_ms": int((time.perf_counter() - t0) * 1000),
        }

    resolved_tid, src_name, _, _, _, _ = src_rows[0]

    cand_data = _run_neo4j_cypher(
        """
        MATCH (u:Tool {tool_id: $tid})
        MATCH (v:Tool)
        WHERE v.tool_id <> u.tool_id
          AND v.name IS NOT NULL
          AND coalesce(v.health_status, 'ACTIVE') = 'ACTIVE'
        OPTIONAL MATCH (v)-[:LICENSED_UNDER]->(vl:License)
        OPTIONAL MATCH (vd:Developer)-[:BUILT]->(v)
        WITH u, v, coalesce(vl.type, 'Unknown') AS v_lic,
             coalesce(vl.is_open_source, false) AS v_oss,
             coalesce(vd.name, 'Unknown') AS v_dev
        WHERE ($require_oss = false OR v_oss = true)

        OPTIONAL MATCH (u)-[alt:ALTERNATIVE_TO]-(v)
        WITH u, v, v_lic, v_oss, v_dev, (count(alt) > 0) AS is_direct_alt

        OPTIONAL MATCH (u)-[:SOLVES]->(task:Task)<-[:SOLVES]-(v)
        WITH u, v, v_lic, v_oss, v_dev, is_direct_alt, collect(DISTINCT task.name) AS shared_tasks

        WHERE is_direct_alt OR size(shared_tasks) > 0

        OPTIONAL MATCH (u)-[:INTEGRATES_WITH]-(eco:Tool)-[:INTEGRATES_WITH]-(v)
        WITH v, v_lic, v_oss, v_dev, is_direct_alt, shared_tasks,
             collect(DISTINCT coalesce(eco.name, eco.tool_id)) AS shared_integrations

        RETURN v.tool_id, v.name, coalesce(v.drift_score, 0.0),
               coalesce(v.health_status, 'ACTIVE'), v_lic, v_oss, v_dev,
               is_direct_alt, shared_tasks, shared_integrations,
               coalesce(v.github_repo, ''), coalesce(v.url, '')
        """,
        {"tid": resolved_tid, "require_oss": bool(open_source_only)},
    )

    scored_detours: List[Tuple[float, Dict[str, Any]]] = []
    for row in cand_data.get("values", []):
        if not isinstance(row, (list, tuple)) or len(row) < 10:
            continue
        vid = str(row[0] or "")
        vname = _sanitize_text(row[1] or vid, 120)
        vdrift = round(max(0.0, min(1.0, float(row[2] if row[2] is not None else 0.0))), 4)
        vstatus = _normalize_health_status(row[3])
        vlic = _sanitize_text(row[4] or "Unknown", 64) or "Unknown"
        voss = bool(row[5])
        if open_source_only and not voss:
            continue
        vdev = _sanitize_text(row[6] or "Unknown", 80) or "Unknown"
        is_alt = bool(row[7])
        shared_tasks = [_sanitize_text(t, 64) for t in (row[8] or []) if isinstance(t, str) and t.strip()]
        shared_integrations = [_sanitize_text(i, 64) for i in (row[9] or []) if isinstance(i, str) and i.strip()]
        vrepo = row[10] if len(row) > 10 else ""
        vurl_raw = row[11] if len(row) > 11 else ""

        url, _ = _derive_tool_url(vurl_raw, vrepo)
        score = (
            (2.0 if is_alt else 0.0)
            + (1.0 * len(shared_tasks))
            + (0.5 * len(shared_integrations))
            - (1.5 * vdrift)
        )

        if is_alt:
            hop_type = "1-hop Direct"
            graph_path = f"{src_name} -[ALTERNATIVE_TO]-> {vname}"
            reason = (
                f"Direct graph alternative ({len(shared_integrations)} shared integrations, drift {vdrift:.2f})."
            )
        else:
            hop_type = "2-hop Task Equivalent"
            pivot_task = shared_tasks[0] if shared_tasks else "Shared Task"
            graph_path = f"{src_name} -[SOLVES]-> {pivot_task} <-[SOLVES]- {vname}"
            reason = (
                f"Shares task {', '.join(shared_tasks[:2])} with {len(shared_integrations)} shared stack integrations."
            )

        scored_detours.append(
            (
                round(score, 3),
                {
                    "tool_id": vid,
                    "name": vname,
                    "url": url,
                    "developer": vdev,
                    "license": vlic,
                    "is_open_source": voss,
                    "health_status": vstatus,
                    "drift_score": vdrift,
                    "hop_type": hop_type,
                    "graph_path": graph_path,
                    "shared_integrations": shared_integrations[:6],
                    "friction_score": round(score, 3),
                    "reason": reason,
                },
            )
        )

    scored_detours.sort(key=lambda pair: (-pair[0], pair[1]["drift_score"], pair[1]["name"]))
    limit = max(1, min(int(top_k or 5), 10))
    return {
        "source_tool": str(src_name or clean_name),
        "open_source_only": bool(open_source_only),
        "detours": [item for _, item in scored_detours[:limit]],
        "latency_ms": int((time.perf_counter() - t0) * 1000),
    }
