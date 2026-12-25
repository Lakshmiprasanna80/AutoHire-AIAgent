"""
Persistent Telegram Monitoring Worker (Telethon)

Connects securely using TELEGRAM_STRING_SESSION (never commits .session files),
discovers joined IT/job channels (50-100), sends heartbeats & channel lists to the
FastAPI backend, and forwards every newly published job-related message to
POST /api/jobs/ingest for full AI analysis, matching, and official link verification.
"""
import asyncio
import logging
import os
import re
from datetime import datetime, timedelta, timezone
from typing import Dict, List
import httpx
from dotenv import load_dotenv
from telethon import TelegramClient, events
from telethon.sessions import StringSession

load_dotenv()

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("telegram_worker")

BACKEND_API_URL = os.getenv("BACKEND_API_URL", "http://localhost:8000").rstrip("/")
# Render hostport may omit scheme
if not BACKEND_API_URL.startswith(("http://", "https://")):
    BACKEND_API_URL = "https://" + BACKEND_API_URL

API_SECRET_KEY = os.getenv("API_SECRET_KEY", "")
TELEGRAM_API_ID = os.getenv("TELEGRAM_API_ID", "")
TELEGRAM_API_HASH = os.getenv("TELEGRAM_API_HASH", "")
TELEGRAM_STRING_SESSION = os.getenv("TELEGRAM_STRING_SESSION", "")
TELEGRAM_CHANNEL_FILTER = os.getenv("TELEGRAM_CHANNEL_FILTER", "")
TELEGRAM_MAX_CHANNELS = int(os.getenv("TELEGRAM_MAX_CHANNELS", "100"))

CHANNEL_HINT_RE = re.compile(
    r"(job|hiring|career|intern|fresher|offcampus|off\s*campus|software|sde|it\s|tech|developer|placement|recruit|drive)",
    re.IGNORECASE,
)
JOB_MESSAGE_RE = re.compile(
    r"(hiring|opening|apply|job|intern|fresher|sde|developer|engineer|batch|role|vacancy|opportunity|career|walk[\s-]?in|drive)",
    re.IGNORECASE,
)
URL_RE = re.compile(r"https?://[^\s<>\"'\)\]]+")


def _headers() -> Dict[str, str]:
    h = {"Content-Type": "application/json"}
    if API_SECRET_KEY:
        h["X-API-Key"] = API_SECRET_KEY
    return h


def is_job_related(text: str) -> bool:
    if not text or len(text.strip()) < 25:
        return False
    has_keyword = bool(JOB_MESSAGE_RE.search(text))
    has_url = bool(URL_RE.search(text))
    return has_keyword and (has_url or len(text.strip()) >= 120)


async def send_heartbeat(
    client: httpx.AsyncClient,
    account_name: str,
    channels: List[Dict],
    connected: bool = True,
    status_message: str = "Connected and monitoring channels",
):
    payload = {
        "connected": connected,
        "account_name": account_name,
        "monitored_channels_count": len(channels),
        "status_message": status_message,
        "channels": channels,
    }
    try:
        resp = await client.post(
            f"{BACKEND_API_URL}/api/telegram/heartbeat",
            json=payload,
            headers=_headers(),
            timeout=15.0,
        )
        resp.raise_for_status()
        logger.debug("Heartbeat sent (%d channels).", len(channels))
    except Exception as exc:
        logger.warning("Failed to send heartbeat to backend: %s", exc)


async def forward_job_message(
    http_client: httpx.AsyncClient,
    channel_id: str,
    channel_name: str,
    message_id: str,
    text: str,
):
    payload = {
        "source_channel_id": channel_id,
        "source_channel_name": channel_name,
        "source_message_id": message_id,
        "message_text": text,
    }
    try:
        resp = await http_client.post(
            f"{BACKEND_API_URL}/api/jobs/ingest",
            json=payload,
            headers=_headers(),
            timeout=45.0,
        )
        resp.raise_for_status()
        data = resp.json()
        logger.info(
            "Processed job from %s: %s - %s | Score: %.1f%% | Status: %s | Verified: %s",
            channel_name,
            data.get("company_name"),
            data.get("job_title"),
            data.get("match_score", 0.0),
            data.get("eligibility_status"),
            data.get("link_verified"),
        )
    except Exception as exc:
        logger.error("Failed to ingest message %s from %s: %s", message_id, channel_name, exc)


