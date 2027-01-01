"""
News Lens API & Chatbot Server.

Serves:
- Friendly web chatbot UI at `/`
- Unified chatbot endpoints under `/api/*` (query understanding, multi-platform
  News + Reddit ingestion, unbiased synthesis, bias audit, grounded follow-up Q&A)
- Security middleware: rate limiting, defensive HTTP headers, input guardrails,
  and restricted CORS.

Run:
    uvicorn api:app --reload
"""

import json
from pathlib import Path
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from config.settings import settings
from ingestion.aggregator import ingest_multi_platform
from ingestion.news_search import search_news
from rag.chat import chat_once, chat_with_citations
from rag.compare_chain import compare as compare_fn
from rag.explain_chain import compute_coverage_stats, explain as explain_fn
from rag.llm_client import is_llm_configured
from rag.query_analyzer import analyze_user_input
from rag.vector_store import index_query
from scraping.article_scraper import scrape_article
from security.guardrails import validate_user_input
from security.rate_limiter import (
    RateLimitMiddleware,
    SecurityHeadersMiddleware,
    SlidingWindowRateLimiter,
)
from storage.db import (
    add_chat_message,
    delete_topic,
    get_articles_for_query,
    get_chat_history,
    get_topic,
    get_topic_by_query,
    init_db,
    list_topics,
    save_article,
    save_topic_brief,
    save_topic_compare,
    upsert_topic,
)

BASE_DIR = Path(__file__).resolve().parent
FRONTEND_DIR = BASE_DIR / "frontend"

app = FastAPI(title="News Lens Unbiased Chatbot API", version="1.0")

# Security & CORS middleware
rate_limiter = SlidingWindowRateLimiter(
    max_requests=settings.rate_limit_requests,
    window_seconds=settings.rate_limit_window_seconds,
)
app.add_middleware(RateLimitMiddleware, limiter=rate_limiter)
app.add_middleware(SecurityHeadersMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins,
    allow_methods=["GET", "POST", "DELETE"],
    allow_headers=["Content-Type"],
)

init_db()

if FRONTEND_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static")


# ---------- Request Schemas ----------

class InvestigateRequest(BaseModel):
    user_input: str = Field(..., min_length=1, max_length=1000)
    include_reddit: bool = True
    force_refetch: bool = False
    max_news: int = Field(default=15, ge=3, le=25)
    max_reddit: int = Field(default=8, ge=0, le=15)


class TopicChatRequest(BaseModel):
    topic_id: str
    question: str = Field(..., min_length=1, max_length=2000)


class SearchRequest(BaseModel):
    query: str
    max_results: int = 15
    force_refetch: bool = False
    include_reddit: bool = True


class QueryRequest(BaseModel):
    query: str


class ChatTurn(BaseModel):
    question: str
    answer: str


class ChatRequest(BaseModel):
    query: str
    question: str
    history: list[ChatTurn] = []


# ---------- UI & Health ----------

@app.get("/", include_in_schema=False)
def serve_frontend():
    index_file = FRONTEND_DIR / "index.html"
    if index_file.exists():
        return FileResponse(str(index_file))
    return {"status": "ok", "service": "News Lens API", "docs": "/docs"}


@app.get("/api/health")
def api_health():
    return {
        "status": "ok",
        "service": "News Lens Unbiased Chatbot",
        "llm_configured": is_llm_configured(),
        "model": settings.gemini_model,
        "platforms": ["Google News RSS", "Direct Outlet RSS", "Reddit"],
        "security": {
            "prompt_injection_guardrails": True,
            "ssrf_protection": True,
            "rate_limiting": f"{settings.rate_limit_requests} req/{settings.rate_limit_window_seconds}s",
        },
    }


# ---------- Unified Chatbot Endpoints ----------

@app.get("/api/topics")
def api_list_topics():
    topics = list_topics(limit=30)
    cleaned = []
    for t in topics:
        cleaned.append({
            "topic_id": t["topic_id"],
            "query": t["query"],
            "user_input": t["user_input"],
            "topic_title": t["topic_title"],
            "article_count": t["article_count"],
            "message_count": t["message_count"],
            "created_at": t["created_at"],
            "updated_at": t["updated_at"],
        })
    return {"topics": cleaned}


