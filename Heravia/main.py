from flask import Flask, render_template, request, session, redirect, url_for, send_from_directory
import requests
import os
import json
import time
import uuid
import re
from urllib.parse import urlparse

cache = {}
conversations = {}
CACHE_EXPIRY_SECONDS = 3600

app = Flask(__name__)
app.secret_key = os.environ.get('FLASK_SECRET_KEY', 'change-this-secret')
SERPER_API_KEY = os.environ.get('SERPER_API_KEY')
GROQ_API_KEY = os.environ.get('GROQ_AI_API')

# Maximum recent history entries shown in navigation drawer
MAX_HISTORY = 12
MAX_TURNS_PER_CONVERSATION = 20

FILTER_QUERY_TERMS = {
    'free': 'free tier OR free',
    'opensource': 'open source',
    'api': 'API',
}


def _extract_domain(url):
    try:
        host = urlparse(url).netloc.lower()
        return host[4:] if host.startswith("www.") else host
    except Exception:
        return ""


def _enrich_snippet(item):
    """Extract clean display fields strictly from real Serper response data."""
    url = item.get("link", "")
    raw_title = item.get("title", "").strip()
    snippet = item.get("snippet", "").strip()
    domain = _extract_domain(url)

    # Split "Tool Name - Tagline" or "Tool Name | Tagline" cleanly if present
    name = raw_title
    tagline = ""
    for sep in (" — ", " – ", " - ", " | ", ": "):
        if sep in raw_title:
            parts = raw_title.split(sep, 1)
            if len(parts[0].strip()) >= 2 and len(parts[1].strip()) >= 4:
                name = parts[0].strip()
                tagline = parts[1].strip()
                break

    # Derive factual tags strictly from returned item metadata / URL / snippet
    tags = []
    lower_url = url.lower()
    lower_text = f"{raw_title} {snippet}".lower()
    if "github.com" in domain or "gitlab.com" in domain or "open source" in lower_text or "open-source" in lower_text:
        tags.append("Open Source")
    if "/api" in lower_url or " api" in lower_text or "api " in lower_text:
        tags.append("API")
    if "/docs" in lower_url or "documentation" in lower_text:
        tags.append("Docs")

    attributes = item.get("attributes") if isinstance(item.get("attributes"), dict) else {}
    pricing = item.get("price") or attributes.get("Pricing") or attributes.get("Price") or ""
    if not pricing and "free tier" in lower_text:
        pricing = "Free tier mentioned"
    elif not pricing and re.search(r'\bfree\b', lower_text) and ("open source" in lower_text or "github.com" in domain):
        pricing = "Free"

    sitelinks = item.get("sitelinks") if isinstance(item.get("sitelinks"), list) else []
    features = [s.get("title", "").strip() for s in sitelinks[:3] if isinstance(s, dict) and s.get("title")]

    return {
        "title": raw_title or domain or url,
        "name": name or raw_title or domain,
        "tagline": tagline,
        "url": url,
        "domain": domain,
        "snippet": snippet,
        "pricing": str(pricing).strip() if pricing else "",
        "tags": tags[:3],
        "features": features,
    }


def serper_search(query, num=3):
    if not SERPER_API_KEY:
        return []
    url = "https://google.serper.dev/search"
    headers = {
        "X-API-KEY": SERPER_API_KEY,
        "Content-Type": "application/json"
    }
    try:
        resp = requests.post(url, headers=headers, json={"q": query}, timeout=12)
    except requests.RequestException:
        return []

    results = []
    if resp.status_code == 200:
        json_data = resp.json()
        for item in json_data.get("organic", [])[:num]:
            results.append(_enrich_snippet(item))
    return results


def ask_groq_mistral(question, snippets):
    if not GROQ_API_KEY:
        return "Error: GROQ_AI_API key is not configured."
    context = "\n".join([f"{i+1}. {s['snippet']}" for i, s in enumerate(snippets)])
    prompt = f"""Given the web information below, answer the user's question clearly and concisely. Dont use any text formatting. If the information is not available, say "I could not find the website you are looking for". Do not make up answers. If the question is not related to the web information, say "I cannot answer that question". If possible mention the pro's and con's of the website. Compare the website with other websites if possible. Don't make answers confusing to humans.
    Question: {question}
    Web info:
    {context}
    Answer:"""
    headers = {
        "Authorization": f"Bearer {GROQ_API_KEY}",
        "Content-Type": "application/json"
    }
    payload = {
        "model": "compound-beta",
        "messages": [
            {"role": "system", "content": "You are a helpful AI assistant."},
            {"role": "user", "content": prompt}
        ],
        "temperature": 0.2,
        "max_tokens": 256
    }
    try:
        response = requests.post(
            "https://api.groq.com/openai/v1/chat/completions",
            headers=headers,
            json=payload,
            timeout=20
        )
    except requests.RequestException as exc:
        return f"Error: Network request failed — {exc}"
    if response.status_code == 200:
        return response.json()["choices"][0]["message"]["content"]
    return f"Error: {response.status_code} — {response.text}"


