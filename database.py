import hashlib
import json
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional


LINK_PATTERN = re.compile(r"https?://[^\s<>()]+|t\.me/[^\s<>()]+|@[A-Za-z0-9_]{5,}")


DEFAULT_SETTINGS = {
    "posting_delay_minutes": "5",
    "footer_text": "Join @mychannel",
    "source_channel": "",
    "destination_channel": "",
    "replace_rules": "",
    "remove_text": "",
    "append_cta": "",
}


class Database:
    def __init__(self, path: str) -> None:
        self.path = Path(path)

    def connect(self) -> sqlite3.Connection:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self.path, timeout=30)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA journal_mode=WAL")
        return connection

    def setup(self) -> None:
        """Create app tables automatically."""
        with self.connect() as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS posts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    source_message_id INTEGER NOT NULL,
                    source_channel TEXT NOT NULL,
                    destination_channel TEXT NOT NULL,
                    original_content TEXT NOT NULL,
                    modified_content TEXT NOT NULL,
                    text_hash TEXT NOT NULL UNIQUE,
                    extracted_links TEXT NOT NULL,
                    status TEXT NOT NULL,
                    error_message TEXT,
                    delay_minutes INTEGER NOT NULL,
                    received_at TEXT NOT NULL,
                    scheduled_at TEXT NOT NULL,
                    posted_at TEXT,
                    created_at TEXT NOT NULL
                )
                """
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                )
                """
            )

            for key, value in DEFAULT_SETTINGS.items():
                connection.execute(
                    "INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)",
                    (key, value),
                )

    def seed_channels(self, source_channel: str, destination_channel: str) -> None:
        """Use env channels as defaults when settings are still empty."""
        settings = self.get_settings()

        with self.connect() as connection:
            if not settings.get("source_channel"):
                connection.execute(
                    "UPDATE settings SET value = ? WHERE key = ?",
                    (source_channel, "source_channel"),
                )
            if not settings.get("destination_channel"):
                connection.execute(
                    "UPDATE settings SET value = ? WHERE key = ?",
                    (destination_channel, "destination_channel"),
                )

    def get_settings(self) -> Dict[str, str]:
        with self.connect() as connection:
            rows = connection.execute("SELECT key, value FROM settings").fetchall()

        settings = DEFAULT_SETTINGS.copy()
        settings.update({row["key"]: row["value"] for row in rows})
        return settings

    def update_settings(self, settings: Dict[str, str]) -> None:
        allowed_keys = set(DEFAULT_SETTINGS.keys())

        with self.connect() as connection:
            for key, value in settings.items():
                if key not in allowed_keys:
                    continue
                connection.execute(
                    """
                    INSERT INTO settings (key, value)
                    VALUES (?, ?)
                    ON CONFLICT(key) DO UPDATE SET value = excluded.value
                    """,
                    (key, value),
                )

    def create_pending_post(
        self,
        source_message_id: int,
        source_channel: str,
        destination_channel: str,
        original_content: str,
        modified_content: str,
        text_hash: str,
        links: List[str],
        delay_minutes: int,
        received_at: str,
        scheduled_at: str,
    ) -> Optional[int]:
        now = utc_now()

        try:
            with self.connect() as connection:
                cursor = connection.execute(
                    """
                    INSERT INTO posts (
                        source_message_id,
                        source_channel,
                        destination_channel,
                        original_content,
                        modified_content,
                        text_hash,
                        extracted_links,
                        status,
                        delay_minutes,
                        received_at,
                        scheduled_at,
                        created_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, 'pending', ?, ?, ?, ?)
                    """,
                    (
                        source_message_id,
                        source_channel,
                        destination_channel,
                        original_content,
                        modified_content,
                        text_hash,
                        json.dumps(links),
                        delay_minutes,
                        received_at,
                        scheduled_at,
                        now,
                    ),
                )
                return int(cursor.lastrowid)
        except sqlite3.IntegrityError:
            return None

    def get_post(self, post_id: int) -> Optional[Dict[str, Any]]:
        with self.connect() as connection:
            row = connection.execute("SELECT * FROM posts WHERE id = ?", (post_id,)).fetchone()

        return dict(row) if row else None

    def list_posts(self, status: Optional[str] = None, limit: int = 50) -> List[Dict[str, Any]]:
        with self.connect() as connection:
            if status:
                rows = connection.execute(
                    """
                    SELECT * FROM posts
                    WHERE status = ?
                    ORDER BY created_at DESC
                    LIMIT ?
                    """,
                    (status, limit),
                ).fetchall()
            else:
                rows = connection.execute(
                    "SELECT * FROM posts ORDER BY created_at DESC LIMIT ?",
                    (limit,),
                ).fetchall()

        return [dict(row) for row in rows]

    def list_pending_posts(self) -> List[Dict[str, Any]]:
        return self.list_posts(status="pending", limit=200)

    def mark_posted(self, post_id: int, posted_at: str) -> None:
        with self.connect() as connection:
            connection.execute(
                """
                UPDATE posts
                SET status = 'posted', posted_at = ?, error_message = NULL
                WHERE id = ?
                """,
                (posted_at, post_id),
            )

    def mark_failed(self, post_id: int, error_message: str) -> None:
        with self.connect() as connection:
            connection.execute(
                """
                UPDATE posts
                SET status = 'failed', error_message = ?
                WHERE id = ?
                """,
                (error_message[:1000], post_id),
            )

    def is_duplicate(self, text_hash: str) -> bool:
        with self.connect() as connection:
            row = connection.execute(
                "SELECT 1 FROM posts WHERE text_hash = ? LIMIT 1",
                (text_hash,),
            ).fetchone()

        return row is not None

    def stats(self) -> Dict[str, int]:
        today = datetime.now(timezone.utc).date().isoformat()

        with self.connect() as connection:
            total_posts = connection.execute("SELECT COUNT(*) FROM posts").fetchone()[0]
            pending_posts = connection.execute(
                "SELECT COUNT(*) FROM posts WHERE status = 'pending'"
            ).fetchone()[0]
            failed_posts = connection.execute(
                "SELECT COUNT(*) FROM posts WHERE status = 'failed'"
            ).fetchone()[0]
            posted_today = connection.execute(
                """
                SELECT COUNT(*) FROM posts
                WHERE status = 'posted' AND substr(posted_at, 1, 10) = ?
                """,
                (today,),
            ).fetchone()[0]

        return {
            "total_posts": total_posts,
            "posted_today": posted_today,
            "pending_posts": pending_posts,
            "failed_posts": failed_posts,
        }

    @staticmethod
    def extract_links(text: str) -> List[str]:
        return LINK_PATTERN.findall(text or "")

    @staticmethod
    def build_message_hash(text: str, source_channel: str, source_message_id: int) -> str:
        normalized_text = " ".join((text or "").split())
        hash_input = normalized_text or f"{source_channel}:{source_message_id}"
        return hashlib.sha256(hash_input.encode("utf-8")).hexdigest()


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()
