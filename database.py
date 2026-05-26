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
    "admin_password_hash": "",
}


def hash_password(password: str) -> str:
    salt = "telegram_reposter_salt_123"
    return hashlib.sha256((password + salt).encode("utf-8")).hexdigest()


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
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS forward_rules (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    source_channel TEXT NOT NULL,
                    destination_channel TEXT NOT NULL,
                    posting_delay_minutes INTEGER NOT NULL DEFAULT 5,
                    footer_text TEXT DEFAULT '',
                    replace_rules TEXT DEFAULT '',
                    remove_text TEXT DEFAULT '',
                    append_cta TEXT DEFAULT '',
                    is_active INTEGER DEFAULT 1
                )
                """
            )

            for key, value in DEFAULT_SETTINGS.items():
                connection.execute(
                    "INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)",
                    (key, value),
                )

        # Run migration routines
        self.migrate_legacy_data()
        self.initialize_default_password()

    def initialize_default_password(self) -> None:
        """Ensure admin password hash is set."""
        with self.connect() as connection:
            row = connection.execute(
                "SELECT value FROM settings WHERE key = 'admin_password_hash'"
            ).fetchone()
            if not row or not row["value"]:
                import os
                default_password = os.getenv("ADMIN_PASSWORD", "admin123")
                hashed = hash_password(default_password)
                connection.execute(
                    """
                    INSERT INTO settings (key, value)
                    VALUES ('admin_password_hash', ?)
                    ON CONFLICT(key) DO UPDATE SET value = excluded.value
                    """,
                    (hashed,),
                )

    def migrate_legacy_data(self) -> None:
        """Move single settings structure to forward_rules if present."""
        settings = self.get_settings()
        source = settings.get("source_channel", "").strip()
        dest = settings.get("destination_channel", "").strip()

        if source and dest:
            delay = settings.get("posting_delay_minutes", "5")
            footer = settings.get("footer_text", "")
            replace = settings.get("replace_rules", "")
            remove = settings.get("remove_text", "")
            cta = settings.get("append_cta", "")

            try:
                delay_val = max(0, int(delay))
            except (TypeError, ValueError):
                delay_val = 5

            with self.connect() as connection:
                # Check if this rule already exists
                existing = connection.execute(
                    "SELECT 1 FROM forward_rules WHERE source_channel = ? AND destination_channel = ?",
                    (source, dest),
                ).fetchone()

                if not existing:
                    connection.execute(
                        """
                        INSERT INTO forward_rules (
                            source_channel, destination_channel, posting_delay_minutes,
                            footer_text, replace_rules, remove_text, append_cta, is_active
                        ) VALUES (?, ?, ?, ?, ?, ?, ?, 1)
                        """,
                        (source, dest, delay_val, footer, replace, remove, cta),
                    )

                # Clear old config values so we don't migrate again next time
                connection.execute("UPDATE settings SET value = '' WHERE key = 'source_channel'")
                connection.execute("UPDATE settings SET value = '' WHERE key = 'destination_channel'")

    def seed_channels(self, source_channel: str, destination_channel: str) -> None:
        """Seed initial channels from environment if no forwarding rules exist yet."""
        rules = self.list_rules()
        if not rules and source_channel and destination_channel:
            self.create_rule(
                source_channel=source_channel,
                destination_channel=destination_channel,
                posting_delay_minutes=5,
            )

    def get_settings(self) -> Dict[str, str]:
        with self.connect() as connection:
            rows = connection.execute("SELECT key, value FROM settings").fetchall()

        settings = DEFAULT_SETTINGS.copy()
        settings.update({row["key"]: row["value"] for row in rows})
        return settings

    def get_setting(self, key: str) -> Optional[str]:
        with self.connect() as connection:
            row = connection.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else None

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

    def verify_password(self, password: str) -> bool:
        stored_hash = self.get_setting("admin_password_hash")
        if not stored_hash:
            return False
        return hash_password(password) == stored_hash

    def update_password(self, new_password: str) -> None:
        self.update_settings({"admin_password_hash": hash_password(new_password)})

    # Forwarding Rules CRUD
    def list_rules(self) -> List[Dict[str, Any]]:
        with self.connect() as connection:
            rows = connection.execute("SELECT * FROM forward_rules ORDER BY id ASC").fetchall()
        return [dict(row) for row in rows]

    def list_active_rules(self) -> List[Dict[str, Any]]:
        with self.connect() as connection:
            rows = connection.execute(
                "SELECT * FROM forward_rules WHERE is_active = 1 ORDER BY id ASC"
            ).fetchall()
        return [dict(row) for row in rows]

    def get_rule(self, rule_id: int) -> Optional[Dict[str, Any]]:
        with self.connect() as connection:
            row = connection.execute("SELECT * FROM forward_rules WHERE id = ?", (rule_id,)).fetchone()
        return dict(row) if row else None

    def create_rule(
        self,
        source_channel: str,
        destination_channel: str,
        posting_delay_minutes: int,
        footer_text: str = "",
        replace_rules: str = "",
        remove_text: str = "",
        append_cta: str = "",
        is_active: int = 1,
    ) -> int:
        with self.connect() as connection:
            cursor = connection.execute(
                """
                INSERT INTO forward_rules (
                    source_channel, destination_channel, posting_delay_minutes,
                    footer_text, replace_rules, remove_text, append_cta, is_active
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    source_channel.strip(),
                    destination_channel.strip(),
                    posting_delay_minutes,
                    footer_text,
                    replace_rules,
                    remove_text,
                    append_cta,
                    is_active,
                ),
            )
            return int(cursor.lastrowid)

    def update_rule(self, rule_id: int, data: Dict[str, Any]) -> None:
        allowed_fields = {
            "source_channel",
            "destination_channel",
            "posting_delay_minutes",
            "footer_text",
            "replace_rules",
            "remove_text",
            "append_cta",
            "is_active",
        }

        updates = []
        params = []
        for key, val in data.items():
            if key in allowed_fields:
                updates.append(f"{key} = ?")
                if key == "posting_delay_minutes":
                    try:
                        val = max(0, int(val))
                    except (TypeError, ValueError):
                        val = 5
                elif key == "is_active":
                    try:
                        val = int(val)
                    except (TypeError, ValueError):
                        val = 1
                params.append(val)

        if not updates:
            return

        params.append(rule_id)
        with self.connect() as connection:
            connection.execute(
                f"UPDATE forward_rules SET {', '.join(updates)} WHERE id = ?",
                params,
            )

    def delete_rule(self, rule_id: int) -> None:
        with self.connect() as connection:
            connection.execute("DELETE FROM forward_rules WHERE id = ?", (rule_id,))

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
    def build_message_hash(
        text: str,
        source_channel: str,
        source_message_id: int,
        destination_channel: str = "",
    ) -> str:
        normalized_text = " ".join((text or "").split())
        hash_input = f"{destination_channel}:{normalized_text or f'{source_channel}:{source_message_id}'}"
        return hashlib.sha256(hash_input.encode("utf-8")).hexdigest()


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()
