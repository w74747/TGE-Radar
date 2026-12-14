"""Minimal Telegram Bot API client (send + long-poll commands). Falls back to stdout."""
from __future__ import annotations

import logging

import httpx

log = logging.getLogger("radar.telegram")


class Telegram:
    def __init__(self, client: httpx.AsyncClient, token: str, chat_id: str):
        self.client = client
        self.token = token
        self.chat_id = str(chat_id)
        self.base = f"https://api.telegram.org/bot{token}" if token else ""
        self.offset = 0

    @property
    def enabled(self) -> bool:
        return bool(self.token and self.chat_id)

    async def send(self, text: str, chat_id: str | None = None,
                   buttons: list[tuple[str, str]] | None = None) -> None:
        """buttons: [(label, https_url), ...] shown as one row of inline URL buttons."""
        if not self.enabled:
            print("\n----- ALERT -----\n" + text + ("\n" + str(buttons) if buttons else ""))
            return
        payload = {"chat_id": chat_id or self.chat_id, "text": text[:4000],
                   "parse_mode": "HTML", "disable_web_page_preview": True}
        btns = [{"text": t, "url": u} for t, u in (buttons or []) if u and u.startswith("https://")]
        if btns:
            payload["reply_markup"] = {"inline_keyboard": [btns]}
        try:
            r = await self.client.post(f"{self.base}/sendMessage", timeout=20, json=payload)
            if r.status_code != 200:
                log.warning("telegram send failed %s %s", r.status_code, r.text[:200])
        except Exception as e:
            log.warning("telegram send error: %s", e)

    async def updates(self) -> list[dict]:
        """Commands from the owner chat only (others are ignored)."""
        if not self.enabled:
            return []
        r = await self.client.get(f"{self.base}/getUpdates", timeout=40,
                                  params={"offset": self.offset, "timeout": 30})
        r.raise_for_status()
        out = []
        for u in r.json().get("result", []):
            self.offset = u["update_id"] + 1
            msg = u.get("message") or {}
            if str((msg.get("chat") or {}).get("id")) != self.chat_id:
                continue
            if (msg.get("text") or "").startswith("/"):
                out.append(msg)
        return out
