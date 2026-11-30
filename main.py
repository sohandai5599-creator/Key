import asyncio
import logging
import signal
import sys
import uvicorn

from config import (
    WEB_HOST,
    WEB_PORT,
    DISCORD_BOT_TOKEN,
    BASE_URL,
    LOOTLABS_LINK_URL,
    LOOTLABS_TEST_MODE,
)
from database.db import db
from web.app import app, set_bot_instance
from bot.client import bot

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s"
)
logger = logging.getLogger("KeyHub")


async def run_web_server():
    """Runs the FastAPI web server with Uvicorn"""
    config = uvicorn.Config(
        app=app,
        host=WEB_HOST,
        port=WEB_PORT,
        log_level="info",
        access_log=False
    )
    server = uvicorn.Server(config)
    logger.info(f"🌐 Web Gateway running at {BASE_URL}")
    logger.info(f"⚙️  Admin Portal available at {BASE_URL}/admin")
    await server.serve()


async def run_discord_bot():
    """Runs the Discord bot client"""
    if not DISCORD_BOT_TOKEN or DISCORD_BOT_TOKEN.startswith("YOUR_"):
        logger.warning("==================================================================")
        logger.warning("⚠️  DISCORD_BOT_TOKEN is not configured in .env!")
        logger.warning("    The Web Gateway & Admin Portal will still run normally.")
        logger.warning("    To enable the Discord bot and auto-roles, add your token to .env")
        logger.warning("==================================================================")
        # Keep task alive without crashing
        while True:
            await asyncio.sleep(3600)

    try:
        logger.info("🤖 Starting KeyHub Discord Bot...")
        await bot.start(DISCORD_BOT_TOKEN)
    except Exception as e:
        logger.error(f"❌ Failed to start Discord Bot: {e}")
        while True:
            await asyncio.sleep(3600)


async def main():
    # 1. Initialize SQLite Database
    logger.info("📦 Initializing KeyHub Database...")
    await db.init_db()

    # 2. Inject bot instance into web application
    set_bot_instance(bot)

    # 3. Print startup banner
    print("\n" + "="*60)
    print("   🔑 KEYHUB DISCORD BOT & LOOTLABS ACCESS GATEWAY")
    print("="*60)
    print(f" • Website URL:      {BASE_URL}")
    print(f" • Admin Portal:     {BASE_URL}/admin")
    print(f" • LootLabs Mode:    {'Demo / Test Simulator' if LOOTLABS_TEST_MODE else ('Live Link: ' + LOOTLABS_LINK_URL if LOOTLABS_LINK_URL else 'Direct')}")
    print(f" • Key Duration:     1 Hour (Configurable in .env)")
    print(f" • Auto-Role Engine: Active (30s Expiry Sweep)")
    print("="*60 + "\n")

    # 4. Run both Web and Discord Bot concurrently in same async loop
    try:
        await asyncio.gather(
            run_web_server(),
            run_discord_bot()
        )
    except asyncio.CancelledError:
        logger.info("Application tasks cancelled. Shutting down...")
    finally:
        if not bot.is_closed():
            await bot.close()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        logger.info("KeyHub process terminated by user.")
