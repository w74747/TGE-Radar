import asyncio
from datetime import date, timedelta

import httpx

from radar import commands, points, risk
from radar.config import Settings
from radar.db import Store
from radar.main import Radar
from radar.sources import alpha, announcements
from radar.telegram import Telegram

ALPHA_V1 = {"code": "000000", "success": True, "data": [
    {"alphaId": "ALPHA_1", "symbol": "OLD", "name": "Old", "chainId": "56", "contractAddress": "0xold",
     "onlineTge": False, "onlineAirdrop": False},
]}
ALPHA_V2 = {"code": "000000", "success": True, "data": [
    {"alphaId": "ALPHA_1", "symbol": "OLD", "name": "Old", "chainId": "56", "contractAddress": "0xold",
     "onlineTge": True, "onlineAirdrop": False},
    {"alphaId": "ALPHA_2", "symbol": "NEW", "name": "Newcoin", "chainId": "56", "chainName": "BSC",
     "contractAddress": "0xAbC", "marketCap": "12500000", "fdv": "90000000", "liquidity": "800000",
     "onlineTge": False, "onlineAirdrop": False, "mulPoint": 4},
]}
GOPLUS = {"code": 1, "result": {"0xabc": {
    "holder_count": "1200", "is_open_source": "1", "is_honeypot": "0", "is_mintable": "1",
    "buy_tax": "0", "sell_tax": "0",
    "holders": [{"address": "0x000000000000000000000000000000000000dead", "percent": "0.10", "is_locked": 0},
                {"address": "0x1", "percent": "0.45", "is_locked": 0},
                {"address": "0x2", "percent": "0.20", "is_locked": 0},
                {"address": "0x3", "percent": "0.05", "is_locked": 1}]}}}
ANN = {"data": {"catalogs": [
    {"catalogId": 48, "catalogName": "New Cryptocurrency Listing", "articles": [
        {"id": 1, "code": "abc", "title": "Binance Wallet Exclusive Pre-TGE: XYZ", "releaseDate": 1},
        {"id": 2, "code": "def", "title": "Binance Will Delist FOO", "releaseDate": 1}]},
    {"catalogId": 161, "catalogName": "Delisting", "articles": [
        {"id": 3, "code": "ghi", "title": "TGE something in ignored catalog", "releaseDate": 1}]}]}}


def make_client(state):
    def handler(req: httpx.Request):
        u = str(req.url)
        if "alpha/all/token/list" in u:
            return httpx.Response(200, json=state["alpha"])
        if "gopluslabs" in u:
            return httpx.Response(200, json=GOPLUS)
        if "cms/article" in u:
            return httpx.Response(200, json=state["ann"])
        return httpx.Response(404)
    return httpx.AsyncClient(transport=httpx.MockTransport(handler))


class FakeTG(Telegram):
    def __init__(self):
        self.sent = []
        self.chat_id = "1"; self.token = ""
    async def send(self, text, chat_id=None, buttons=None):
        self.sent.append(text)
        self.buttons = getattr(self, "buttons", []) + [buttons]


def test_points_rules():
    assert points.balance_points(99) == 0
    assert points.balance_points(100) == 1
    assert points.balance_points(1500) == 2
    assert points.balance_points(100_000) == 4
    assert points.volume_points(1) == 0
    assert points.volume_points(2) == 1
    assert points.volume_points(64) == 6
    assert points.volume_points(8192) == 13
    assert points.daily_points(50, 1000) == 0  # zero balance -> volume doesn't count
    p = points.plan(1500, 64, target=200)
    assert p.daily == 8 and p.total_15d == 120 and p.days_to_target is None
    assert p.volume_needed_per_day == 2 ** (14 - 2)


def test_risk_scoring():
    data = GOPLUS["result"]["0xabc"]
    r = risk.score_goplus("56", "0xabc", data)
    assert round(r.top10_pct) == 80
    assert round(r.top10_free_pct) == 65  # excludes burn + locked
    assert round(r.biggest_pct) == 45
    assert r.verdict == "🔴" and r.score >= 50
    assert any("سك" in f for f in r.flags)


def test_end_to_end_alpha_and_announcements():
    async def run():
        state = {"alpha": ALPHA_V1, "ann": ANN}
        client = make_client(state)
        s = Settings(); s.silent_first_run = True; s.alpha_new_alerts = True
        tg = FakeTG()
        radar = Radar(s, Store(":memory:"), client, tg)
        # first run is silent
        assert await radar.alpha_once() == 0
        assert await radar.announce_once() == 0
        assert tg.sent == []
        # new token + TGE flag flip
        state["alpha"] = ALPHA_V2
        radar.set_points(100)
        n = await radar.alpha_once()
        assert n == 2
        joined = "\n".join(tg.sent)
        assert "TGE" in joined and "NEW" in joined and "x4" in joined and "🔴" in joined
        # new keyword announcement appears
        state["ann"] = {"data": {"catalogs": [{"catalogId": 48, "articles": [
            {"id": 9, "code": "zz", "title": "Introducing ABC on Binance HODLer Airdrops"}]}]}}
        assert await radar.announce_once() == 1
        assert "HODLer" in tg.sent[-1] and "أي مبلغ" in tg.sent[-1]
        assert ("📄 التفاصيل", "https://www.binance.com/en/support/announcement/zz") in tg.buttons[-1]
        # commands
        assert "تقدير" in await radar.handle("/points 1500 64 200")
        assert "درجة المخاطر" in await radar.handle("/risk bsc 0xAbC")
        d = (date.today() + timedelta(days=2)).isoformat()
        assert "تم حفظ" in await radar.handle(f"/unlock btw {d} test")
        assert "BTW" in await radar.handle("/unlocks")
        assert await radar.unlocks_once() == 1     # 3-day reminder
        assert await radar.unlocks_once() == 0     # not repeated
        await client.aclose()
    asyncio.run(run())