def ask_groq_lama(question, snippets):
    if not GROQ_API_KEY:
        return "Error: GROQ_AI_API key is not configured."
    context = "\n".join([f"{i+1}. {s['snippet']}" for i, s in enumerate(snippets)])
    prompt = f"""Given the web information below, answer the user's question clearly and concisely. Dont use any text formatting. If the information is not available, say "I could not find the website you are looking for". Do not make up answers. If the question is not related to the web information, say "I cannot answer that question". If possible mention the pro's and con's of the website. Compare the website with other websites if possible. Don't make answers confusing to humans.
Question: {question}
Web info:
{context}
Answer:"""
    headers = {
        "Authorization": f"Bearer {GROQ_API_KEY}",
        "Content-Type": "application/json"
    }
    payload = {
        "model": "llama3.1-8b-instant",
        "messages": [
            {"role": "system", "content": "You are a helpful AI assistant."},
            {"role": "user", "content": prompt}
        ],
        "temperature": 0.2,
        "max_tokens": 256
    }
    try:
        response = requests.post(
            "https://api.groq.com/openai/v1/chat/completions",
            headers=headers,
            json=payload,
            timeout=20
        )
    except requests.RequestException as exc:
        return f"Error: Network request failed — {exc}"
    if response.status_code == 200:
        return response.json()["choices"][0]["message"]["content"]
    return f"Error: {response.status_code} — {response.text}"


def ask_groq_gpt(question):
    if not GROQ_API_KEY:
        return "Error: GROQ_AI_API key is not configured."
    prompt = f"""Answer the user's question clearly and concisely. Dont use any text formatting. If the information is not available, say "I could not find the website you are looking for". Do not make up answers. If the question is not related to the web information, say "I cannot answer that question". If possible mention the pro's and con's of the website. Compare the website with other websites if possible. Don't make answers confusing to humans.
Question: {question}
Answer:"""
    headers = {
        "Authorization": f"Bearer {GROQ_API_KEY}",
        "Content-Type": "application/json"
    }
    payload = {
        "model": "openai/gpt-oss-120b",
        "messages": [
            {"role": "system", "content": "You are a helpful AI assistant."},
            {"role": "user", "content": prompt}
        ],
        "temperature": 0.2,
        "max_tokens": 256
    }
    try:
        response = requests.post(
            "https://api.groq.com/openai/v1/chat/completions",
            headers=headers,
            json=payload,
            timeout=20
        )
    except requests.RequestException as exc:
        return f"Error: Network request failed — {exc}"
    if response.status_code == 200:
        return response.json()["choices"][0]["message"]["content"]
    return f"Error: {response.status_code} — {response.text}"


def ask_groq_llama_fuse(question, mistral_ans, llama_ans, gpt_ans):
    if not GROQ_API_KEY:
        return "Fusion Error: GROQ_AI_API key is not configured."
    prompt = f"""You are an expert assistant. You are given a question and three draft answers by different AI models. Your task is to fuse them into one concise, accurate, and helpful answer. Do not repeat anything. Preserve clarity and don't invent facts. Reply with the fused answer only.

Question: {question}

Groq's Answer:
{mistral_ans}

LLaMA 3's Answer:
{llama_ans}

GPT's Answer:
{gpt_ans}

Fused Answer:"""

    headers = {
        "Authorization": f"Bearer {GROQ_API_KEY}",
        "Content-Type": "application/json"
    }
    payload = {
        "model": "meta-llama/llama-4-maverick-17b-128e-instruct",
        "messages": [
            {"role": "system", "content": "You are an expert at merging model responses into one."},
            {"role": "user", "content": prompt}
        ],
        "max_tokens": 256
    }
    try:
        response = requests.post(
            "https://api.groq.com/openai/v1/chat/completions",
            headers=headers,
            json=payload,
            timeout=20
        )
    except requests.RequestException as exc:
        return f"Fusion Error: Network request failed — {exc}"
    if response.status_code == 200:
        return response.json()["choices"][0]["message"]["content"]
    return f"Fusion Error: {response.status_code} — {response.text}"


def get_cached_response(cache_key):
    entry = cache.get(cache_key)
    if entry:
        timestamp, data = entry
        if time.time() - timestamp < CACHE_EXPIRY_SECONDS:
            return data
        del cache[cache_key]
    return None


