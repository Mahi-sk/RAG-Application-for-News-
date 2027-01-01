# News Lens — Unbiased Multi-Platform News RAG Chatbot

**Technical README (AI Features, Architecture, Guardrails & Testing)**  
Repository: https://github.com/Mahi-sk/RAG-Application-for-News-  
Author: Mahendra Khillare  
Role: AI Engineer Intern – Content Engine (dubdub)

---

## 1. Project Overview

News Lens is an end-to-end Retrieval-Augmented Generation (RAG) news chatbot. A user can type a vague memory or question about any news event (for example, *"I heard something about farmers protesting near Delhi"*), and the app searches multiple news outlets **and** Reddit, scrapes full article text, checks how different sources frame the story, and returns a neutral summary with inline source citations.

Users can then ask follow-up or counter-questions grounded strictly in the collected articles and community threads, instead of relying on the LLM's memory alone.

## 2. How the AI Pipeline Works

```
1. User Input      : Free-form news description or follow-up question
2. Safety & Intent : Input checks + prompt-injection filter + neutral search query extraction
3. Data Gathering  : Fetch Google News RSS, direct outlet RSS, and Reddit in parallel + scrape text
4. Balanced RAG    : Sentence-aware chunking -> MiniLM embeddings -> ChromaDB (capped per outlet)
5. LLM Synthesis   : Neutral brief + parallel positive/negative framing comparison + follow-up Q&A
6. Output & Store  : Secret-leak check, inline citations, and SQLite topic/chat persistence
```

## 3. Key AI Features (Explained Simply)

### Natural Query Understanding & Intent Routing (`rag/query_analyzer.py`)
Users rarely type clean search keywords. This step checks input safety, detects intent (`news_search`, `follow_up`, `greeting_or_help`, or `off_topic`), and turns vague descriptions into clean, neutral search queries. If no API key is set, it falls back cleanly to a rule-based extractor instead of crashing.

### Multi-Platform Ingestion (`ingestion/aggregator.py`)
Runs three searches concurrently — Google News RSS, direct news-outlet RSS feeds, and Reddit (posts plus top comments) — removes duplicate URLs/titles, scrapes full article bodies in parallel, and stores them in SQLite.

### Balanced RAG Retrieval (`rag/vector_store.py`)
Long articles are split along sentence boundaries (`900` characters per chunk with `150` characters overlap) so meaning isn't cut mid-sentence. Chunks are embedded locally with `all-MiniLM-L6-v2` and stored in **ChromaDB** with metadata (`platform`, `outlet`, `govt_stance`, `editorial_lean`).  
When retrieving context, **no single outlet is allowed to dominate**: the retriever caps chunks per source (`2` for chat, `3` for briefs) and interleaves results round-robin across outlets and Reddit so the LLM always sees diverse viewpoints.

### Neutral Brief & Parallel Framing Comparison (`rag/explain_chain.py`, `rag/compare_chain.py`)
- **Unbiased Brief:** Separates agreed-upon facts, disputed claims, and Reddit community reactions while reporting platform/stance coverage counts.
- **Side-by-Side Comparison:** Uses LangChain `RunnableParallel` to extract **positive/supportive** and **negative/critical** arguments in parallel from up to 15 articles, noting tone and wording differences alongside shared ground.

### Conversation-Aware Follow-Up Chat (`rag/chat.py`)
Short follow-ups like *"What was the government stand on it?"* can fail vector search on their own. News Lens rewrites the search query by combining the active topic, the previous user turn, and the new question before querying ChromaDB, then wraps retrieved passages inside `<retrieved_sources>` XML tags and returns clickable citations.

### AI Security & Guardrails (`security/`)
Because the app reads untrusted web pages and Reddit comments, it includes several safety layers:
- **Direct prompt-injection checks:** Blocks inputs trying to override instructions, hijack roles, spoof XML delimiters, or leak API keys/system prompts.
- **Indirect prompt-injection cleanup:** Strips fake prompt markers and override lines from scraped articles and Reddit text before passing them to Gemini.
- **SSRF URL validation & rate limiting:** Validates external URLs before scraping, enforces per-IP sliding-window rate limits, and scrubs API keys out of LLM outputs.

## 4. Improvements Made & How It Is Tested

- **Diverse sources over top-k similarity:** Plain top-k vector search often pulled many chunks from one heavily repeated article. Round-robin balanced retrieval across outlets and Reddit gives fairer coverage.
- **Sentence-aware chunking with overlap:** Keeps paragraphs readable and prevents losing context across chunk borders.
- **Parallel comparison:** Running positive and negative framing calls with `RunnableParallel` cuts wait time compared to running them sequentially.
- **Rule-based fallback & error safety:** Query parsing still works without an LLM key, and malformed URLs or injection strings are blocked early.
- **Automated test suite (`tests/`):** Includes **15 pytest tests** covering security guardrails (`test_security.py`, 7 tests), FastAPI endpoints (`test_api.py`, 4 tests), and Reddit + balanced RAG behavior (`test_reddit_and_rag.py`, 4 tests).

## 5. AI Technology Choices

| Part | What Was Used | Why |
|---|---|---|
| LLM orchestration | LangChain + Gemini (`ChatGoogleGenerativeAI`) | Clean system messages, parallel chains, low temp (`0.2`) |
| Embeddings | `sentence-transformers` (`all-MiniLM-L6-v2`) | Fast local embeddings with zero extra API cost |
| Vector store | ChromaDB (persistent local storage) | Simple metadata filtering by topic and outlet |
| Data & API | FastAPI + SQLite + `trafilatura` + `feedparser` | Caches topics/briefs and serves web UI + API together |
| Testing & safety | `pytest` + custom guardrails module | Protects against bad URLs, leaks, and prompt injection |

## 6. Known Limitations & Next Steps

- **Hosting requirements:** `sentence-transformers` (PyTorch) + ChromaDB + SQLite exceed Vercel's serverless Python size limit (~250 MB). A `Dockerfile` and `.dockerignore` are included for container hosting (e.g., Hugging Face Spaces Docker with 16 GB free RAM or Railway).
- **Live evaluation benchmarks:** Current tests verify code, API routes, and security rules. A strong next step is adding a labeled set of real news queries to score neutrality, citation accuracy, and factual grounding across prompt versions.
- **Stance metadata:** Outlet stance labels are static reference tags; combining them with article-level framing checks would handle stories where an outlet takes an unexpected position.
- **Caching & scaling:** Move SQLite + local ChromaDB to hosted Postgres/pgvector if multiple users share the same server.

## 7. Running Locally

```bash
python -m venv .venv
.\.venv\Scripts\Activate.ps1   # Windows PowerShell
pip install -r requirements.txt
copy .env.example .env         # Add GOOGLE_API_KEY=...
uvicorn api:app --reload       # Open http://127.0.0.1:8000
pytest -v                      # Run automated tests
```
