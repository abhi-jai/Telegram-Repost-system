# Telegram Repost Dashboard

A lightweight admin dashboard for delayed Telegram channel reposting.

Built with:

- Python 3.10+
- FastAPI + Uvicorn
- Telethon
- SQLite
- Jinja templates
- Tailwind CSS (CDN)

## Features

- Listen to source Telegram channels in realtime
- Queue new posts with a configurable delay per rule
- Repost text, images, videos, and documents
- Add footer text, replace words, remove text, and append CTA text
- Multiple forwarding rules (source → destination)
- SQLite duplicate protection
- Password-protected dashboard (login, change password)
- Dashboard pages for stats, recent posts, pending posts, logs, and settings
- Console logging, retry handling, and `/health` for Render

## Project Structure

```text
project/
├── app.py              # FastAPI web dashboard
├── bot.py              # Telethon listener (background thread)
├── config.py           # Environment configuration
├── database.py         # SQLite storage
├── generate_session.py # Create STRING_SESSION for cloud hosting
├── requirements.txt
├── render.yaml         # Render Blueprint / Web Service config
├── .env.example
└── templates/
    ├── base.html
    ├── dashboard.html
    ├── login.html
    ├── posts.html
    ├── settings.html
    └── partials/
        └── post_table.html
```

## Telegram API Setup

