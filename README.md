Heravia – AI-Powered Navigator for the AI Landscape
Heravia is an AI discovery tool that assists users in locating AI platforms and products according to their requirements. Through the rapidly expanding AI ecosystem of websites, APIs, and platforms, it serves as an intelligent, user-guided navigator.

Features
AI Tool Search & Discovery: Heravia suggests appropriate AI tools or platforms based on user descriptions.
Fusion AI Integration: Enhances accuracy and relevance by combining outputs from two different AI models.
Clean and responsive, minimalist user interface that functions on desktop and mobile devices.
Dark Mode: Easily switch between the dark and light modes.

How to Use
Check out the Heravia app (heravia.onrender.com).
Type in the type of AI service you want (for example, "summarize YouTube videos").
Allow Heravia to recommend resources, platforms, or tools based on your needs.
Examine the suggested links in detail.

Motivation
Finding the right tool can be overwhelming due to the rapid growth of the AI space. Heravia was developed to help developers, students, and creators find specialized APIs, coding tools, or AI art platforms in minutes rather than hours.

Tech Stack
Backend: Python + Flask (threaded SSE streaming + parallel model fan-out)
Frontend: HTML, CSS, JSON, Vanilla Javascript
APIs: GroqAI API + Google Gemini API (optional draft slot) + Serper Search API

API Endpoints & SSE Contract
- `GET /`, `POST /`: Standard HTML interface and no-JS synchronous fallback.
- `POST /api/discover`: Streaming Server-Sent Events (`text/event-stream`) endpoint accepting JSON or form parameters:
  - `question` (required string, 1-500 chars)
  - `engine` (`"deep"`, `"fast"`, or `"research"`, default `"deep"`)
    - Standard engines (`"fast"`, `"deep"`) run Web Search (Serper) + Groq/Gemini synthesis completely unchanged.
    - `"research"` (**Heravia Research (Graph + Drift)**) bypasses Serper/Groq/Gemini entirely, running local ChromaDB + Neo4j AuraDB Graph-RAG (`src/research_adapter.py`), emitting `searching` -> `fusing` -> `done` with `research_telemetry` (`zrr`, `oss_ratio` normalized in `[0.0, 1.0]`, and `dev_entropy` in bits) plus per-card `research_meta` (`ACTIVE` / `STALE` / `ZOMBIE`, `drift_score`).
- `POST /api/research/detour`: Pillar 3 counterfactual Neo4j AuraDB traversal returning active `1-hop Direct` (`ALTERNATIVE_TO`) and `2-hop Task Equivalent` (`SOLVES -> Task`) replacements with shared ecosystem integrations and `open_source_only` filtering.
- `POST /api/research/refresh`: Invalidates the cached Neo4j graph metadata and research query cache cleanly.
  - `filters` (array or comma-separated list of `"free"`, `"opensource"`, `"api"`)
  - `category` (optional: `""`, `"Coding"`, `"Writing"`, `"Image & Video"`, `"Research"`, `"Productivity"`)
- Emitted SSE event stages:
  - `deep` mode: `searching` -> `drafting` (parallel 3-model fan-out with per-model progress `completed`/`total`) -> `fusing` (strict structured JSON fusion + URL grounding) -> `done` (or `error`)
  - `fast` mode: `searching` -> `drafting` (single fast model) -> `done` (or `error`)
  - `searching` and `done` events include `effective_query`, `rewritten`, and `timings.t_rewrite_ms` when multi-turn context triggers follow-up query rewriting.
  - `done` events also include structured card fields inside `snippets` and normalized `followups` suggestions (2-3 pills, backfilling static fallbacks `"Compare top 2"`, `"Filter to free tier"`, `"Show API docs"` when model follow-ups are sparse or in `fast` mode).
  - UI controls support one-click follow-up chip submission, 2-3 tool side-by-side comparison (`Open-Source`, `API`, `Pricing`, `Best For`, `Pros`/`Cons`), and keyboard `Escape` overlay dismissal in priority order (drawer -> filter/settings -> comparison strip -> active stream abort).
  - Cache hits emit a `done` event immediately with `"cached": true`, `followups`, and `timings`.
