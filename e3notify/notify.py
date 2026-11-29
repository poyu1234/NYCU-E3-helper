from __future__ import annotations

import logging
import time

import requests

from .checkers import Notification

log = logging.getLogger(__name__)

COLORS = {"assignment": 0x3B82F6, "reminder": 0xEF4444, "announcement": 0xF59E0B, "material": 0x10B981, "grade": 0x8B5CF6}
ICONS = {"assignment": "📝", "reminder": "⏰", "announcement": "📢", "material": "📎", "grade": "🎯"}
MAX_EMBEDS, MAX_CHARS = 10, 5500  # Discord: 10 embeds and 6000 chars per message


def to_embed(n: Notification) -> dict:
    embed = {
        "title": f"{ICONS.get(n.kind, '')} {n.title}"[:256],
        "description": n.body[:2000],
        "color": COLORS.get(n.kind, 0x6B7280),
        "footer": {"text": n.course[:100]},
    }
    if n.url:
        embed["url"] = n.url
    return embed


def _size(e: dict) -> int:
    return len(e["title"]) + len(e["description"]) + len(e["footer"]["text"])


def batches(notes: list[Notification]) -> list[list[Notification]]:
    out, cur, size = [], [], 0
    for n in notes:
        s = _size(to_embed(n))
        if cur and (len(cur) >= MAX_EMBEDS or size + s > MAX_CHARS):
            out.append(cur)
            cur, size = [], 0
        cur.append(n)
        size += s
    if cur:
        out.append(cur)
    return out


def send(webhook: str, notes: list[Notification]) -> None:
    _post(webhook, {"username": "E3 小幫手", "embeds": [to_embed(n) for n in notes]})


def send_text(webhook: str, text: str) -> None:
    _post(webhook, {"username": "E3 小幫手", "content": text[:1900]})


def _post(webhook: str, payload: dict) -> None:
    for attempt in range(5):
        resp = requests.post(webhook, params={"wait": "true"}, json=payload, timeout=30)
        if resp.status_code == 429:
            wait = float(resp.json().get("retry_after", 1))
            log.info("Discord rate limited; retrying in %.1fs", wait)
            time.sleep(wait + 0.2)
            continue
        resp.raise_for_status()
        return
    raise RuntimeError("Discord kept rate limiting")
