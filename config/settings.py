"""
Centralized application configuration loaded from environment variables.
Keeps model names, limits, security settings, and storage paths in one place.
"""

import os
from dataclasses import dataclass, field
from dotenv import load_dotenv

load_dotenv()


def _parse_csv(value: str, default: list[str]) -> list[str]:
    if not value:
        return default
    return [item.strip() for item in value.split(",") if item.strip()]


@dataclass
class Settings:
    # LLM configuration
    google_api_key: str = os.getenv("GOOGLE_API_KEY", "").strip()
    gemini_model: str = os.getenv("GEMINI_MODEL", "gemini-3.6-flash").strip()
    llm_timeout_seconds: int = int(os.getenv("LLM_TIMEOUT_SECONDS", "90"))
    llm_temperature: float = float(os.getenv("LLM_TEMPERATURE", "0.2"))

    # Storage paths
    db_path: str = os.getenv("DB_PATH", "news_lens.db")
    chroma_path: str = os.getenv("CHROMA_PATH", "chroma_db")

    # Ingestion & RAG limits
    max_news_results: int = int(os.getenv("MAX_NEWS_RESULTS", "15"))
    max_reddit_results: int = int(os.getenv("MAX_REDDIT_RESULTS", "8"))
    max_reddit_comments: int = int(os.getenv("MAX_REDDIT_COMMENTS", "5"))
    chunk_size: int = int(os.getenv("CHUNK_SIZE", "900"))
    chunk_overlap: int = int(os.getenv("CHUNK_OVERLAP", "150"))
    chunks_per_answer: int = int(os.getenv("CHUNKS_PER_ANSWER", "10"))
    chunks_per_outlet: int = int(os.getenv("CHUNKS_PER_OUTLET", "3"))

    # Security & rate limiting
    max_query_length: int = int(os.getenv("MAX_QUERY_LENGTH", "500"))
    max_chat_message_length: int = int(os.getenv("MAX_CHAT_MESSAGE_LENGTH", "1500"))
    max_history_turns: int = int(os.getenv("MAX_HISTORY_TURNS", "8"))
    rate_limit_requests: int = int(os.getenv("RATE_LIMIT_REQUESTS", "30"))
    rate_limit_window_seconds: int = int(os.getenv("RATE_LIMIT_WINDOW_SECONDS", "60"))
    allowed_origins: list[str] = field(
        default_factory=lambda: _parse_csv(
            os.getenv("ALLOWED_ORIGINS", ""),
            [
                "http://127.0.0.1:8000",
                "http://localhost:8000",
                "http://127.0.0.1:3000",
                "http://localhost:3000",
                "http://127.0.0.1:5173",
                "http://localhost:5173",
            ],
        )
    )

    # Reddit User-Agent (Reddit requires a descriptive non-generic User-Agent)
    reddit_user_agent: str = os.getenv(
        "REDDIT_USER_AGENT",
        "NewsLensUnbiasedBot/1.0 (educational unbiased news aggregator)",
    )


settings = Settings()