- Shareable URL State & One-Click Recovery (`GET /`):
  - Bi-directional query parameter sync (`q`, `engine`, `filters`, `category`) with strict server/client whitelisting, control prefilling when `q` is empty, single-execution SSR hydration on load (`no duplicate /api/discover`), URL `?engine=` precedence over `localStorage`, `history.pushState` on searches, `history.replaceState` on control edits or malformed param normalization, and `popstate` Back/Forward replay/landing restoration.
  - `.h-empty` and `.h-error-banner` include one-click `Retry` and deterministic `Broaden filters` recovery actions (strict step-down order: `opensource` -> `api` -> `free` -> `category` -> `fast` to `deep`, hidden once fully broadened), working via both async SSE and no-JS form fallbacks.
- Swappable Persistence, Named Collections & Export (`Heravia/storage.py`):
  - `StorageBackend` Protocol + `SQLiteStorage` (`WAL` mode, foreign keys, parameterized SQL, throttled TTL cleanup) backing multi-turn sessions and named tool collections.
  - Anonymous `heravia_uid` cookie (`HttpOnly`, `SameSite=Lax`, `Secure` when HTTPS or `HERAVIA_COOKIE_SECURE=1`) enforces strict `owner_id` IDOR isolation across all conversations, collections, and exports.
  - Collections API:
    - `GET /api/collections` — list caller's collections and tools
    - `POST /api/collections` — create collection (max 60 chars)
    - `PATCH /api/collections/<id>` — rename owned collection
    - `DELETE /api/collections/<id>` — delete owned collection and items
    - `POST /api/collections/<id>/items` — idempotently add/upsert tool (`UNIQUE(collection_id, canonical_url)`)
    - `DELETE /api/collections/<id>/items/<item_id>` — remove tool from collection
    - `POST /api/collections/migrate-bookmarks` — idempotent first-load migration from `"heravia-bookmarks"` in `localStorage` into `"Saved Tools"`
  - Export API:
    - `GET /api/export/<id>?format=md|json` (optional `type=collection|session`) — returns downloadable escaped Markdown or structured JSON for any caller-owned collection or persisted session.

