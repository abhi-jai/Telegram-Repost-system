import logging
import os
from typing import Optional

import uvicorn
from fastapi import FastAPI, Request, Form, Depends, HTTPException, status
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from starlette.middleware.sessions import SessionMiddleware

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


def should_start_bot() -> bool:
    if os.getenv("DISABLE_BOT", "").lower() in {"1", "true", "yes"}:
        return False
    return True


if should_start_bot():
    bot.start_background()

app = FastAPI(title="Telegram Repost Dashboard")

# Render sets RENDER=true; use secure session cookies in production
_is_production = os.getenv("RENDER", "").lower() in {"true", "1", "yes"} or os.getenv(
    "ENVIRONMENT", ""
).lower() == "production"
app.add_middleware(
    SessionMiddleware,
    secret_key=config.flask_secret_key,
    https_only=_is_production,
    same_site="lax",
)

templates = Jinja2Templates(directory="templates")


# Helpers for flash messages and rendering
def flash(request: Request, message: str, category: str = "success") -> None:
    request.session["flash_messages"] = request.session.get("flash_messages", []) + [(category, message)]


def render_template(template_name: str, request: Request, context: dict) -> HTMLResponse:
    flash_messages = request.session.pop("flash_messages", [])
    full_context = {
        "request": request,
        "get_flashed_messages": lambda with_categories=True: flash_messages,
        "url_for": lambda name, **path_params: request.url_for(name, **path_params),
        **context,
    }
    return templates.TemplateResponse(template_name, full_context)


# Auth Dependency/Helper
def is_authenticated(request: Request) -> bool:
    return request.session.get("logged_in") is True


# Routes
@app.get("/login", name="login")
async def login_get(request: Request):
    if is_authenticated(request):
        return RedirectResponse(url="/", status_code=303)
    return render_template("login.html", request, {"title": "Login"})


@app.post("/login", name="login_post")
async def login_post(request: Request, password: str = Form(...)):
    if database.verify_password(password):
        request.session["logged_in"] = True
        flash(request, "Logged in successfully.", "success")
        return RedirectResponse(url="/", status_code=303)

    flash(request, "Invalid password.", "error")
    return RedirectResponse(url="/login", status_code=303)


@app.get("/logout", name="logout")
async def logout(request: Request):
    request.session.clear()
    return RedirectResponse(url="/login", status_code=303)


@app.get("/", name="home")
async def home(request: Request):
    if not is_authenticated(request):
        return RedirectResponse(url="/login", status_code=303)

    stats = database.stats()
    recent_posts = database.list_posts(limit=8)
    active_rules_count = len(database.list_active_rules())

    return render_template(
        "dashboard.html",
        request,
        {
            "active_page": "dashboard",
            "title": "Dashboard",
            "stats": stats,
            "recent_posts": recent_posts,
            "active_rules_count": active_rules_count,
            "bot_status": bot.status(),
        },
    )


@app.get("/recent", name="recent_posts")
async def recent_posts(request: Request):
    if not is_authenticated(request):
        return RedirectResponse(url="/login", status_code=303)

    return render_template(
        "posts.html",
        request,
        {
            "active_page": "recent",
            "title": "Recent Posts",
            "posts": database.list_posts(limit=100),
        },
    )


@app.get("/pending", name="pending_posts")
async def pending_posts(request: Request):
    if not is_authenticated(request):
        return RedirectResponse(url="/login", status_code=303)

    return render_template(
        "posts.html",
        request,
        {
            "active_page": "pending",
            "title": "Pending Posts",
            "posts": database.list_posts(status="pending", limit=100),
        },
    )


@app.get("/logs", name="posted_logs")
async def posted_logs(request: Request):
    if not is_authenticated(request):
        return RedirectResponse(url="/login", status_code=303)

    return render_template(
        "posts.html",
        request,
        {
            "active_page": "logs",
            "title": "Posted Logs",
            "posts": database.list_posts(limit=150),
        },
    )


@app.get("/settings", name="settings")
async def settings_get(request: Request):
    if not is_authenticated(request):
        return RedirectResponse(url="/login", status_code=303)

    rules = database.list_rules()
    edit_id = request.query_params.get("edit")
    edit_rule = None

    if edit_id:
        try:
            edit_rule = database.get_rule(int(edit_id))
        except (ValueError, TypeError):
            pass

    return render_template(
        "settings.html",
        request,
        {
            "active_page": "settings",
            "title": "Settings",
            "rules": rules,
            "edit_rule": edit_rule,
        },
    )


