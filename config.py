import os
import secrets
from pathlib import Path
from dotenv import load_dotenv

# Load .env file
BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

# Discord Configuration
DISCORD_BOT_TOKEN = os.getenv("DISCORD_BOT_TOKEN", "").strip()
DISCORD_GUILD_ID = int(os.getenv("DISCORD_GUILD_ID", "0")) if os.getenv("DISCORD_GUILD_ID", "").strip().isdigit() else 0
DISCORD_ROLE_ID = int(os.getenv("DISCORD_ROLE_ID", "0")) if os.getenv("DISCORD_ROLE_ID", "").strip().isdigit() else 0
DISCORD_LOG_CHANNEL_ID = int(os.getenv("DISCORD_LOG_CHANNEL_ID", "0")) if os.getenv("DISCORD_LOG_CHANNEL_ID", "").strip().isdigit() else None
DISCORD_ADMIN_ROLE_ID = int(os.getenv("DISCORD_ADMIN_ROLE_ID", "0")) if os.getenv("DISCORD_ADMIN_ROLE_ID", "").strip().isdigit() else None
DISCORD_INVITE_URL = os.getenv("DISCORD_INVITE_URL", "https://discord.gg/pWXwJjW2eT").strip()

# Web Server Configuration
WEB_HOST = os.getenv("WEB_HOST", "0.0.0.0").strip()
WEB_PORT = int(os.getenv("WEB_PORT", "8080"))
_vercel_domain = os.getenv("VERCEL_PROJECT_PRODUCTION_URL") or os.getenv("VERCEL_URL")
_default_base_url = f"https://{_vercel_domain}" if _vercel_domain else "http://localhost:8080"
BASE_URL = os.getenv("BASE_URL", _default_base_url).rstrip("/")
# Public deployments must explicitly configure admin credentials.
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "" if os.getenv("VERCEL") else "admin123").strip()
SECRET_KEY = os.getenv("SECRET_KEY", "").strip() or secrets.token_urlsafe(48)

# Key Configuration
DEFAULT_KEY_DURATION_HOURS = float(os.getenv("DEFAULT_KEY_DURATION_HOURS", "1.0"))
DEFAULT_KEY_DURATION_SECONDS = int(DEFAULT_KEY_DURATION_HOURS * 3600)
KEY_PREFIX = os.getenv("KEY_PREFIX", "KH").strip().upper()

# LootLabs Configuration
LOOTLABS_LINK_URL = os.getenv("LOOTLABS_LINK_URL", "https://loot-link.com/s?ZotyY8T2").strip()
LOOTLABS_API_KEY = os.getenv("LOOTLABS_API_KEY", "").strip()
LOOTLABS_TEST_MODE = os.getenv("LOOTLABS_TEST_MODE", "false").lower() in ("true", "1", "yes")

# Database Path
# On Vercel or AWS Lambda, the local filesystem outside /tmp is read-only
if os.getenv("VERCEL") or os.getenv("AWS_LAMBDA_FUNCTION_NAME"):
    DATA_DIR = Path("/tmp/data")
else:
    DATA_DIR = BASE_DIR / "data"

DATA_DIR.mkdir(parents=True, exist_ok=True)
DB_PATH = DATA_DIR / "keyhub.sqlite"