async def discover_channels(tg_client: TelegramClient) -> tuple[List[int], List[Dict]]:
    explicit_filters = {
        item.strip().lower().lstrip("@")
        for item in TELEGRAM_CHANNEL_FILTER.split(",")
        if item.strip()
    }
    channel_ids: List[int] = []
    channel_meta: List[Dict] = []

    async for dialog in tg_client.iter_dialogs():
        if not (dialog.is_channel or dialog.is_group):
            continue
        entity = dialog.entity
        username = (getattr(entity, "username", "") or "").strip()
        title = (dialog.name or "").strip()

        if explicit_filters:
            matched = (username.lower() in explicit_filters) or (str(dialog.id) in explicit_filters)
        else:
            # Automatically pick IT / job-related joined channels (fallback: all broadcast channels up to limit)
            matched = bool(CHANNEL_HINT_RE.search(title) or CHANNEL_HINT_RE.search(username)) or bool(
                getattr(entity, "broadcast", False)
            )

        if matched:
            channel_ids.append(dialog.id)
            channel_meta.append(
                {
                    "channel_id": str(dialog.id),
                    "username": username,
                    "title": title,
                    "is_monitored": True,
                }
            )
            if len(channel_ids) >= TELEGRAM_MAX_CHANNELS:
                break

    return channel_ids, channel_meta


async def backfill_recent_messages(
    tg_client: TelegramClient,
    http_client: httpx.AsyncClient,
    channel_ids: List[int],
    channel_name_map: Dict[str, str],
    hours: int = 24,
):
    cutoff = datetime.now(timezone.utc) - timedelta(hours=hours)
    collected = 0
    for cid in channel_ids:
        cname = channel_name_map.get(str(cid), str(cid))
        try:
            async for msg in tg_client.iter_messages(cid, limit=15):
                if not msg or not msg.date:
                    continue
                msg_dt = msg.date if msg.date.tzinfo else msg.date.replace(tzinfo=timezone.utc)
                if msg_dt < cutoff:
                    break
                text = msg.raw_text or ""
                if is_job_related(text):
                    await forward_job_message(http_client, str(cid), cname, str(msg.id), text)
                    collected += 1
        except Exception as exc:
            logger.warning("Backfill skipped for %s: %s", cname, exc)
    logger.info("24h backfill complete: submitted %d job messages.", collected)


async def heartbeat_loop(
    tg_client: TelegramClient,
    http_client: httpx.AsyncClient,
    account_name: str,
    monitored_ids: set,
    channel_name_map: Dict[str, str],
    channel_meta_ref: List[Dict],
):
    cycle = 0
    while True:
        await asyncio.sleep(180)  # every 3 minutes
        cycle += 1
        if cycle % 5 == 0:  # re-discover newly joined channels every 15 minutes
            try:
                new_ids, new_meta = await discover_channels(tg_client)
                monitored_ids.clear()
                monitored_ids.update(new_ids)
                channel_name_map.clear()
                channel_name_map.update({c["channel_id"]: c["title"] for c in new_meta})
                channel_meta_ref[:] = new_meta
                logger.info("Refreshed Telegram channels: now monitoring %d channels.", len(monitored_ids))
            except Exception as exc:
                logger.warning("Channel refresh failed: %s", exc)
        await send_heartbeat(http_client, account_name, channel_meta_ref, connected=True)


async def run_worker():
    if not TELEGRAM_API_ID or not TELEGRAM_API_HASH or not TELEGRAM_STRING_SESSION:
        logger.error(
            "Missing TELEGRAM_API_ID, TELEGRAM_API_HASH, or TELEGRAM_STRING_SESSION. "
            "Run `python worker/generate_session.py` locally and configure environment variables."
        )
        return

    tg_client = TelegramClient(
        StringSession(TELEGRAM_STRING_SESSION),
        int(TELEGRAM_API_ID),
        TELEGRAM_API_HASH,
    )

    async with httpx.AsyncClient() as http_client:
        await tg_client.start()
        me = await tg_client.get_me()
        account_name = f"{me.first_name or ''} (@{me.username or 'no-username'})".strip()
        logger.info("Connected to Telegram as %s", account_name)

        channel_ids, channel_meta = await discover_channels(tg_client)
        monitored_ids = set(channel_ids)
        channel_name_map = {c["channel_id"]: c["title"] for c in channel_meta}
        logger.info("Monitoring %d Telegram channels (max %d).", len(monitored_ids), TELEGRAM_MAX_CHANNELS)

        await send_heartbeat(http_client, account_name, channel_meta, connected=True)
        hb_task = asyncio.create_task(
            heartbeat_loop(tg_client, http_client, account_name, monitored_ids, channel_name_map, channel_meta)
        )
        asyncio.create_task(backfill_recent_messages(tg_client, http_client, channel_ids, channel_name_map, hours=24))

        @tg_client.on(events.NewMessage())
        async def handle_new_message(event):
            if event.chat_id not in monitored_ids:
                return
            text = event.raw_text or ""
            if not is_job_related(text):
                return
            cid = str(event.chat_id)
            cname = channel_name_map.get(cid, cid)
            await forward_job_message(http_client, cid, cname, str(event.id), text)

        try:
            await tg_client.run_until_disconnected()
        finally:
            hb_task.cancel()
            await send_heartbeat(
                http_client,
                account_name,
                channel_meta,
                connected=False,
                status_message="Worker disconnected",
            )


if __name__ == "__main__":
    asyncio.run(run_worker())
