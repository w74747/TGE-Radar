"""Optional X (Twitter) watcher via the official X API v2.

Reading user timelines requires a paid X API plan. Leave X_BEARER_TOKEN empty to disable.
"""
from __future__ import annotations

import httpx

from ..filters import match

API = "https://api.x.com/2"
SOURCE = "x"


async def _user_id(client: httpx.AsyncClient, headers: dict, username: str, cache: dict) -> str | None:
    if username in cache:
        return cache[username]
    r = await client.get(f"{API}/users/by/username/{username}", headers=headers, timeout=20)
    r.raise_for_status()
    uid = (r.json().get("data") or {}).get("id")
    cache[username] = uid
    return uid


async def fetch(client: httpx.AsyncClient, bearer: str, accounts: list[str], cache: dict) -> list[dict]:
    headers = {"Authorization": f"Bearer {bearer}"}
    out = []
    for acc in accounts:
        uid = await _user_id(client, headers, acc, cache)
        if not uid:
            continue
        r = await client.get(f"{API}/users/{uid}/tweets", headers=headers, timeout=20,
                             params={"max_results": 10, "exclude": "replies,retweets"})
        r.raise_for_status()
        for t in r.json().get("data") or []:
            out.append({"id": t["id"], "text": t.get("text", ""), "account": acc})
    return out


def diff(store, posts: list[dict], keywords: list[str], silent: bool, excludes: list[str] = ()) -> list[dict]:
    hits = []
    for p in posts:
        if store.is_seen(SOURCE, p["id"]):
            continue
        store.upsert(SOURCE, p["id"], p)
        kw = match(p["text"], keywords, list(excludes))
        if kw and not silent:
            hits.append({**p, "keywords": kw})
    return hits


def format_hit(p: dict) -> str:
    return (f"<b>𝕏 @{p['account']}</b>\n{p['text'][:600]}\n"
            f"https://x.com/{p['account']}/status/{p['id']}")


def url(p: dict) -> str:
    return f"https://x.com/{p['account']}/status/{p['id']}"
