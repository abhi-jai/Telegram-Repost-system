import os
from dataclasses import dataclass
from typing import Optional

from dotenv import load_dotenv


@dataclass(frozen=True)
class Config:
    api_id: int
    api_hash: str
    source_channel: str
    destination_channel: str
    string_session: Optional[str] = None
    database_path: str = "database.db"
    session_name: str = "telegram_reposter"
    flask_secret_key: str = "change-me"

    @classmethod
    def from_env(cls) -> "Config":
        load_dotenv()

        api_id = os.getenv("API_ID")
        api_hash = os.getenv("API_HASH")
        source_channel = os.getenv("SOURCE_CHANNEL")
        destination_channel = os.getenv("DESTINATION_CHANNEL")

        missing = [
            name
            for name, value in {
                "API_ID": api_id,
                "API_HASH": api_hash,
                "SOURCE_CHANNEL": source_channel,
                "DESTINATION_CHANNEL": destination_channel,
            }.items()
            if not value
        ]

        if missing:
            raise ValueError(f"Missing required environment variables: {', '.join(missing)}")

        try:
            parsed_api_id = int(api_id)
        except ValueError as error:
            raise ValueError("API_ID must be a number") from error

        return cls(
            api_id=parsed_api_id,
            api_hash=api_hash,
            source_channel=source_channel,
            destination_channel=destination_channel,
            string_session=os.getenv("STRING_SESSION"),
            database_path=os.getenv("DATABASE_PATH", cls.database_path),
            session_name=os.getenv("SESSION_NAME", cls.session_name),
            flask_secret_key=os.getenv("FLASK_SECRET_KEY", cls.flask_secret_key),
        )
