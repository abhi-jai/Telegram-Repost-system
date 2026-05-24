import asyncio
import logging
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Awaitable, Callable, Optional, TypeVar

from fastapi import FastAPI
from telethon import TelegramClient, events
from telethon.sessions import StringSession

from config import Config
from database import Database


T = TypeVar("T")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger("telegram_reposter")


class RepostService:
    """Keeps FastAPI, Telethon, and SQLite wiring in one simple place."""

    def __init__(self) -> None:
        self.config: Optional[Config] = None
        self.database: Optional[Database] = None
        self.client: Optional[TelegramClient] = None
        self.disconnect_task: Optional[asyncio.Task] = None
        self.started_at: Optional[str] = None

    async def start(self) -> None:
        self.config = Config.from_env()
        self.database = Database(self.config.database_path)
        self.database.setup()

        session = (
            StringSession(self.config.string_session)
            if self.config.string_session
            else self.config.session_name
        )

        self.client = TelegramClient(
            session=session,
            api_id=self.config.api_id,
            api_hash=self.config.api_hash,
        )

        self.register_handlers()

        logger.info("Connecting Telegram client")
        await self.client.start()

        self.started_at = datetime.now(timezone.utc).isoformat()
        self.disconnect_task = asyncio.create_task(self.wait_until_disconnected())

        logger.info("Telegram auto repost system is running")
        logger.info("Source channel: %s", self.config.source_channel)
        logger.info("Destination channel: %s", self.config.destination_channel)

    async def stop(self) -> None:
        if self.disconnect_task:
            self.disconnect_task.cancel()

        if self.client and self.client.is_connected():
            logger.info("Disconnecting Telegram client")
            await self.client.disconnect()

    async def wait_until_disconnected(self) -> None:
        if not self.client:
            return

        try:
            await self.client.disconnected
        except asyncio.CancelledError:
            pass

    def register_handlers(self) -> None:
        if not self.client or not self.config or not self.database:
            raise RuntimeError("Service must be configured before registering handlers")

        @self.client.on(events.NewMessage(chats=self.config.source_channel))
        async def handle_new_message(event) -> None:
            await self.handle_new_message(event)

    async def handle_new_message(self, event) -> None:
        if not self.client or not self.config or not self.database:
            logger.error("Service is not ready yet")
            return

        message = event.message
        text = message.message or ""
        message_hash = self.database.build_message_hash(
            text=text,
            source_channel=self.config.source_channel,
            source_message_id=message.id,
        )

        if self.database.is_duplicate(message_hash):
            logger.info("Skipping duplicate message %s", message.id)
            return

        links = self.database.extract_links(text)
        timestamp = datetime.now(timezone.utc).isoformat()

        try:
            await retry(lambda: repost_message(self.client, self.config, message))
            self.database.save_message(message_hash, links, timestamp)
            logger.info("Reposted message %s successfully", message.id)
        except Exception as error:
            logger.error(
                "Failed to repost message %s: %s",
                message.id,
                error,
                exc_info=True,
            )

    def status(self) -> dict:
        is_connected = bool(self.client and self.client.is_connected())

        return {
            "service": "telegram-auto-reposter",
            "telegram_connected": is_connected,
            "started_at": self.started_at,
            "source_channel": self.config.source_channel if self.config else None,
            "destination_channel": self.config.destination_channel if self.config else None,
        }


service = RepostService()


async def retry(
    action: Callable[[], Awaitable[T]],
    attempts: int = 3,
    delay_seconds: int = 5,
) -> T:
    """Run an async action with a small retry delay for temporary Telegram errors."""
    last_error: Optional[Exception] = None

    for attempt in range(1, attempts + 1):
        try:
            return await action()
        except Exception as error:
            last_error = error
            logger.warning(
                "Attempt %s/%s failed: %s",
                attempt,
                attempts,
                error,
                exc_info=True,
            )

            if attempt < attempts:
                await asyncio.sleep(delay_seconds)

    raise RuntimeError("All retry attempts failed") from last_error


def add_footer(text: str, footer: str) -> str:
    """Append the footer while keeping empty captions valid."""
    clean_text = text.strip()

    if clean_text:
        return f"{clean_text}\n\n{footer}"

    return footer


async def repost_message(client: TelegramClient, config: Config, message) -> None:
    """Send text or media messages to the destination channel."""
    text = message.message or ""
    repost_text = add_footer(text, config.footer)

    if message.media:
        # Telethon keeps images, videos, and documents in message.media.
        await client.send_file(
            config.destination_channel,
            file=message.media,
            caption=repost_text,
        )
    else:
        await client.send_message(config.destination_channel, repost_text)


@asynccontextmanager
async def lifespan(app: FastAPI):
    await service.start()
    try:
        yield
    finally:
        await service.stop()


app = FastAPI(
    title="Telegram Auto Reposter",
    description="FastAPI service that reposts Telegram channel messages using Telethon.",
    version="1.0.0",
    lifespan=lifespan,
)


@app.get("/")
async def root() -> dict:
    return {
        "message": "Telegram Auto Reposter is running",
        "status_url": "/status",
        "docs_url": "/docs",
    }


@app.get("/health")
async def health() -> dict:
    return {"ok": True}


@app.get("/status")
async def status() -> dict:
    return service.status()