1. Go to [my.telegram.org](https://my.telegram.org).
2. Log in with your Telegram phone number.
3. Open **API development tools**.
4. Create an app.
5. Copy `api_id` and `api_hash`.

Your Telegram account must be able to read the source channel and post in the destination channel.

## Local Setup (Windows)

Create and activate a virtual environment:

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
```

If activation is blocked:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
```

Install dependencies:

```powershell
python -m pip install -r requirements.txt
```

Create `.env` from the example:

```powershell
Copy-Item .env.example .env
```

Edit `.env` (minimum required: `API_ID` and `API_HASH`):

```env
API_ID=123456
API_HASH=your_api_hash_here
SOURCE_CHANNEL=@sourcechannel
DESTINATION_CHANNEL=@mychannel
ADMIN_PASSWORD=your-secure-password
FLASK_SECRET_KEY=any-long-random-string
DATABASE_PATH=database.db
```

`SOURCE_CHANNEL` and `DESTINATION_CHANNEL` are optional if you add forwarding rules in **Settings** after login. If both are set and no rules exist yet, the app seeds one rule on startup.

### Generate `STRING_SESSION` (required for Render)

On your PC (with `.env` filled in):

```powershell
python generate_session.py
```

Copy the printed value into `.env` as:

```env
STRING_SESSION=your_generated_value
```

Keep this value private. Without it, Telethon can use a local `.session` file on your machine, but cloud hosts cannot log in interactively.

### Run locally

**Important:** Use the project virtual environment. Running bare `python app.py` often uses system Python, which does not have `uvicorn` installed.

Easiest (Windows):

```powershell
.\run.ps1
```

Or double-click `run.bat`.

Manual way:

```powershell
.\.venv\Scripts\Activate.ps1
python app.py
```

If `.venv` does not exist yet:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe app.py
```

Open [http://127.0.0.1:8000](http://127.0.0.1:8000) and sign in with `ADMIN_PASSWORD` (default `admin123` on first run if unset).

| URL | Description |
|-----|-------------|
| `/` | Dashboard |
| `/login` | Admin login |
| `/recent` | Recent posts |
| `/pending` | Pending delayed posts |
| `/logs` | Posted / failed logs |
| `/settings` | Rules and password |
| `/status` | JSON status (login required) |
| `/health` | Health check (no login) |

## How It Works

1. FastAPI serves the admin dashboard.
2. A background Telethon client runs in a daemon thread with its own asyncio loop.
3. New messages matching an active forwarding rule are queued in SQLite as `pending`.
4. After the configured delay, the bot reposts to the destination channel.
5. Posts are marked `posted` or `failed`.

## Deploy on Render

This repo includes `render.yaml` for a **Blueprint** or manual **Web Service**.

### 1. Push to Git

Push this project to GitHub, GitLab, or Bitbucket.

### 2. Create the service on Render

**Option A — Blueprint**

1. In [Render Dashboard](https://dashboard.render.com), click **New** → **Blueprint**.
2. Connect the repository. Render reads `render.yaml`.

**Option B — Web Service**

1. **New** → **Web Service** → connect the repo.
2. **Runtime:** Python 3
3. **Build command:** `pip install -r requirements.txt`
4. **Start command:**

```bash
uvicorn app:app --host 0.0.0.0 --port $PORT --workers 1
```

5. **Health check path:** `/health`

Do **not** use `gunicorn` unless you add `uvicorn[standard]` workers; this app is ASGI (FastAPI), not Flask.

### 3. Environment variables

Set these in the Render service **Environment** tab:

| Variable | Required | Notes |
|----------|----------|--------|
| `API_ID` | Yes | From my.telegram.org |
| `API_HASH` | Yes | From my.telegram.org |
| `STRING_SESSION` | Yes | From `python generate_session.py` |
| `FLASK_SECRET_KEY` | Yes | Long random string (session signing) |
| `ADMIN_PASSWORD` | Recommended | Dashboard login password |
| `SOURCE_CHANNEL` | Optional | Seeds first rule if DB is empty |
| `DESTINATION_CHANNEL` | Optional | Seeds first rule if DB is empty |
| `DATABASE_PATH` | Optional | Default in `render.yaml`: `/opt/render/project/src/database.db` |

Example:

```env
API_ID=123456
API_HASH=your_api_hash_here
STRING_SESSION=your_generated_string_session
FLASK_SECRET_KEY=replace-with-long-random-text
ADMIN_PASSWORD=choose-a-strong-password
SOURCE_CHANNEL=@sourcechannel
DESTINATION_CHANNEL=@mychannel
```

### 4. Persistent SQLite (recommended)

Render’s default disk is **ephemeral** — data is lost on redeploy. For production:

1. Add a **Persistent Disk** to the web service (e.g. mount at `/data`).
2. Set:

```env
DATABASE_PATH=/data/database.db
```

### 5. Open the site

Use the Render URL (e.g. `https://your-service.onrender.com`). Log in with `ADMIN_PASSWORD`.

Check **Status JSON** on the dashboard or `/status` after login. If `telegram_connected` is false, see **Troubleshooting** below.

### Render notes

- Use **one worker** only (`--workers 1`). Multiple workers can start multiple Telegram listeners.
- Free web services **sleep** when idle; Telegram listening pauses until the service wakes. Use a paid always-on instance for 24/7 reposting.
- To run **only the dashboard** (no Telegram bot), set `DISABLE_BOT=1`.

## Troubleshooting

| Symptom | Likely cause | Fix |
|---------|----------------|-----|
| `ModuleNotFoundError: No module named 'uvicorn'` | Using system `python` instead of `.venv` | Run `.\run.ps1` or `.\.venv\Scripts\python.exe app.py` |
| Build fails: `gunicorn: not found` | Old README / wrong start command | Use `uvicorn app:app --host 0.0.0.0 --port $PORT --workers 1` |
| App crashes on start: missing env | `API_ID` / `API_HASH` not set | Add variables in Render or `.env` |
| Login does not stick on Render | Session cookies over HTTP | App sets `https_only` when `RENDER=true` (automatic on Render) |
| `telegram_connected: false` | Missing or invalid `STRING_SESSION` | Run `generate_session.py` locally and update Render env |
| Bot error: STRING_SESSION required | Deployed without session string | Same as above |
| No posts forwarded | No active rules | Add rules under **Settings**; check source channel username/ID |
| Data lost after deploy | Ephemeral disk | Use persistent disk + `DATABASE_PATH=/data/database.db` |

## Railway (optional)

Same environment variables as Render. Start command:

```bash
uvicorn app:app --host 0.0.0.0 --port $PORT --workers 1
```

## Security

- Change `ADMIN_PASSWORD` immediately after first deploy.
- Never commit `.env` or `STRING_SESSION` to git.
- Use a strong `FLASK_SECRET_KEY` in production.

## License

Use and modify for your own projects.
