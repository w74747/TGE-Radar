"""Binance announcements watcher.

Uses the same CMS feed the binance.com announcements page loads. Binance does not
document it as a public API, so treat it as best-effort (the bot keeps running if it fails).
"""
from __future__ import annotations

import httpx

from ..filters import match

URL = "https://www.binance.com/bapi/composite/v1/public/cms/article/list/query"
SOURCE = "announce"
# 48 = New Cryptocurrency Listing, 49 = Latest Binance News, 93 = Latest Activities
CATALOGS = (48, 49, 93)


async def fetch(client: httpx.AsyncClient, page_size: int = 20) -> list[dict]:
    out: list[dict] = []
    resp = await client.get(URL, params={"type": 1, "pageNo": 1, "pageSize": page_size},
                            timeout=20, headers={"User-Agent": "Mozilla/5.0"})
    resp.raise_for_status()
    body = resp.json()
    for cat in (body.get("data") or {}).get("catalogs") or []:
        if CATALOGS and cat.get("catalogId") not in CATALOGS:
            continue
        for a in cat.get("articles") or []:
            out.append({"id": a.get("id"), "code": a.get("code"), "title": a.get("title") or "",
                        "releaseDate": a.get("releaseDate"), "catalog": cat.get("catalogName")})
    return out


def matches(title: str, keywords: list[str]) -> list[str]:
    low = title.lower()
    return [k for k in keywords if k.lower() in low]


def diff(store, items: list[dict], keywords: list[str], silent: bool, excludes: list[str] = ()) -> list[dict]:
    hits = []
    for a in items:
        key = str(a.get("id") or a.get("code"))
        if store.is_seen(SOURCE, key):
            continue
        store.upsert(SOURCE, key, a)
        kw = match(a["title"], keywords, list(excludes))
        if kw and not silent:
            hits.append({**a, "keywords": kw})
    return hits


def format_hit(a: dict) -> str:
    url = f"https://www.binance.com/en/support/announcement/{a['code']}" if a.get("code") else ""
    return (f"<b>📢 إعلان Binance مهم</b>\n{a['title']}\n"
            f"الكلمات: {', '.join(a['keywords'])}\n{url}")


def url(a: dict) -> str:
    return f"https://www.binance.com/en/support/announcement/{a['code']}" if a.get("code") else ""
