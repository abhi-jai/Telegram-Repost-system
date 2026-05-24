import asyncio

from telethon import TelegramClient
from telethon.sessions import StringSession

from config import Config


async def main() -> None:
    config = Config.from_env()

    async with TelegramClient(
        StringSession(),
        config.api_id,
        config.api_hash,
    ) as client:
        print("\nCopy this value into Render as STRING_SESSION:\n")
        print(client.session.save())


if __name__ == "__main__":
    asyncio.run(main())
