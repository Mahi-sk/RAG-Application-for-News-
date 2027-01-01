"""
Step 3: Persistent SQLite storage for topics, multi-platform articles/Reddit posts,
and chatbot conversation history.
"""

from datetime import datetime, timezone
import hashlib
import json
import sqlite3
import uuid

from config.settings import settings

DB_PATH = settings.db_path


def get_connection(db_path: str | None = None):
    conn = sqlite3.connect(db_path or settings.db_path)
    conn.row_factory = sqlite3.Row
    return conn


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def init_db(db_path: str | None = None):
    """Create tables and apply safe additive migrations if needed."""
    conn = get_connection(db_path)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS articles (
            id TEXT PRIMARY KEY,
            query TEXT NOT NULL,
            platform TEXT DEFAULT 'news',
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

    existing_cols = [row[1] for row in conn.execute("PRAGMA table_info(articles)").fetchall()]
    if "stance" not in existing_cols:
        conn.execute("ALTER TABLE articles ADD COLUMN stance TEXT")
    if "platform" not in existing_cols:
        conn.execute("ALTER TABLE articles ADD COLUMN platform TEXT DEFAULT 'news'")

    conn.execute("""
        CREATE TABLE IF NOT EXISTS topics (
            topic_id TEXT PRIMARY KEY,
            query TEXT UNIQUE NOT NULL,
            user_input TEXT,
            topic_title TEXT,
            brief_json TEXT,
            compare_json TEXT,
            created_at TEXT NOT NULL,
            updated_at TEXT NOT NULL
        )
    """)

    conn.execute("""
        CREATE TABLE IF NOT EXISTS chat_messages (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            topic_id TEXT NOT NULL,
            role TEXT NOT NULL,
            content TEXT NOT NULL,
            citations_json TEXT,
            created_at TEXT NOT NULL,
            FOREIGN KEY (topic_id) REFERENCES topics (topic_id) ON DELETE CASCADE
        )
    """)

    conn.execute("CREATE INDEX IF NOT EXISTS idx_articles_query ON articles(query)")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_chat_topic ON chat_messages(topic_id, id)")
    conn.commit()
    conn.close()


def _make_id(query: str, url: str) -> str:
    return hashlib.sha256(f"{query}::{url}".encode()).hexdigest()[:20]


def save_article(query: str, search_result: dict, scrape_result: dict, db_path: str | None = None):
    conn = get_connection(db_path)
    link = search_result.get("link") or scrape_result.get("url") or ""
    article_id = _make_id(query, link)

    conn.execute(
        """
        INSERT OR REPLACE INTO articles
        (id, query, platform, outlet, govt_stance, editorial_lean, stance, title, url, published,
         full_text, scrape_success, scrape_error, scraped_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            article_id,
            query,
            search_result.get("platform", "news"),
            search_result.get("outlet"),
            search_result.get("govt_stance"),
            search_result.get("editorial_lean"),
            None,
            search_result.get("title"),
            link,
            search_result.get("published"),
            scrape_result.get("text"),
            1 if scrape_result.get("success") else 0,
            scrape_result.get("error"),
            _utc_now(),
        ),
    )
    conn.commit()
    conn.close()


def update_stance(article_id: str, stance: str, db_path: str | None = None):
    conn = get_connection(db_path)
    conn.execute("UPDATE articles SET stance = ? WHERE id = ?", (stance, article_id))
    conn.commit()
    conn.close()


def get_articles_for_query(
    query: str,
    only_successful: bool = True,
    db_path: str | None = None,
) -> list[dict]:
    conn = get_connection(db_path)
    sql = "SELECT * FROM articles WHERE query = ?"
    if only_successful:
        sql += " AND scrape_success = 1"
    rows = conn.execute(sql, (query,)).fetchall()
    conn.close()
    return [dict(row) for row in rows]


def upsert_topic(
    query: str,
    user_input: str = "",
    topic_title: str = "",
    db_path: str | None = None,
) -> dict:
    conn = get_connection(db_path)
    now = _utc_now()
    existing = conn.execute("SELECT * FROM topics WHERE query = ?", (query,)).fetchone()
    if existing:
        conn.execute(
            """
            UPDATE topics
            SET user_input = COALESCE(NULLIF(?, ''), user_input),
                topic_title = COALESCE(NULLIF(?, ''), topic_title),
                updated_at = ?
            WHERE topic_id = ?
            """,
            (user_input, topic_title, now, existing["topic_id"]),
        )
        conn.commit()
        row = conn.execute("SELECT * FROM topics WHERE topic_id = ?", (existing["topic_id"],)).fetchone()
        conn.close()
        return dict(row)

    topic_id = uuid.uuid4().hex[:12]
    conn.execute(
        """
        INSERT INTO topics (topic_id, query, user_input, topic_title, brief_json, compare_json, created_at, updated_at)
        VALUES (?, ?, ?, ?, NULL, NULL, ?, ?)
        """,
        (topic_id, query, user_input or query, topic_title or query, now, now),
    )
    conn.commit()
    row = conn.execute("SELECT * FROM topics WHERE topic_id = ?", (topic_id,)).fetchone()
    conn.close()
    return dict(row)


def get_topic(topic_id: str, db_path: str | None = None) -> dict | None:
    conn = get_connection(db_path)
    row = conn.execute("SELECT * FROM topics WHERE topic_id = ?", (topic_id,)).fetchone()
    conn.close()
    return dict(row) if row else None


def get_topic_by_query(query: str, db_path: str | None = None) -> dict | None:
    conn = get_connection(db_path)
    row = conn.execute("SELECT * FROM topics WHERE query = ?", (query,)).fetchone()
    conn.close()
    return dict(row) if row else None


def list_topics(limit: int = 30, db_path: str | None = None) -> list[dict]:
    conn = get_connection(db_path)
    rows = conn.execute(
        """
        SELECT t.*,
               (SELECT COUNT(*) FROM articles a WHERE a.query = t.query AND a.scrape_success = 1) AS article_count,
               (SELECT COUNT(*) FROM chat_messages m WHERE m.topic_id = t.topic_id) AS message_count
        FROM topics t
        ORDER BY t.updated_at DESC
        LIMIT ?
        """,
        (limit,),
    ).fetchall()
    conn.close()
    return [dict(row) for row in rows]


def save_topic_brief(topic_id: str, brief_data: dict, db_path: str | None = None):
    conn = get_connection(db_path)
    conn.execute(
        "UPDATE topics SET brief_json = ?, updated_at = ? WHERE topic_id = ?",
        (json.dumps(brief_data, ensure_ascii=False), _utc_now(), topic_id),
    )
    conn.commit()
    conn.close()


def save_topic_compare(topic_id: str, compare_data: dict, db_path: str | None = None):
    conn = get_connection(db_path)
    conn.execute(
        "UPDATE topics SET compare_json = ?, updated_at = ? WHERE topic_id = ?",
        (json.dumps(compare_data, ensure_ascii=False), _utc_now(), topic_id),
    )
    conn.commit()
    conn.close()


def delete_topic(topic_id: str, db_path: str | None = None) -> bool:
    conn = get_connection(db_path)
    row = conn.execute("SELECT query FROM topics WHERE topic_id = ?", (topic_id,)).fetchone()
    if not row:
        conn.close()
        return False
    query = row["query"]
    conn.execute("DELETE FROM chat_messages WHERE topic_id = ?", (topic_id,))
    conn.execute("DELETE FROM articles WHERE query = ?", (query,))
    conn.execute("DELETE FROM topics WHERE topic_id = ?", (topic_id,))
    conn.commit()
    conn.close()
    return True


def add_chat_message(
    topic_id: str,
    role: str,
    content: str,
    citations: list[dict] | None = None,
    db_path: str | None = None,
):
    conn = get_connection(db_path)
    now = _utc_now()
    conn.execute(
        """
        INSERT INTO chat_messages (topic_id, role, content, citations_json, created_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        (
            topic_id,
            role,
            content,
            json.dumps(citations or [], ensure_ascii=False),
            now,
        ),
    )
    conn.execute("UPDATE topics SET updated_at = ? WHERE topic_id = ?", (now, topic_id))
    conn.commit()
    conn.close()


def get_chat_history(topic_id: str, limit: int = 50, db_path: str | None = None) -> list[dict]:
    conn = get_connection(db_path)
    rows = conn.execute(
        """
        SELECT id, role, content, citations_json, created_at
        FROM chat_messages
        WHERE topic_id = ?
        ORDER BY id ASC
        LIMIT ?
        """,
        (topic_id, limit),
    ).fetchall()
    conn.close()
    messages = []
    for row in rows:
        item = dict(row)
        try:
            item["citations"] = json.loads(item.pop("citations_json") or "[]")
        except json.JSONDecodeError:
            item["citations"] = []
        messages.append(item)
    return messages


if __name__ == "__main__":
    init_db()
    print(f"Database initialized at {settings.db_path}")
