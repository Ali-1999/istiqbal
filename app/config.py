"""Secrets and server options come from the environment, or a .env file beside the app folder."""
import os
import secrets
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
_env = ROOT / ".env"
if _env.exists():
    for _line in _env.read_text(encoding="utf-8").splitlines():
        if "=" in _line and not _line.lstrip().startswith("#"):
            _k, _v = _line.split("=", 1)
            os.environ.setdefault(_k.strip(), _v.strip().strip("\"'"))

_setup_code = secrets.token_hex(4)
CURRENCIES = {"AED": "درهم", "SAR": "ريال", "QAR": "ريال", "KWD": "دينار", "BHD": "دينار", "OMR": "ريال", "GBP": "جنيه", "USD": "دولار", "EUR": "يورو", "PKR": "روبية"}


def env(name, default=""):
    return os.environ.get(name, default).strip()


def demo():
    return env("DEMO") == "1"


def setup_code():
    return env("SETUP_CODE") or _setup_code


def public_url():
    return env("PUBLIC_URL").rstrip("/")


def whatsapp_ready():
    """Demo mode never sends real messages, even when keys are present."""
    return not demo() and all(env(k) for k in ("WHATSAPP_TOKEN", "WHATSAPP_PHONE_ID", "WHATSAPP_APP_SECRET", "WHATSAPP_VERIFY_TOKEN"))


def telegram_ready():
    return bool(env("TELEGRAM_BOT_TOKEN") and env("TELEGRAM_CHAT_ID"))
