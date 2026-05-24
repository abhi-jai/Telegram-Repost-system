# Telegram Repost Dashboard

A lightweight MVP admin dashboard for delayed Telegram channel reposting.

Built with:

- Python
- Flask
- Telethon
- SQLite
- Jinja templates
- Tailwind CSS CDN

## Features

- Listen to a source Telegram channel in realtime
- Queue new posts with a configurable delay
- Repost text, images, videos, and documents
- Add footer text like `Join @mychannel`
- Replace words, remove unwanted text, and append CTA text
- SQLite duplicate protection
- Dashboard pages for stats, recent posts, pending posts, logs, and settings
- Console logging, retry handling, and beginner-friendly code

## Project Structure

```text
project/
|-- app.py
|-- bot.py
|-- config.py
|-- database.py
|-- generate_session.py
|-- requirements.txt
|-- render.yaml
|-- .env.example
|-- templates/
|   |-- base.html
|   |-- dashboard.html
|   |-- posts.html
|   |-- settings.html
|   `-- partials/
|       `-- post_table.html
`-- static/
```

## Telegram API Setup

1. Go to [my.telegram.org](https://my.telegram.org).
2. Log in with your Telegram phone number.
3. Open **API development tools**.
4. Create an app.
5. Copy `api_id` and `api_hash`.

Your Telegram account must be able to read the source channel and post in the destination channel.

## Local Windows Setup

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

Create `.env`:

```powershell
Copy-Item .env.example .env
```

Edit `.env`:

```env
API_ID=123456
API_HASH=your_api_hash_here
SOURCE_CHANNEL=@sourcechannel
DESTINATION_CHANNEL=@mychannel
DATABASE_PATH=database.db
STRING_SESSION=
FLASK_SECRET_KEY=change-this-secret
```

## Generate Telegram Session

For local use, Telethon can create a normal `.session` file. For Render/Railway, generate `STRING_SESSION`:

```powershell
python generate_session.py
```

Copy the printed value into `.env` or your hosting provider environment variables as:

```env
STRING_SESSION=your_generated_value
```

Keep this value private.

## Run Locally

```powershell
python app.py
```

Open:

```text
http://127.0.0.1:8000
```

Useful URLs:

- `/` dashboard
- `/recent` recent posts
- `/pending` delayed pending posts
- `/logs` posted and failed logs
- `/settings` dashboard settings
- `/status` JSON status
- `/health` health check

## How It Works

1. Flask starts the admin dashboard.
2. A background Telethon bot starts in a separate thread with its own async loop.
3. New messages from the source channel are detected.
4. The original content is hashed for duplicate protection.
5. The post is stored as `pending` in SQLite.
6. The bot waits for the configured delay using `asyncio.sleep`.
7. The source message is fetched again and reposted to the destination channel.
8. SQLite is updated to `posted` or `failed`.

## SQLite Tables

Tables are created automatically:

- `posts`
- `settings`

The `posts` table stores:

- original content
- modified content
- original text hash
- extracted links
- status
- source channel
- destination channel
- scheduled time
- posted time
- error message

## Render Deployment

This project includes `render.yaml`.

1. Push the project to GitHub, GitLab, or Bitbucket.
2. Open Render.
3. Create a new **Blueprint** or **Web Service**.
4. Select this repo.
5. Add environment variables:

```env
API_ID=123456
API_HASH=your_api_hash_here
SOURCE_CHANNEL=@sourcechannel
DESTINATION_CHANNEL=@mychannel
STRING_SESSION=your_generated_string_session
FLASK_SECRET_KEY=any_long_random_text
DATABASE_PATH=/opt/render/project/src/database.db
```

Render commands:

```bash
pip install -r requirements.txt
```

```bash
gunicorn app:app --bind 0.0.0.0:$PORT --workers 1 --threads 4
```

Important: Render free web services can sleep. When the service sleeps, Telegram listening pauses. For reliable 24/7 reposting, use an always-on plan or a worker-friendly host.

For persistent SQLite storage on Render, add a persistent disk and set:

```env
DATABASE_PATH=/data/database.db
```

## Railway Deployment

1. Create a Railway project.
2. Connect your repo.
3. Add the same environment variables.
4. Set the start command:

```bash
gunicorn app:app --bind 0.0.0.0:$PORT --workers 1 --threads 4
```

Railway usually keeps services running more consistently than free sleeping web services, depending on your plan.

## Notes

- Use one worker only. Multiple workers can start multiple Telegram listeners.
- For private channels, a numeric channel ID may be needed.
- Media-only duplicate protection uses the source channel and message ID.
- Settings changes are read dynamically for new messages.
