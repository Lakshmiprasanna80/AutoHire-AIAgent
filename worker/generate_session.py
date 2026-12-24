"""
Run this script LOCALLY ONCE to generate a secure TELEGRAM_STRING_SESSION
for your personal Telegram account.

Store the printed string ONLY in your local .env file or cloud environment variables.
NEVER commit the session string to GitHub.
"""
import asyncio
import os
from dotenv import load_dotenv
from telethon import TelegramClient
from telethon.sessions import StringSession

load_dotenv()


async def main():
    api_id = os.getenv("TELEGRAM_API_ID") or input("Enter TELEGRAM_API_ID: ").strip()
    api_hash = os.getenv("TELEGRAM_API_HASH") or input("Enter TELEGRAM_API_HASH: ").strip()

    async with TelegramClient(StringSession(), int(api_id), api_hash) as client:
        session_str = client.session.save()
        me = await client.get_me()
        print("\n============================================================")
        print(f"Signed in as: {me.first_name} (@{me.username or 'no-username'})")
        print("Copy this TELEGRAM_STRING_SESSION into your .env / cloud env:")
        print("------------------------------------------------------------")
        print(session_str)
        print("============================================================\n")


if __name__ == "__main__":
    asyncio.run(main())
