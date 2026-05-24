import hashlib
import json
import re
import sqlite3
from pathlib import Path


LINK_PATTERN = re.compile(r"https?://[^\s<>()]+|t\.me/[^\s<>()]+|@[A-Za-z0-9_]{5,}")


class Database:
    def __init__(self, path: str) -> None:
        self.path = Path(path)

    def connect(self) -> sqlite3.Connection:
        connection = sqlite3.connect(self.path)
        connection.execute("PRAGMA journal_mode=WAL")
        return connection

    def setup(self) -> None:
        """Create the duplicate tracking table automatically."""
        with self.connect() as connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS reposted_messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    text_hash TEXT NOT NULL UNIQUE,
                    extracted_links TEXT NOT NULL,
                    timestamp TEXT NOT NULL
                )
                """
            )

    def is_duplicate(self, text_hash: str) -> bool:
        with self.connect() as connection:
            row = connection.execute(
                "SELECT 1 FROM reposted_messages WHERE text_hash = ? LIMIT 1",
                (text_hash,),
            ).fetchone()

        return row is not None

    def save_message(self, text_hash: str, links: list[str], timestamp: str) -> None:
        with self.connect() as connection:
            connection.execute(
                """
                INSERT OR IGNORE INTO reposted_messages (
                    text_hash,
                    extracted_links,
                    timestamp
                )
                VALUES (?, ?, ?)
                """,
                (text_hash, json.dumps(links), timestamp),
            )

    @staticmethod
    def extract_links(text: str) -> list[str]:
        """Find normal links, Telegram links, and channel/user mentions."""
        return LINK_PATTERN.findall(text or "")

    @staticmethod
    def build_message_hash(text: str, source_channel: str, source_message_id: int) -> str:
        """
        Build a stable duplicate key.

        Text messages are hashed by normalized text. Media-only messages have no text,
        so the source channel and message ID are used to avoid reposting the same media.
        """
        normalized_text = " ".join((text or "").split())

        if normalized_text:
            hash_input = normalized_text
        else:
            hash_input = f"{source_channel}:{source_message_id}"

        return hashlib.sha256(hash_input.encode("utf-8")).hexdigest()