def set_cache(cache_key, answer, snippets):
    cache[cache_key] = (time.time(), {"answer": answer, "snippets": snippets})


def _get_sid():
    sid = session.get('sid')
    if not sid:
        sid = uuid.uuid4().hex
        session['sid'] = sid
    return sid


def add_to_history(question):
    """Add a query to the session-based search history."""
    history = session.get('history', [])
    history = [h for h in history if h.get('query') != question]
    history.insert(0, {'query': question})
    session['history'] = history[:MAX_HISTORY]


def get_history(current_question=""):
    """Get history with the current query marked active."""
    history = session.get('history', [])
    return [
        {'query': item['query'], 'active': item['query'] == current_question}
        for item in history if item.get('query')
    ]


def _build_search_query(question, filters, category):
    parts = [question.strip()]
    for f in filters:
        term = FILTER_QUERY_TERMS.get(f)
        if term and term.lower() not in question.lower():
            parts.append(term)
    if category and category.lower() not in ('all', ''):
        parts.append(f"{category} AI tools")
    return " ".join(p for p in parts if p)


def _run_discovery(question, engine="deep", filters=None, category=""):
    filters = filters or []
    search_query = _build_search_query(question, filters, category)
    cache_key = f"{engine}|{category}|{'+'.join(sorted(filters))}|{question.strip()}"

    cached = get_cached_response(cache_key)
    if cached:
        return cached["snippets"], cached["answer"]

    snippets, answer = [], ""
    if search_query:
        result_count = 3 if engine == "fast" else 6
        snippets = serper_search(search_query, num=result_count)

    if snippets:
        if engine == "fast":
            answer = ask_groq_mistral(search_query, snippets).strip()
        else:
            answer1 = ask_groq_mistral(search_query, snippets)
            answer2 = ask_groq_lama(search_query, snippets)
            answer3 = ask_groq_gpt(search_query)
            fused_answer = ask_groq_llama_fuse(search_query, answer1, answer2, answer3)
            answer = fused_answer.strip()
        set_cache(cache_key, answer, snippets)
    else:
        answer = "No search results found."

    return snippets, answer


@app.route("/favicon.ico")
def favicon():
    return send_from_directory(
        os.path.join(app.root_path, "static", "brand"),
        "favicon.ico",
        mimetype="image/vnd.microsoft.icon",
    )


@app.route("/", methods=["GET", "POST"])
def index():
    sid = _get_sid()
    if request.method == "POST":
        question = request.form.get("question", "")
        raw_filters = request.form.get("filters", "")
        filters = [f.strip() for f in raw_filters.split(",") if f.strip() in FILTER_QUERY_TERMS]
        category = request.form.get("category", "").strip()
        engine = request.form.get("engine", "deep").strip()
        if engine not in ("fast", "deep"):
            engine = "deep"

        snippets, answer = _run_discovery(question, engine=engine, filters=filters, category=category)

        if question.strip():
            add_to_history(question.strip())
            turns = conversations.setdefault(sid, [])
            turns.append({
                "question": question.strip(),
                "answer": answer,
                "snippets": snippets,
                "filters": filters,
                "category": category,
                "engine": engine,
            })
            conversations[sid] = turns[-MAX_TURNS_PER_CONVERSATION:]

        return render_template(
            "index.html",
            answer=answer,
            snippets=snippets,
            question=question,
            turns=conversations.get(sid, []),
            history=get_history(question.strip()),
            active_filters=filters,
            active_category=category,
            engine=engine,
        )

    # Reset conversation cleanly on New Discovery (?new=1)
    if request.args.get("new") == "1":
        conversations.pop(sid, None)
        return redirect(url_for("index"))

    # Load a past query from history drawer (?q=...)
    history_query = request.args.get("q", "").strip()
    if history_query:
        engine = request.args.get("engine", "fast")
        if engine not in ("fast", "deep"):
            engine = "fast"
        snippets, answer = _run_discovery(history_query, engine=engine)
        add_to_history(history_query)
        conversations[sid] = [{
            "question": history_query,
            "answer": answer,
            "snippets": snippets,
            "filters": [],
            "category": "",
            "engine": engine,
        }]
        return render_template(
            "index.html",
            answer=answer,
            snippets=snippets,
            question=history_query,
            turns=conversations[sid],
            history=get_history(history_query),
            active_filters=[],
            active_category="",
            engine=engine,
        )

    # Landing state when visiting / directly
    conversations.pop(sid, None)
    return render_template(
        "index.html",
        answer=None,
        snippets=[],
        question="",
        turns=[],
        history=get_history(),
        active_filters=[],
        active_category="",
        engine="fast",
    )


if __name__ == "__main__":
    app.run(debug=True)
