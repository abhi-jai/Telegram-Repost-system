# Telegram Auto Repost System

A lightweight FastAPI + Telethon service that listens to a source Telegram channel and reposts new messages to your own destination channel.

It supports:

- Text messages
- Images
- Videos
- Documents
- Duplicate protection with SQLite
- Custom footer text
- Link extraction and timestamp storage
- Async Telethon architecture
- FastAPI health and status endpoints

## Project Structure

```text
.
|-- app.py
|-- config.py
|-- database.py
|-- generate_session.py
|-- requirements.txt
|-- .env.example
|-- render.yaml
`-- README.md
```

## Telegram API Setup

1. Go to [my.telegram.org](https://my.telegram.org).
2. Log in with your Telegram phone number.
3. Open **API development tools**.
4. Create a new application.
5. Copy your `api_id` and `api_hash`.

Important notes:

- `API_ID` must be a number.
- `API_HASH` is a long secret string.
- The Telegram account you log in with must be able to read the source channel.
- The same account must be allowed to post in the destination channel.

## Setup

1. Create and activate a virtual environment:

```bash
python -m venv .venv
```

Windows PowerShell:

```powershell
.\.venv\Scripts\Activate.ps1
```

macOS/Linux:

```bash
source .venv/bin/activate
```

2. Install dependencies:

```bash
pip install -r requirements.txt
```

3. Create your environment file:

```bash
cp .env.example .env
```

On Windows PowerShell:

```powershell
Copy-Item .env.example .env
```

4. Edit `.env`:

```env
API_ID=123456
API_HASH=your_api_hash_here
SOURCE_CHANNEL=@sourcechannel
DESTINATION_CHANNEL=@mychannel
FOOTER=Join @mychannel
```

Channel values can usually be public usernames like `@channelname`. For private channels, you may need to use the numeric channel ID after your account has access.

## How To Run With FastAPI

Start the server:

```bash
uvicorn app:app --host 0.0.0.0 --port 8000
```

Open these URLs:

- App root: [http://127.0.0.1:8000](http://127.0.0.1:8000)
- Status: [http://127.0.0.1:8000/status](http://127.0.0.1:8000/status)
- Health: [http://127.0.0.1:8000/health](http://127.0.0.1:8000/health)
- API docs: [http://127.0.0.1:8000/docs](http://127.0.0.1:8000/docs)

On the first run, Telethon may ask you to log in with your Telegram phone number and verification code in the terminal. It will create a local session file so future runs can start without logging in again.

The SQLite database is created automatically as `reposts.db`.

## Generate Telegram String Session

Render cannot easily handle Telegram's first-time OTP login prompt. Generate a string session locally, then add it to Render as `STRING_SESSION`.

After filling `.env`, run:

```bash
python generate_session.py
```

Telegram will ask for your phone number, login code, and maybe your 2FA password. Copy the printed session value and keep it private.

## Deploy To Render

This project includes `render.yaml`, so Render can detect the service settings automatically.

1. Push this project to a GitHub repository.
2. Open [Render](https://render.com).
3. Create a new **Blueprint** from the repository, or create a new **Web Service** manually.
4. Use these commands if creating manually:

```bash
pip install -r requirements.txt
```

Start command:

```bash
uvicorn app:app --host 0.0.0.0 --port $PORT
```

5. Add these Render environment variables:

```env
API_ID=123456
API_HASH=your_api_hash_here
SOURCE_CHANNEL=@sourcechannel
DESTINATION_CHANNEL=@mychannel
STRING_SESSION=your_generated_string_session
FOOTER=Join @mychannel
DATABASE_PATH=/opt/render/project/src/reposts.db
```

6. Deploy the service.
7. Open your Render URL and check:

```text
/health
/status
/docs
```

Important: Render free web services can sleep when inactive. If the service sleeps, the Telegram listener also stops until the service wakes up again. For reliable 24/7 reposting, use a paid always-on instance or a platform designed for background workers.

## How Reposting Works

- FastAPI starts.
- During startup, SQLite tables are created automatically.
- Telethon connects to Telegram.
- New messages from `SOURCE_CHANNEL` are detected in the background.
- The message is checked against SQLite.
- If it has not been reposted before, it is sent to `DESTINATION_CHANNEL`.
- The footer is added to the message text or media caption.
- The message hash, links, and timestamp are saved.

## What Gets Stored

The app stores this data in SQLite:

- `text_hash`: SHA-256 hash used for duplicate protection
- `extracted_links`: links and mentions found in the message text
- `timestamp`: UTC time when the repost was completed

## Stopping The App

Press `Ctrl+C` in the terminal running Uvicorn.

## Troubleshooting

If messages are not reposting:

- Make sure your Telegram account can view the source channel.
- Make sure your Telegram account can post in the destination channel.
- Check that `SOURCE_CHANNEL` and `DESTINATION_CHANNEL` are correct.
- Confirm `API_ID` and `API_HASH` are from [my.telegram.org](https://my.telegram.org).
- Open `/status` and confirm `telegram_connected` is `true`.

If duplicate protection seems too strict, remember that text messages with the same text produce the same hash. Media-only messages use the source channel and message ID because they do not have message text.