@app.get("/api/topics/{topic_id}")
def api_get_topic(topic_id: str):
    topic = get_topic(topic_id)
    if not topic:
        raise HTTPException(status_code=404, detail="Topic not found.")

    articles = get_articles_for_query(topic["query"], only_successful=True)
    brief = None
    if topic.get("brief_json"):
        try:
            brief = json.loads(topic["brief_json"])
        except json.JSONDecodeError:
            brief = None

    compare_data = None
    if topic.get("compare_json"):
        try:
            compare_data = json.loads(topic["compare_json"])
        except json.JSONDecodeError:
            compare_data = None

    messages = get_chat_history(topic_id)
    coverage = compute_coverage_stats(articles) if articles else None

    return {
        "topic": {
            "topic_id": topic["topic_id"],
            "query": topic["query"],
            "user_input": topic["user_input"],
            "topic_title": topic["topic_title"],
            "created_at": topic["created_at"],
            "updated_at": topic["updated_at"],
        },
        "brief": brief,
        "compare": compare_data,
        "coverage_stats": coverage,
        "messages": messages,
    }


@app.delete("/api/topics/{topic_id}")
def api_delete_topic(topic_id: str):
    deleted = delete_topic(topic_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="Topic not found.")
    return {"deleted": True, "topic_id": topic_id}


@app.post("/api/investigate")
def api_investigate(req: InvestigateRequest):
    """
    Main chatbot entry point:
    1. Security validation + natural query understanding.
    2. Multi-platform ingestion (Google News + Direct RSS + Reddit).
    3. Vector indexing + unbiased synthesis + cross-platform bias audit.
    4. Persists topic and opening conversation turn.
    """
    analysis = analyze_user_input(req.user_input, has_active_topic=False)
    if analysis.get("blocked"):
        return {
            "status": "blocked",
            "message": analysis.get("reason"),
            "risk_flags": analysis.get("risk_flags", []),
        }

    intent = analysis.get("intent")
    if intent == "greeting_or_help":
        return {
            "status": "assistant_reply",
            "intent": "greeting_or_help",
            "message": (
                "Hello! I'm **News Lens**, an unbiased multi-platform news chatbot.\n\n"
                "Tell me whatever you remember or heard about a news story—even just a rough description—"
                "and I will:\n"
                "1. Fetch coverage across diverse news outlets and **Reddit** discussions.\n"
                "2. Check framing and bias across platforms.\n"
                "3. Give you an **unbiased summary** (neither in support nor against).\n"
                "4. Let you ask **follow-up and counter-questions** (like *'What was the government's stand?'* or *'What did critics argue?'*)."
            ),
        }

    if intent == "off_topic":
        return {
            "status": "assistant_reply",
            "intent": "off_topic",
            "message": (
                "I'm specialized in researching news events, public policy, and current affairs across news outlets and Reddit. "
                "Please share a news topic or event you'd like me to investigate!"
            ),
        }

    search_query = analysis["search_query"]
    topic_title = analysis["topic_title"]

    existing_articles = get_articles_for_query(search_query, only_successful=True)
    data_source = "cache"
    if not existing_articles or req.force_refetch:
        ingest_summary = ingest_multi_platform(
            search_query,
            topic_key=search_query,
            max_news=req.max_news,
            max_reddit=req.max_reddit,
            include_reddit=req.include_reddit,
        )
        data_source = "fresh"
        existing_articles = get_articles_for_query(search_query, only_successful=True)
        if not existing_articles:
            raise HTTPException(
                status_code=404,
                detail=(
                    f"Could not retrieve readable articles or Reddit discussions for '{search_query}'. "
                    "Try rephrasing with clearer keywords (event, person, or place)."
                ),
            )

    topic = upsert_topic(
        query=search_query,
        user_input=req.user_input,
        topic_title=topic_title,
    )

    index_query(search_query)

    # Reuse cached brief if cache hit and brief already exists (unless force_refetch)
    brief = None
    if data_source == "cache" and topic.get("brief_json") and not req.force_refetch:
        try:
            brief = json.loads(topic["brief_json"])
        except json.JSONDecodeError:
            brief = None

    if brief is None:
        brief = explain_fn(search_query)
        if "error" not in brief:
            save_topic_brief(topic["topic_id"], brief)

    # Record initial user prompt in chat history if thread is new
    history = get_chat_history(topic["topic_id"])
    if not history:
        add_chat_message(topic["topic_id"], "user", req.user_input)
        summary_msg = brief.get("summary") or brief.get("error") or "Unbiased news brief generated."
        add_chat_message(topic["topic_id"], "assistant", summary_msg)
        history = get_chat_history(topic["topic_id"])

    coverage = brief.get("coverage_stats") or compute_coverage_stats(existing_articles)

    return {
        "status": "ready",
        "source": data_source,
        "topic": {
            "topic_id": topic["topic_id"],
            "query": topic["query"],
            "user_input": topic["user_input"],
            "topic_title": topic["topic_title"],
        },
        "brief": brief,
        "coverage_stats": coverage,
        "messages": history,
    }


