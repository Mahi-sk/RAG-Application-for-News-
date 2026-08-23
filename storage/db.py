"""
Step 3: persistent storage for search results + scraped article text.
Uses SQLite - a single local file, no server needed.
"""

import sqlite3
import hashlib
from datetime import datetime, timezone

DB_PATH = "news_lens.db"


def get_connection():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    """Create the articles table if it doesn't exist yet. Safe to call every run."""
    conn = get_connection()
    conn.execute("""
        CREATE TABLE IF NOT EXISTS articles (
            id TEXT PRIMARY KEY,
            query TEXT NOT NULL,
            outlet TEXT,
            govt_stance TEXT,
            editorial_lean TEXT,
            stance TEXT,
            title TEXT,
            url TEXT,
            published TEXT,
            full_text TEXT,
            scrape_success INTEGER,
            scrape_error TEXT,
            scraped_at TEXT
        )
    """)
    # For anyone with an older DB file created before the `stance` column
    # existed, add it if missing rather than forcing a fresh DB.
    existing_cols = [row[1] for row in conn.execute("PRAGMA table_info(articles)").fetchall()]
    if "stance" not in existing_cols:
        conn.execute("ALTER TABLE articles ADD COLUMN stance TEXT")
    conn.commit()
    conn.close()


def _make_id(url: str) -> str:
    return hashlib.sha256(url.encode()).hexdigest()[:16]


def save_article(query: str, search_result: dict, scrape_result: dict):
    conn = get_connection()
    article_id = _make_id(search_result["link"])

    conn.execute("""
        INSERT OR REPLACE INTO articles
        (id, query, outlet, govt_stance, editorial_lean, stance, title, url, published,
         full_text, scrape_success, scrape_error, scraped_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        article_id,
        query,
        search_result.get("outlet"),
        search_result.get("govt_stance"),
        search_result.get("editorial_lean"),
        None,  # stance filled in later by stance_tagger.py
        search_result.get("title"),
        search_result.get("link"),
        search_result.get("published"),
        scrape_result.get("text"),
        1 if scrape_result.get("success") else 0,
        scrape_result.get("error"),
        datetime.now(timezone.utc).isoformat(),
    ))
    conn.commit()
    conn.close()


def update_stance(article_id: str, stance: str):
    """Set the favorable/critical/neutral stance for one article, post-scrape."""
    conn = get_connection()
    conn.execute("UPDATE articles SET stance = ? WHERE id = ?", (stance, article_id))
    conn.commit()
    conn.close()


def get_articles_for_query(query: str, only_successful: bool = True) -> list[dict]:
    conn = get_connection()
    sql = "SELECT * FROM articles WHERE query = ?"
    if only_successful:
        sql += " AND scrape_success = 1"
    rows = conn.execute(sql, (query,)).fetchall()
    conn.close()
    return [dict(row) for row in rows]


if __name__ == "__main__":
    init_db()
    print(f"Database initialized at {DB_PATH}")