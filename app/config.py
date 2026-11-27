"""All settings in one place. Values come from environment variables or .env."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _load_env_file():
    env = ROOT / ".env"
    if not env.exists():
        return
    for line in env.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            key, value = line.split("=", 1)
            # A real environment variable wins over the file
            os.environ.setdefault(key.strip(), value.strip())


_load_env_file()

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL") or "gemini-flash-latest"
POLL_SECONDS = int(os.getenv("POLL_SECONDS") or 120)
LOOKBACK_DAYS = int(os.getenv("LOOKBACK_DAYS") or 45)
MAX_PER_CYCLE = int(os.getenv("MAX_PER_CYCLE") or 3)  # keeps us inside free LLM limits
MAX_ATTEMPTS = 3

# Companies to follow, as NSE_SYMBOL:BSE_SCRIP_CODE (IT, bank, auto, pharma, metal, chemicals)
_DEFAULT_WATCHLIST = ("INFY:500209,HDFCBANK:500180,MARUTI:532500,"
                      "SUNPHARMA:524715,TATASTEEL:500470,NOCIL:500730")
WATCHLIST = dict(item.strip().split(":") for item in
                 (os.getenv("WATCHLIST") or _DEFAULT_WATCHLIST).split(","))

DB_PATH = ROOT / "data" / "pipeline.db"
OUTPUT_DIR = ROOT / "outputs"
REPLAY_DIR = ROOT / "replay"
STATIC_DIR = ROOT / "static"