@app.post("/api/chat")
def api_chat(req: TopicChatRequest):
    """
    Follow-up & counter-question Q&A grounded in the active topic's News + Reddit sources.
    """
    topic = get_topic(req.topic_id)
    if not topic:
        raise HTTPException(status_code=404, detail="Topic session not found.")

    existing = get_articles_for_query(topic["query"], only_successful=True)
    if not existing:
        raise HTTPException(status_code=404, detail="No stored articles for this topic.")

    index_query(topic["query"])
    history = get_chat_history(req.topic_id)

    result = chat_with_citations(
        question=req.question,
        original_query=topic["query"],
        history=history,
    )

    if not result.get("blocked"):
        add_chat_message(req.topic_id, "user", req.question)
        add_chat_message(req.topic_id, "assistant", result["answer"], citations=result["citations"])

    return {
        "topic_id": req.topic_id,
        "question": req.question,
        "answer": result["answer"],
        "citations": result["citations"],
        "blocked": result.get("blocked", False),
    }


@app.post("/api/topics/{topic_id}/compare")
def api_compare_topic(topic_id: str):
    topic = get_topic(topic_id)
    if not topic:
        raise HTTPException(status_code=404, detail="Topic not found.")

    if topic.get("compare_json"):
        try:
            return json.loads(topic["compare_json"])
        except json.JSONDecodeError:
            pass

    result = compare_fn(topic["query"])
    if "error" in result:
        raise HTTPException(status_code=502, detail=result["error"])

    save_topic_compare(topic_id, result)
    return result


# ---------- Legacy / Direct Endpoints (kept backwards-compatible + secured) ----------

@app.post("/search")
def search_endpoint(req: SearchRequest):
    guard = validate_user_input(req.query, max_length=settings.max_query_length, field_name="query")
    if not guard.allowed:
        raise HTTPException(status_code=400, detail=guard.reason)

    clean_query = guard.sanitized_text
    existing = get_articles_for_query(clean_query, only_successful=True)
    if existing and not req.force_refetch:
        return {
            "query": clean_query,
            "source": "cache",
            "article_count": len(existing),
            "articles": [
                {
                    "platform": a.get("platform", "news"),
                    "outlet": a["outlet"],
                    "title": a["title"],
                    "url": a["url"],
                }
                for a in existing
            ],
        }

    summary = ingest_multi_platform(
        clean_query,
        max_news=req.max_results,
        include_reddit=req.include_reddit,
    )
    if summary["stored_count"] == 0:
        raise HTTPException(status_code=404, detail="No readable articles found for this query.")

    return {
        "query": clean_query,
        "source": "fresh",
        "article_count": summary["stored_count"],
        "articles": summary["articles"],
    }


@app.post("/explain")
def explain_endpoint(req: QueryRequest):
    guard = validate_user_input(req.query, max_length=settings.max_query_length, field_name="query")
    if not guard.allowed:
        raise HTTPException(status_code=400, detail=guard.reason)

    existing = get_articles_for_query(guard.sanitized_text, only_successful=True)
    if not existing:
        raise HTTPException(status_code=404, detail="No stored articles for this query. Call /search first.")

    index_query(guard.sanitized_text)
    result = explain_fn(guard.sanitized_text)
    if "error" in result:
        raise HTTPException(status_code=502, detail=result["error"])
    return result


@app.post("/chat")
def chat_endpoint(req: ChatRequest):
    q_guard = validate_user_input(req.query, max_length=settings.max_query_length, field_name="query")
    if not q_guard.allowed:
        raise HTTPException(status_code=400, detail=q_guard.reason)

    existing = get_articles_for_query(q_guard.sanitized_text, only_successful=True)
    if not existing:
        raise HTTPException(status_code=404, detail="No stored articles for this query. Call /search first.")

    index_query(q_guard.sanitized_text)
    history_dicts = [{"question": t.question, "answer": t.answer} for t in req.history]
    res = chat_with_citations(req.question, q_guard.sanitized_text, history_dicts)
    if res.get("blocked"):
        raise HTTPException(status_code=400, detail=res["answer"])
    return {
        "query": q_guard.sanitized_text,
        "question": req.question,
        "answer": res["answer"],
        "citations": res["citations"],
    }


@app.post("/compare")
def compare_endpoint(req: QueryRequest):
    guard = validate_user_input(req.query, max_length=settings.max_query_length, field_name="query")
    if not guard.allowed:
        raise HTTPException(status_code=400, detail=guard.reason)

    existing = get_articles_for_query(guard.sanitized_text, only_successful=True)
    if not existing:
        raise HTTPException(status_code=404, detail="No stored articles for this query. Call /search first.")

    result = compare_fn(guard.sanitized_text)
    if "error" in result:
        raise HTTPException(status_code=502, detail=result["error"])
    return result
