"""Entry point: runs all watchers + the Telegram command loop concurrently.

    python -m radar.main
"""
from __future__ import annotations

import asyncio
import logging
import time

import httpx

from . import classify, commands, risk
from .config import Settings
from .db import Store
from .sources import alpha, announcements, x_feed
from .telegram import Telegram

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("radar")
logging.getLogger("httpx").setLevel(logging.WARNING)


class Radar:
    def __init__(self, settings: Settings, store: Store, client: httpx.AsyncClient, tg: Telegram):
        self.s, self.store, self.client, self.tg = settings, store, client, tg
        self.started = time.time()
        self.stats = {"alpha": "—", "announce": "—", "x": "معطّل" if not settings.x_bearer else "—"}
        self._x_cache: dict = {}

    # ---- user points (persisted) -------------------------------------
    @property
    def my_points(self) -> int:
        v = self.store.get("settings", "my_points")
        return int(v["value"]) if v else self.s.my_points

    def set_points(self, n: int) -> None:
        self.store.upsert("settings", "my_points", {"value": int(n)})

    async def offer(self, text: str, details_url: str) -> bool:
        """Classify, drop if not reachable, otherwise send a card with buttons."""
        op = classify.classify(text)
        if not classify.reachable(op, self.my_points):
            log.info("skipped (%s/%s): %s", op.kind, op.access, text[:80].replace("\n", " "))
            return False
        await self.tg.send(classify.card(op, text, self.my_points),
                           buttons=[("🚀 ادخل الفرصة", op.enter_url), ("📄 التفاصيل", details_url)])
        return True

    def _silent(self, source: str) -> bool:
        return self.s.silent_first_run and not self.store.has_any(source)

    # ---- watchers -------------------------------------------------
    async def alpha_once(self) -> int:
        tokens = await alpha.fetch(self.client)
        events = alpha.diff(self.store, tokens, self._silent(alpha.SOURCE))
        sent = 0
        for e in events:
            t = e.token
            if e.kind == "new" and not self.s.alpha_new_alerts:
                continue
            if e.kind != "new":
                op = classify.classify("Binance Alpha TGE" if e.kind == "tge_on" else "Binance Alpha airdrop claim")
                if not classify.reachable(op, self.my_points):
                    log.info("skipped alpha %s %s (points)", e.kind, t.get("symbol"))
                    continue
            msg = alpha.format_event(e)
            if t.get("contractAddress"):
                rep = await risk.check_token(self.client, str(t.get("chainId")), t["contractAddress"],
                                             self.s.top10_red, self.s.top10_yellow)
                msg += "\n\n" + rep.summary_ar()
            await self.tg.send(msg, buttons=[("🚀 افتح Binance Alpha", classify.ALPHA_URL)])
            sent += 1
        log.info("alpha: %d tokens, %d events", len(tokens), len(events))
        self.stats["alpha"] = f"{len(tokens)} توكن، آخر فحص {time.strftime('%H:%M:%S')}"
        return sent

    async def announce_once(self) -> int:
        items = await announcements.fetch(self.client)
        hits = announcements.diff(self.store, items, self.s.keywords, self._silent(announcements.SOURCE), self.s.excludes)
        for h in hits:
            await self.offer(h["title"], announcements.url(h))
        log.info("announce: %d items, %d hits", len(items), len(hits))
        self.stats["announce"] = f"{len(items)} إعلان، آخر فحص {time.strftime('%H:%M:%S')}"
        return len(hits)

    async def x_once(self) -> int:
        posts = await x_feed.fetch(self.client, self.s.x_bearer, self.s.x_accounts, self._x_cache)
        hits = x_feed.diff(self.store, posts, self.s.keywords, self._silent(x_feed.SOURCE), self.s.excludes)
        for h in hits:
            await self.offer(h["text"], x_feed.url(h))
        self.stats["x"] = f"{len(posts)} تغريدة، آخر فحص {time.strftime('%H:%M:%S')}"
        return len(hits)

    async def unlocks_once(self) -> int:
        due = commands.due_unlock_alerts(self.store.list_unlocks())
        for uid, cols, msg in due:
            await self.tg.send(msg)
            for col in cols:
                self.store.mark_unlock(uid, col)
        return len(due)

    async def loop(self, name: str, fn, interval: int):
        backoff = interval
        while True:
            try:
                await fn()
                backoff = interval
            except Exception as e:
                log.warning("%s failed: %s", name, e)
                code = getattr(getattr(e, "response", None), "status_code", None)
                self.stats[name] = f"خطأ: {type(e).__name__}" + (f" ({code})" if code else "")
                backoff = min(backoff * 2, 1800)
            await asyncio.sleep(backoff)

    # ---- commands -------------------------------------------------
    async def handle(self, text: str) -> str:
        parts = text.strip().split()
        cmd = parts[0].split("@")[0].lower()
        args = parts[1:]
        if cmd in ("/start", "/help"):
            return commands.HELP
        if cmd == "/status":
            up = int((time.time() - self.started) / 60)
            return ("<b>📡 الحالة</b>\n"
                    f"يعمل منذ {up} دقيقة\n"
                    f"Alpha: {self.stats['alpha']}\n"
                    f"الإعلانات: {self.stats['announce']}\n"
                    f"X: {self.stats['x']}\n"
                    f"نقاط Alpha المسجلة: {self.my_points} "
                    f"({'فرص بدون نقاط فقط' if self.my_points < 61 else 'تشمل فرص Alpha المناسبة'})")
        if cmd == "/mypoints":
            try:
                n = int(args[0]); assert 0 <= n <= 1000
            except (IndexError, ValueError, AssertionError):
                return f"نقاطك المسجلة: {self.my_points}\nللتحديث: /mypoints 75"
            self.set_points(n)
            return (f"✅ سجلت نقاطك: {n}\n"
                    + ("بتوصلك فرص بدون نقاط بس (HODLer، Launchpool، Megadrop)." if n < 61
                       else "بتوصلك كمان فرص Alpha اللي حدها ≤ نقاطك."))
        if cmd == "/points":
            return commands.cmd_points(args)
        if cmd == "/risk":
            return await commands.cmd_risk(self.client, args, self.s.top10_red, self.s.top10_yellow)
        if cmd == "/unlock":
            p = commands.parse_unlock(args)
            if isinstance(p, str):
                return p
            uid = self.store.add_unlock(*p)
            return f"✅ تم حفظ التذكير #{uid}: {p[0].upper()} في {p[1]} (أنبهك قبل 3 أيام ويوم ويوم الفك)"
        if cmd == "/unlocks":
            return commands.format_unlocks(self.store.list_unlocks())
        if cmd == "/delunlock":
            try:
                return "🗑️ تم الحذف" if self.store.delete_unlock(int(args[0])) else "ما لقيت هذا الرقم"
            except (IndexError, ValueError):
                return "الصيغة: /delunlock رقم"
        return "أمر غير معروف. /help"

    async def command_loop(self):
        while True:
            try:
                for msg in await self.tg.updates():
                    reply = await self.handle(msg["text"])
                    await self.tg.send(reply, chat_id=str(msg["chat"]["id"]))
            except Exception as e:
                log.warning("command loop: %s", e)
                await asyncio.sleep(5)
            if not self.tg.enabled:
                await asyncio.sleep(3600)

    async def run(self):
        await self.tg.send("📡 <b>TGE Radar اشتغل</b>\nأرسل /help لعرض الأوامر.")
        tasks = [
            self.loop("alpha", self.alpha_once, self.s.alpha_interval),
            self.loop("announce", self.announce_once, self.s.announce_interval),
            self.loop("unlocks", self.unlocks_once, self.s.unlock_check_interval),
            self.command_loop(),
        ]
        if self.s.x_bearer:
            tasks.append(self.loop("x", self.x_once, self.s.x_interval))
        await asyncio.gather(*tasks)


async def amain():
    s = Settings()
    if not s.telegram_enabled:
        log.warning("TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID not set — alerts will print to stdout")
    async with httpx.AsyncClient(follow_redirects=True) as client:
        radar = Radar(s, Store(s.db_path), client, Telegram(client, s.telegram_token, s.telegram_chat_id))
        await radar.run()


if __name__ == "__main__":
    asyncio.run(amain())
