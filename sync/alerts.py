"""Optional Telegram pings. Secrets: TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID."""
from __future__ import annotations

import requests


def send(token: str, chat_id: str, text: str) -> None:
    requests.post(f"https://api.telegram.org/bot{token}/sendMessage",
                  json={"chat_id": chat_id, "text": text, "disable_web_page_preview": True}, timeout=20)
