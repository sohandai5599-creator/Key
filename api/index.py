import sys
from pathlib import Path

# Add project root to sys.path so imports like config, database, web work cleanly on Vercel
ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from web.app import app

# Vercel serverless function entrypoint (supports both app and handler)
handler = app