Environment Variables (`.env` supported automatically at startup; never commit real keys)
- `SERPER_API_KEY`: `<your-serper-api-key>` (required for web search).
- `GROQ_AI_API`: `<your-groq-api-key>` (required for Groq rewrite, draft, and fusion calls).
- `GEMINI_API_KEY`: `<your-gemini-api-key>` (optional; when set, powers parallel third draft via `x-goog-api-key` with automatic fallback to `HERAVIA_DRAFT_SMALL_MODEL`).
- `FLASK_SECRET_KEY`: `<random-session-secret>` (Flask session signing secret).
- `HERAVIA_REWRITE_MODEL`: Follow-up query rewrite model (default: `openai/gpt-oss-20b`).
- `HERAVIA_FAST_MODEL`: Fast engine model (default: `openai/gpt-oss-20b`).
- `HERAVIA_DRAFT_SMALL_MODEL`: Small parallel draft & Gemini-fallback model (default: `openai/gpt-oss-20b`).
- `HERAVIA_DRAFT_LARGE_MODEL`: Large parallel draft model (default: `openai/gpt-oss-120b`).
- `HERAVIA_FUSE_MODEL`: Structured JSON fusion model (default: `openai/gpt-oss-120b`; uses strict `json_schema` on `openai/gpt-oss-*`).
- `HERAVIA_FUSE_REASONING_EFFORT`: Reasoning effort for GPT-OSS fusion (`low`, `medium`, `high`; default: `low`).
- `HERAVIA_FUSE_MAX_TOKENS`: `max_completion_tokens` for GPT-OSS fusion (default: `2048`).
- `HERAVIA_GEMINI_MODEL`: Gemini model used when `GEMINI_API_KEY` is configured (default: `gemini-2.5-flash`).
- `HERAVIA_SERPER_TIMEOUT`: Serper request timeout in seconds (default: `12.0`).
- `HERAVIA_GROQ_TIMEOUT`: Per-call LLM timeout and parallel fan-out deadline in seconds (default: `15.0`).
- `HERAVIA_REWRITE_TIMEOUT`: Fast follow-up query rewrite timeout in seconds (default: `4.0`).
- `HERAVIA_MAX_CONTEXT_TOKENS`: Approximate token cap for multi-turn conversation summary injection (default: `500`).
- `HERAVIA_MAX_CACHE_ENTRIES`: Maximum cached queries kept in LRU+TTL memory cache (default: `128`).
- `HERAVIA_DB_PATH`: SQLite database file path (default: `Heravia/data/heravia.db`; set `:memory:` in isolated unit tests).
- `HERAVIA_SESSION_TTL_DAYS`: Conversation session expiration TTL in days (default: `14`).
- `HERAVIA_COOKIE_SECURE`: Set `1` in production behind HTTPS proxies to force `Secure` on the anonymous `heravia_uid` cookie (default: `0`; also auto-enabled when `request.is_secure` is true).
- `NEO4J_URI`, `NEO4J_DATABASE`, `NEO4J_PASSWORD`, `NEO4J_USERNAME` (optional if matching database): Neo4j AuraDB HTTPS Query API v2 credentials used exclusively by `"research"` engine (`Heravia/src/research_adapter.py`).
- `HERAVIA_CHROMA_PATH`, `HERAVIA_CHROMA_COLLECTION`: Local ChromaDB store path and collection name (defaults: `./chroma_db` / `Heravia/chroma_db`, `heravia_tools`). Optional when `chromadb` is installed locally; omitted safely from `pyproject.toml` to prevent Render OOMs.
- `HERAVIA_RESEARCH_BACKEND`: Candidate retriever backend (`auto` [default], `chroma`, or `lexical`). In `auto` mode, Research Mode uses ChromaDB when installed and automatically falls back to the zero-dependency pure-Python `lexical_bm25` retriever over `Heravia/data/tools_enriched.json` when `chromadb` is absent (e.g., Render Free Tier).
- `HERAVIA_NEO4J_TIMEOUT`, `HERAVIA_RESEARCH_META_TTL`: Neo4j HTTPS timeout (`10.0s`) and metadata cache TTL (`900s`).

Render Deployment
Use the following start command on Render so SSE streaming, thread pools, and nested `Heravia/` paths work cleanly without installing heavy `chromadb`/`onnxruntime` packages:
`gunicorn --chdir Heravia --worker-class gthread --workers 1 --threads 8 --bind 0.0.0.0:$PORT main:app`

Required Render environment variables:
- Research Mode (`Heravia Research (Graph + Drift)`): `NEO4J_URI`, `NEO4J_USERNAME` (e.g., `neo4j` or database instance id), `NEO4J_PASSWORD`, `NEO4J_DATABASE` (plus optional `HERAVIA_RESEARCH_BACKEND=auto`).
- Standard Modes (`Heravia Fast` / `Deep Discovery`): `SERPER_API_KEY`, `GROQ_AI_API`, plus optional `GEMINI_API_KEY`, `FLASK_SECRET_KEY`, and `HERAVIA_COOKIE_SECURE=1`.

Production Gunicorn Recommendation
Because `POST /api/discover` streams long-lived Server-Sent Events responses, sync Gunicorn workers bind one worker process per active stream. In production, configure threaded workers (preserving `.replit` defaults where needed):
`gunicorn --chdir Heravia --worker-class gthread --workers 1 --threads 8 --bind 0.0.0.0:$PORT main:app`

Running Tests
Run the mocked deterministic unit test suite across all Phases 1-6 (no live API keys or dev DB writes required):
`python -m unittest discover -s tests -v`
(Also compatible with `pytest tests/`.)

Development:
Short weekend coding sessions were used to create Heravia while juggling university entrance preparation and long school hours.
Examples of open-source Flask and API usage were used to modify some of the code logic and API integrations.
The project required UI modifications, integration, and customization to meet Heravia's needs.

Credits
Creator: Sreethan CK
ChatGPT helped in debugging.
Inspiration: The need for a simpler and clutter-free way to navigate AI tools.

Disclaimer
Tool recommendations are generated via AI-powered search using publicly available sources. Always verify details on official websites before using any suggested API, platform, or service.
