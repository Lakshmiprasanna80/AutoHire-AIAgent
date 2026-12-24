# Telegram Setup Guide (Secure StringSession)

The worker connects to your personal Telegram account using **Telethon** and a `TELEGRAM_STRING_SESSION` environment variable.
No `.session` files are ever created or committed to GitHub.

## Step 1: Get Telegram API Credentials
1. Visit https://my.telegram.org/apps and sign in with your Telegram phone number.
2. Open **API development tools** and create a new app (any name, e.g. `AIAutoHire`).
3. Copy your `api_id` (`TELEGRAM_API_ID`) and `api_hash` (`TELEGRAM_API_HASH`).

## Step 2: Generate `TELEGRAM_STRING_SESSION` Locally
Run once on your computer (inside your Python virtual environment):

```bash
pip install -r worker/requirements.txt
python worker/generate_session.py
```

Enter your phone number and the login code Telegram sends you.
Copy the printed session string.

## Step 3: Store Securely
- For local testing: paste `TELEGRAM_API_ID`, `TELEGRAM_API_HASH`, and `TELEGRAM_STRING_SESSION` into `.env`.
- For cloud deployment: paste them into your host's encrypted Environment Variables / Secrets dashboard.
- **NEVER** commit `.env`, session strings, or `.session` files to GitHub.

## Step 4: Channel Selection
- By default, the worker automatically monitors up to `TELEGRAM_MAX_CHANNELS` (default `100`) joined IT/job-related channels.
- To restrict to specific channels, set `TELEGRAM_CHANNEL_FILTER=channel1,channel2`.
