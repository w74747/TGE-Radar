"""Binance Alpha token list watcher (public, documented endpoint, read-only).

Detects:
  * a brand-new token added to Alpha
  * a token whose TGE / airdrop flag just switched on
"""
from __future__ import annotations

from dataclasses import dataclass

import httpx

URL = "https://www.binance.com/bapi/defi/v1/public/wallet-direct/buw/wallet/cex/alpha/all/token/list"
SOURCE = "alpha"
FLAG_FIELDS = ("onlineTge", "onlineAirdrop")


@dataclass
class AlphaEvent:
    kind: str          # "new" | "tge_on" | "airdrop_on"
    token: dict


def _key(t: dict) -> str:
    return str(t.get("alphaId") or t.get("tokenId") or f"{t.get('chainId')}:{t.get('contractAddress')}")


def _snapshot(t: dict) -> dict:
    keep = ("alphaId", "tokenId", "symbol", "name", "chainId", "chainName", "contractAddress",
            "listingTime", "onlineTge", "onlineAirdrop", "mulPoint", "holders",
            "marketCap", "fdv", "liquidity", "price", "listingCex")
    return {k: t.get(k) for k in keep}


async def fetch(client: httpx.AsyncClient) -> list[dict]:
    resp = await client.get(URL, timeout=20, headers={"User-Agent": "Mozilla/5.0"})
    resp.raise_for_status()
    body = resp.json()
    data = body.get("data") or []
    return data if isinstance(data, list) else []


def diff(store, tokens: list[dict], silent: bool) -> list[AlphaEvent]:
    events: list[AlphaEvent] = []
    for t in tokens:
        k = _key(t)
        prev = store.get(SOURCE, k)
        snap = _snapshot(t)
        if prev is None:
            if not silent:
                events.append(AlphaEvent("new", snap))
        else:
            if not prev.get("onlineTge") and snap.get("onlineTge"):
                events.append(AlphaEvent("tge_on", snap))
            if not prev.get("onlineAirdrop") and snap.get("onlineAirdrop"):
                events.append(AlphaEvent("airdrop_on", snap))
        store.upsert(SOURCE, k, snap)
    return events


def _money(v) -> str:
    try:
        v = float(v)
    except (TypeError, ValueError):
        return "—"
    for unit, div in (("B", 1e9), ("M", 1e6), ("K", 1e3)):
        if v >= div:
            return f"${v/div:.2f}{unit}"
    return f"${v:,.2f}"


def format_event(e: AlphaEvent) -> str:
    t = e.token
    title = {"new": "🆕 توكن جديد في Binance Alpha",
             "tge_on": "🚀 حدث TGE انفتح في Binance Alpha",
             "airdrop_on": "🎁 إيردروب Alpha انفتح"}[e.kind]
    lines = [f"<b>{title}</b>",
             f"<b>{t.get('symbol')}</b> — {t.get('name') or ''}",
             f"الشبكة: {t.get('chainName') or t.get('chainId')}"]
    if t.get("contractAddress"):
        lines.append(f"العقد: <code>{t['contractAddress']}</code>")
    lines.append(f"القيمة السوقية: {_money(t.get('marketCap'))} | FDV: {_money(t.get('fdv'))} | السيولة: {_money(t.get('liquidity'))}")
    if t.get("mulPoint") and str(t.get("mulPoint")) not in ("1", "1.0"):
        lines.append(f"مضاعف النقاط: x{t['mulPoint']}")
    if e.kind != "new":
        lines.append("👉 افتح تطبيق Binance ← Wallet ← Alpha وتأكد من شروط الحدث واشترك بنفسك.")
    return "\n".join(lines)
