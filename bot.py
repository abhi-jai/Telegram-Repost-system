import asyncio
import logging
import os
import threading
from datetime import datetime, timedelta, timezone
from typing import Awaitable, Callable, Optional, TypeVar

from telethon import TelegramClient, events
from telethon.sessions import StringSession

from config import Config
from database import Database, utc_now


T = TypeVar("T")
logger = logging.getLogger("telegram_reposter.bot")


class TelegramRepostBot:
    """Runs Telethon in a background thread while Flask serves the dashboard."""

    def __init__(self, config: Config, database: Database) -> None:
        self.config = config
        self.database = database
        self.client: Optional[TelegramClient] = None
        self.loop: Optional[asyncio.AbstractEventLoop] = None
        self.thread: Optional[threading.Thread] = None
        self.started_at: Optional[str] = None
        self.last_error: Optional[str] = None

    def start_background(self) -> None:
        if self.thread and self.thread.is_alive():
            return

        self.thread = threading.Thread(target=self._run_loop, daemon=True)
        self.thread.start()

    def _run_loop(self) -> None:
        self.loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self.loop)
        try:
            self.loop.run_until_complete(self.start())
            self.loop.run_forever()
        except Exception as error:
            self.last_error = str(error)
            logger.error("Telegram bot failed to start: %s", error, exc_info=True)

    async def start(self) -> None:
        if not self.config.string_session and os.getenv("RENDER", "").lower() in {
            "true",
            "1",
            "yes",
        }:
            raise ValueError(
                "STRING_SESSION is required on Render. Run generate_session.py locally "
                "and paste the value into your Render environment variables."
            )

        session = (
            StringSession(self.config.string_session)
            if self.config.string_session
            else self.config.session_name
        )

        self.client = TelegramClient(session, self.config.api_id, self.config.api_hash)
        self.register_handlers()

        logger.info("Connecting Telegram client")
        await self.client.start()
        self.started_at = utc_now()

        for post in self.database.list_pending_posts():
            self.schedule_post(post["id"], post["scheduled_at"])

        logger.info("Telegram bot started")

    def register_handlers(self) -> None:
        if not self.client:
            raise RuntimeError("Telegram client is not ready")

        @self.client.on(events.NewMessage())
        async def handle_new_message(event) -> None:
            await self.handle_new_message(event)

    async def handle_new_message(self, event) -> None:
        rules = self.database.list_active_rules()
        if not rules:
            return

        message = event.message
        original_text = message.message or ""
        links = self.database.extract_links(original_text)

        for rule in rules:
            source_channel = rule["source_channel"].strip()
            if not await self.is_source_message(event, source_channel):
                continue

            destination_channel = rule["destination_channel"].strip()
            text_hash = self.database.build_message_hash(
                text=original_text,
                source_channel=source_channel,
                source_message_id=message.id,
                destination_channel=destination_channel,
            )

            if self.database.is_duplicate(text_hash):
                logger.info(
                    "Skipping duplicate message %s for destination %s",
                    message.id,
                    destination_channel,
                )
                continue

            delay_minutes = rule["posting_delay_minutes"]
            scheduled_at = (
                datetime.now(timezone.utc) + timedelta(minutes=delay_minutes)
            ).isoformat()
            modified_text = modify_content(original_text, rule)

            post_id = self.database.create_pending_post(
                source_message_id=message.id,
                source_channel=source_channel,
                destination_channel=destination_channel,
                original_content=original_text,
                modified_content=modified_text,
                text_hash=text_hash,
                links=links,
                delay_minutes=delay_minutes,
                received_at=utc_now(),
                scheduled_at=scheduled_at,
            )

            if not post_id:
                logger.info(
                    "Message %s was already stored for destination %s",
                    message.id,
                    destination_channel,
                )
                continue

            logger.info(
                "Queued message %s as post %s for destination %s",
                message.id,
                post_id,
                destination_channel,
            )
            self.schedule_post(post_id, scheduled_at)

    async def is_source_message(self, event, source_channel: str) -> bool:
        if not source_channel:
            return False

        source = source_channel.strip()
        chat = await event.get_chat()

        if source.lstrip("-").isdigit():
            return str(event.chat_id) == source

        username = getattr(chat, "username", None)
        if username:
            return username.lower() == source.lstrip("@").lower()

        return False

    def schedule_post(self, post_id: int, scheduled_at: str) -> None:
        if not self.loop:
            return

        self.loop.call_soon_threadsafe(
            lambda: asyncio.create_task(self.process_post_after_delay(post_id, scheduled_at))
        )

    async def process_post_after_delay(self, post_id: int, scheduled_at: str) -> None:
        delay_seconds = seconds_until(scheduled_at)
        if delay_seconds > 0:
            await asyncio.sleep(delay_seconds)

        await self.process_post(post_id)

    async def process_post(self, post_id: int) -> None:
        if not self.client:
            return

        post = self.database.get_post(post_id)
        if not post or post["status"] != "pending":
            return

        try:
            async def send() -> None:
                message = await self.client.get_messages(
                    post["source_channel"],
                    ids=post["source_message_id"],
                )

                if not message:
                    raise RuntimeError("Source message no longer exists")

                if message.media:
                    await self.client.send_file(
                        post["destination_channel"],
                        file=message.media,
                        caption=post["modified_content"],
                    )
                else:
                    await self.client.send_message(
                        post["destination_channel"],
                        post["modified_content"],
                    )

            await retry(send)
            self.database.mark_posted(post_id, utc_now())
            logger.info("Posted delayed post %s", post_id)
        except Exception as error:
            self.last_error = str(error)
            self.database.mark_failed(post_id, str(error))
            logger.error("Failed to post %s: %s", post_id, error, exc_info=True)

    def status(self) -> dict:
        connected = bool(self.client and self.client.is_connected())
        return {
            "telegram_connected": connected,
            "started_at": self.started_at,
            "last_error": self.last_error,
        }


async def retry(
    action: Callable[[], Awaitable[T]],
    attempts: int = 3,
    delay_seconds: int = 5,
) -> T:
    last_error: Optional[Exception] = None

    for attempt in range(1, attempts + 1):
        try:
            return await action()
        except Exception as error:
            last_error = error
            logger.warning("Attempt %s/%s failed: %s", attempt, attempts, error)
            if attempt < attempts:
                await asyncio.sleep(delay_seconds)

    raise RuntimeError("All retry attempts failed") from last_error


def modify_content(text: str, settings: dict) -> str:
    modified = text or ""

    for line in settings.get("replace_rules", "").splitlines():
        if "=" not in line:
            continue
        old, new = line.split("=", 1)
        modified = modified.replace(old.strip(), new.strip())

    for line in settings.get("remove_text", "").splitlines():
        unwanted = line.strip()
        if unwanted:
            modified = modified.replace(unwanted, "")

    parts = [modified.strip()]

    append_cta = settings.get("append_cta", "").strip()
    footer = settings.get("footer_text", "").strip()

    if append_cta:
        parts.append(append_cta)
    if footer:
        parts.append(footer)

    return "\n\n".join(part for part in parts if part)


def seconds_until(iso_timestamp: str) -> float:
    try:
        scheduled = datetime.fromisoformat(iso_timestamp)
    except ValueError:
        return 0

    if scheduled.tzinfo is None:
        scheduled = scheduled.replace(tzinfo=timezone.utc)

    return max(0.0, (scheduled - datetime.now(timezone.utc)).total_seconds())


def safe_int(value: str, default: int) -> int:
    try:
        return max(0, int(value))
    except (TypeError, ValueError):
        return default
