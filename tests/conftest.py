import os

import pytest

KEYS = ("ANTHROPIC_API_KEY", "TELEGRAM_BOT_TOKEN", "TELEGRAM_CHAT_ID", "WHATSAPP_TOKEN", "WHATSAPP_PHONE_ID", "WHATSAPP_APP_SECRET",
        "WHATSAPP_VERIFY_TOKEN", "WHATSAPP_NUMBER", "PUBLIC_URL", "SETUP_CODE", "DEMO")


@pytest.fixture(autouse=True)
def clean_env(tmp_path, monkeypatch):
    for k in KEYS:
        monkeypatch.delenv(k, raising=False)
    monkeypatch.setenv("DB_PATH", str(tmp_path / "t.db"))
    monkeypatch.setenv("NO_WORKER", "1")
