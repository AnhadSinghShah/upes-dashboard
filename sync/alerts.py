"""Optional Telegram pings. Secrets: TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID."""
from __future__ import annotations

import requests


def send(token: str, chat_id: str, text: str) -> None:
    requests.post(f"https://api.telegram.org/bot{token}/sendMessage",
                  json={"chat_id": chat_id, "text": text, "disable_web_page_preview": True}, timeout=20)


def ntfy(topic: str, title: str, message: str, tags: str = "bell", priority: int = 3, click: str | None = None) -> None:
    """Push to the ntfy app (free, no account): https://ntfy.sh/<topic>."""
    headers = {"Title": title.encode("utf-8"), "Tags": tags, "Priority": str(priority)}
    if click:
        headers["Click"] = click
    requests.post(f"https://ntfy.sh/{topic}", data=message.encode("utf-8"), headers=headers, timeout=20)
