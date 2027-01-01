# News Lens — Unbiased Multi-Platform News Chatbot

An end-to-end RAG-powered news chatbot that lets you describe whatever you remember or heard about a news event, fetches coverage across **news platforms + Reddit**, audits framing bias across outlets, synthesizes a strictly neutral summary (neither in support nor against), and lets you ask grounded follow-up and counter-questions with inline source citations.

## Key Features
- **Natural Query Understanding (`rag/query_analyzer.py`)**: Converts free-form descriptions into clean, neutral search queries and routes intent (`news_search`, `follow_up`, `greeting_or_help`, `off_topic`).
- **Multi-Platform Ingestion (`ingestion/aggregator.py`)**: Concurrently searches Google News RSS, direct outlet RSS feeds, and **Reddit** (posts + top community comments), deduplicates results, and scrapes full article text concurrently.
- **Dedicated System Prompts (`prompts/system_prompts.py`)**: Enforces neutral journalistic wording, strict grounding in retrieved sources, and separation between verified facts, disputed claims, and Reddit community reactions.
- **Security & Guardrails (`security/`)**:
  - Input validation & direct prompt-injection / jailbreak detection (`security/guardrails.py`)
  - Indirect prompt-injection sanitization for scraped articles & Reddit comments + XML boundary isolation
  - SSRF URL validation before scraping external links (`security/url_validator.py`)
  - Per-IP sliding-window rate limiting & defensive HTTP headers (`security/rate_limiter.py`)
  - XSS-safe Markdown & URL rendering in the web UI
- **Persistent Sessions (`storage/db.py`)**: Saves investigated topics, cached neutral briefs, and chat histories in SQLite.
- **Friendly Web Chatbot UI (`frontend/`)**: Interactive tabs for *Unbiased Brief*, *Bias Audit*, *Facts & Glossary*, and *Sources*, plus suggested counter-questions and clickable citations.

## Setup & Run

1. Create and activate a virtual environment, then install dependencies:
   ```bash
   python -m venv .venv
   # Windows PowerShell:
   .\.venv\Scripts\Activate.ps1
   pip install -r requirements.txt
   ```

2. Configure your Gemini API key:
   ```bash
   copy .env.example .env
   # Edit .env and set GOOGLE_API_KEY=...
   ```

3. Start the web chatbot UI & API:
   ```bash
   uvicorn api:app --reload
   ```
   Open `http://127.0.0.1:8000` in your browser (interactive Swagger docs are at `http://127.0.0.1:8000/docs`).

4. Or run the interactive CLI chatbot:
   ```bash
   python main.py
   ```

5. Run automated tests:
   ```bash
   pytest -v
   ```
