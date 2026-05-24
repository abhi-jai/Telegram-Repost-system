import logging
import os

from flask import Flask, flash, redirect, render_template, request, url_for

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

app = Flask(__name__)
app.secret_key = config.flask_secret_key


def should_start_bot() -> bool:
    """Avoid duplicate bot threads when Flask debug reloader is active."""
    if os.getenv("DISABLE_BOT", "").lower() in {"1", "true", "yes"}:
        return False

    return os.getenv("WERKZEUG_RUN_MAIN") in {None, "true"}


if should_start_bot():
    bot.start_background()


@app.route("/")
def home():
    stats = database.stats()
    recent_posts = database.list_posts(limit=8)
    settings = database.get_settings()

    return render_template(
        "dashboard.html",
        active_page="dashboard",
        title="Dashboard",
        stats=stats,
        recent_posts=recent_posts,
        settings=settings,
        bot_status=bot.status(),
    )


@app.route("/recent")
def recent_posts():
    return render_template(
        "posts.html",
        active_page="recent",
        title="Recent Posts",
        posts=database.list_posts(limit=100),
    )


@app.route("/pending")
def pending_posts():
    return render_template(
        "posts.html",
        active_page="pending",
        title="Pending Posts",
        posts=database.list_posts(status="pending", limit=100),
    )


@app.route("/logs")
def posted_logs():
    return render_template(
        "posts.html",
        active_page="logs",
        title="Posted Logs",
        posts=database.list_posts(limit=150),
    )


@app.route("/settings", methods=["GET", "POST"])
def settings():
    if request.method == "POST":
        database.update_settings(
            {
                "posting_delay_minutes": request.form.get("posting_delay_minutes", "5"),
                "footer_text": request.form.get("footer_text", ""),
                "source_channel": request.form.get("source_channel", ""),
                "destination_channel": request.form.get("destination_channel", ""),
                "replace_rules": request.form.get("replace_rules", ""),
                "remove_text": request.form.get("remove_text", ""),
                "append_cta": request.form.get("append_cta", ""),
            }
        )
        flash("Settings saved successfully.", "success")
        return redirect(url_for("settings"))

    return render_template(
        "settings.html",
        active_page="settings",
        title="Settings",
        settings=database.get_settings(),
    )


@app.route("/health")
def health():
    return {"ok": True}


@app.route("/status")
def status():
    return {
        "service": "telegram-repost-dashboard",
        "bot": bot.status(),
        "stats": database.stats(),
        "settings": database.get_settings(),
    }


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", "8000")), debug=False)
