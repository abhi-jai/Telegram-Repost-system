import logging
import os
from datetime import datetime
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, Form, Request, Response
from fastapi.responses import HTMLResponse, RedirectResponse, JSONResponse
from fastapi.templating import Jinja2Templates
from starlette.status import HTTP_303_SEE_OTHER

from bot import TelegramRepostBot
from config import Config
from database import Database


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
)
logger = logging.getLogger("telegram_reposter")


config = Config.from_env()
database = Database(config.database_path)
database.setup()
database.seed_channels(config.source_channel, config.destination_channel)

bot = TelegramRepostBot(config, database)

app = FastAPI(title="Telegram Repost Dashboard")

templates = Jinja2Templates(directory="templates")


def should_start_bot() -> bool:
    """Avoid duplicate bot threads when uvicorn reload is active."""
    if os.getenv("DISABLE_BOT", "").lower() in {"1", "true", "yes"}:
        return False

    return True


if should_start_bot():
    bot.start_background()


@app.get("/", response_class=HTMLResponse)
async def home(request: Request):
    stats = database.stats()
    recent_posts = database.list_posts(limit=8)
    settings = database.get_settings()

    return templates.TemplateResponse(
        "dashboard.html",
        {
            "request": request,
            "active_page": "dashboard",
            "title": "Dashboard",
            "stats": stats,
            "recent_posts": recent_posts,
            "settings": settings,
            "bot_status": bot.status(),
        },
    )


@app.get("/recent", response_class=HTMLResponse)
async def recent_posts(request: Request):
    return templates.TemplateResponse(
        "posts.html",
        {
            "request": request,
            "active_page": "recent",
            "title": "Recent Posts",
            "posts": database.list_posts(limit=100),
        },
    )


@app.get("/pending", response_class=HTMLResponse)
async def pending_posts(request: Request):
    return templates.TemplateResponse(
        "posts.html",
        {
            "request": request,
            "active_page": "pending",
            "title": "Pending Posts",
            "posts": database.list_posts(status="pending", limit=100),
        },
    )


@app.get("/logs", response_class=HTMLResponse)
async def posted_logs(request: Request):
    return templates.TemplateResponse(
        "posts.html",
        {
            "request": request,
            "active_page": "logs",
            "title": "Posted Logs",
            "posts": database.list_posts(limit=150),
        },
    )


@app.get("/settings", response_class=HTMLResponse)
async def settings_get(request: Request):
    return templates.TemplateResponse(
        "settings.html",
        {
            "request": request,
            "active_page": "settings",
            "title": "Settings",
            "settings": database.get_settings(),
        },
    )


@app.post("/settings")
async def settings_post(
    posting_delay_minutes: str = Form(default="5"),
    footer_text: str = Form(default=""),
    source_channel: str = Form(default=""),
    destination_channel: str = Form(default=""),
    replace_rules: str = Form(default=""),
    remove_text: str = Form(default=""),
    append_cta: str = Form(default=""),
):
    database.update_settings(
        {
            "posting_delay_minutes": posting_delay_minutes,
            "footer_text": footer_text,
            "source_channel": source_channel,
            "destination_channel": destination_channel,
            "replace_rules": replace_rules,
            "remove_text": remove_text,
            "append_cta": append_cta,
        }
    )
    return RedirectResponse(url="/settings", status_code=HTTP_303_SEE_OTHER)


@app.get("/health", response_class=JSONResponse)
async def health():
    return {"ok": True}


@app.get("/status", response_class=JSONResponse)
async def status():
    return {
        "service": "telegram-repost-dashboard",
        "bot": bot.status(),
        "stats": database.stats(),
        "settings": database.get_settings(),
    }


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=int(os.getenv("PORT", "8000")))