@app.post("/settings/rule/add")
async def add_rule(
    request: Request,
    source_channel: str = Form(...),
    destination_channel: str = Form(...),
    posting_delay_minutes: int = Form(5),
    footer_text: str = Form(""),
    replace_rules: str = Form(""),
    remove_text: str = Form(""),
    append_cta: str = Form(""),
    is_active: Optional[str] = Form(None),
):
    if not is_authenticated(request):
        return RedirectResponse(url="/login", status_code=303)

    active_val = 1 if is_active == "1" or is_active == "on" else 0

    database.create_rule(
        source_channel=source_channel,
        destination_channel=destination_channel,
        posting_delay_minutes=posting_delay_minutes,
        footer_text=footer_text,
        replace_rules=replace_rules,
        remove_text=remove_text,
        append_cta=append_cta,
        is_active=active_val,
    )

    flash(request, "Forwarding rule added successfully.", "success")
    return RedirectResponse(url="/settings", status_code=303)


@app.post("/settings/rule/{rule_id}/edit")
async def edit_rule(
    request: Request,
    rule_id: int,
    source_channel: str = Form(...),
    destination_channel: str = Form(...),
    posting_delay_minutes: int = Form(5),
    footer_text: str = Form(""),
    replace_rules: str = Form(""),
    remove_text: str = Form(""),
    append_cta: str = Form(""),
    is_active: Optional[str] = Form(None),
):
    if not is_authenticated(request):
        return RedirectResponse(url="/login", status_code=303)

    active_val = 1 if is_active == "1" or is_active == "on" else 0

    database.update_rule(
        rule_id,
        {
            "source_channel": source_channel,
            "destination_channel": destination_channel,
            "posting_delay_minutes": posting_delay_minutes,
            "footer_text": footer_text,
            "replace_rules": replace_rules,
            "remove_text": remove_text,
            "append_cta": append_cta,
            "is_active": active_val,
        },
    )

    flash(request, "Forwarding rule updated successfully.", "success")
    return RedirectResponse(url="/settings", status_code=303)


@app.post("/settings/rule/{rule_id}/toggle")
async def toggle_rule(request: Request, rule_id: int):
    if not is_authenticated(request):
        return RedirectResponse(url="/login", status_code=303)

    rule = database.get_rule(rule_id)
    if rule:
        new_active = 0 if rule["is_active"] else 1
        database.update_rule(rule_id, {"is_active": new_active})
        status_text = "activated" if new_active else "deactivated"
        flash(request, f"Rule #{rule_id} {status_text} successfully.", "success")

    return RedirectResponse(url="/settings", status_code=303)


@app.post("/settings/rule/{rule_id}/delete")
async def delete_rule(request: Request, rule_id: int):
    if not is_authenticated(request):
        return RedirectResponse(url="/login", status_code=303)

    database.delete_rule(rule_id)
    flash(request, f"Forwarding rule #{rule_id} deleted successfully.", "success")
    return RedirectResponse(url="/settings", status_code=303)


@app.post("/settings/password")
async def change_password(
    request: Request,
    new_password: str = Form(...),
    confirm_password: str = Form(...),
):
    if not is_authenticated(request):
        return RedirectResponse(url="/login", status_code=303)

    if new_password != confirm_password:
        flash(request, "Passwords do not match.", "error")
    else:
        database.update_password(new_password)
        flash(request, "Admin password updated successfully.", "success")

    return RedirectResponse(url="/settings", status_code=303)


@app.get("/health")
async def health():
    return {"ok": True}


@app.get("/status", name="status")
async def status(request: Request):
    if not is_authenticated(request):
        return RedirectResponse(url="/login", status_code=303)

    return {
        "service": "telegram-repost-dashboard",
        "bot": bot.status(),
        "stats": database.stats(),
        "rules": database.list_rules(),
    }


if __name__ == "__main__":
    uvicorn.run("app:app", host="0.0.0.0", port=int(os.getenv("PORT", "8000")), reload=False)