def test_announcement_catalog_filter_and_keywords():
    async def run():
        client = make_client({"ann": ANN})
        items = await announcements.fetch(client)
        assert [i["id"] for i in items] == [1, 2]
        store = Store(":memory:")
        hits = announcements.diff(store, items, Settings().keywords, silent=False)
        assert [h["id"] for h in hits] == [1]
        await client.aclose()
    asyncio.run(run())


def test_unlock_alert_sequence():
    rows = [{"id": 1, "symbol": "A", "unlock_date": "2027-01-10", "note": "",
             "notified_3d": 0, "notified_1d": 0, "notified_0d": 0}]
    due = commands.due_unlock_alerts(rows, today=date(2027, 1, 10))
    assert len(due) == 1 and due[0][1] == ["notified_3d", "notified_1d", "notified_0d"]
    assert "اليوم" in due[0][2]
    due = commands.due_unlock_alerts(rows, today=date(2027, 1, 8))
    assert due[0][1] == ["notified_3d"] and "بعد 2 يوم" in due[0][2]
    assert commands.due_unlock_alerts(rows, today=date(2027, 1, 1)) == []


def test_x_noise_filtered():
    from radar.sources import x_feed
    s = Settings()
    posts = [
        {"id": "1", "account": "BinanceWallet", "text": "Binance Wallet Prediction Markets will undergo scheduled integration upgrade on Dec 14"},
        {"id": "2", "account": "BinanceWallet", "text": "Prediction Markets are not provided by Binance ADGM entities ... Binance Wallet Services"},
        {"id": "3", "account": "BinanceWallet", "text": "#BallerSquad S1 is LIVE on Binance Wallet! top 100 on the leaderboard share 30,000 USDT"},
        {"id": "4", "account": "BinanceWallet", "text": "Binance Wallet Exclusive TGE: $ABC goes live Dec 16. You need 200 Alpha Points to join"},
        {"id": "5", "account": "binance", "text": "Binance HODLer Airdrops: XYZ"},
    ]
    hits = x_feed.diff(Store(":memory:"), posts, s.keywords, False, s.excludes)
    assert [h["id"] for h in hits] == ["4", "5"]


def test_classify_and_reachability():
    from radar import classify as c
    hod = c.classify("Introducing XYZ (XYZ) on Binance HODLer Airdrops!")
    assert hod.kind == "hodler" and c.reachable(hod, 0)
    lp = c.classify("Binance Launchpool: Farm ABC by staking BNB and FDUSD")
    assert lp.access == "open" and c.reachable(lp, 0)
    pre = c.classify("Binance Wallet Exclusive Pre-TGE: $ABC. You need at least 230 Alpha Points to join")
    assert pre.kind == "pretge" and pre.min_points == 230
    assert not c.reachable(pre, 100) and c.reachable(pre, 240)
    boost = c.classify("ABC Booster Program is live on Binance Wallet")
    assert boost.min_points == 61 and c.reachable(boost, 75) and not c.reachable(boost, 0)
    unknown = c.classify("Binance Wallet Pre-TGE for ABC coming soon")
    assert unknown.min_points is None and not c.reachable(unknown, 0) and c.reachable(unknown, 70)
    vip = c.classify("VIP exclusive HODLer airdrop for institutional clients")
    assert vip.access == "restricted" and not c.reachable(vip, 999)
    ad = c.classify("Binance Alpha airdrop claim opens: users with ≥ 240 Binance Alpha Points")
    assert ad.kind == "alpha_airdrop" and ad.min_points == 240


def test_mypoints_command_and_filtering():
    async def run():
        client = make_client({"alpha": ALPHA_V1, "ann": ANN})
        tg = FakeTG()
        radar = Radar(Settings(), Store(":memory:"), client, tg)
        assert radar.my_points == 0
        assert "سجلت" in await radar.handle("/mypoints 80")
        assert radar.my_points == 80
        assert "80" in await radar.handle("/status")
        assert await radar.offer("Binance Wallet Pre-TGE: ABC, 230 Alpha Points required", "https://x.com/a/status/1") is False
        assert await radar.offer("ABC Booster Program live", "https://x.com/a/status/2") is True
        await client.aclose()
    asyncio.run(run())
