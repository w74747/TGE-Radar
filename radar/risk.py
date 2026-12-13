"""On-chain risk check via GoPlus Security (free public API, no key needed).

Gives: supply concentration in the top-10 wallets, honeypot / mint / tax / owner flags,
and a simple 0-100 risk score with a traffic-light verdict.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import httpx

GOPLUS = "https://api.gopluslabs.io/api/v1"
BURN_ADDRESSES = {
    "0x000000000000000000000000000000000000dead",
    "0x0000000000000000000000000000000000000000",
}

# Binance Alpha chainId -> GoPlus chain id ("solana" uses its own endpoint)
CHAIN_MAP = {"56": "56", "1": "1", "8453": "8453", "42161": "42161",
             "137": "137", "CT_501": "solana", "501": "solana"}
CHAIN_ALIASES = {"bsc": "56", "bnb": "56", "eth": "1", "ethereum": "1", "base": "8453",
                 "arb": "42161", "arbitrum": "42161", "polygon": "137", "sol": "CT_501",
                 "solana": "CT_501"}


@dataclass
class RiskReport:
    chain: str
    address: str
    ok: bool = True
    error: str = ""
    holder_count: int | None = None
    top10_pct: float | None = None          # all top-10 wallets
    top10_free_pct: float | None = None     # excluding burn + locked wallets
    biggest_pct: float | None = None
    flags: list[str] = field(default_factory=list)
    score: int = 0                          # 0 = clean, 100 = very risky
    verdict: str = "⚪"

    def summary_ar(self) -> str:
        if not self.ok:
            return f"⚪ فحص المخاطر غير متاح: {self.error}"
        lines = [f"{self.verdict} درجة المخاطر: {self.score}/100"]
        if self.top10_pct is not None:
            lines.append(f"• أكبر 10 محافظ: {self.top10_pct:.1f}% (بدون المحروق/المقفل: {self.top10_free_pct:.1f}%)")
        if self.biggest_pct is not None:
            lines.append(f"• أكبر محفظة: {self.biggest_pct:.1f}%")
        if self.holder_count is not None:
            lines.append(f"• عدد الحاملين: {self.holder_count:,}")
        for f in self.flags:
            lines.append(f"⚠️ {f}")
        return "\n".join(lines)


def _f(v, default=0.0) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def score_goplus(chain: str, address: str, data: dict, red: float = 60, yellow: float = 35) -> RiskReport:
    r = RiskReport(chain=chain, address=address)
    holders = data.get("holders") or []
    pct = lambda h: _f(h.get("percent")) * 100  # GoPlus gives a fraction
    top = holders[:10]
    if top:
        r.top10_pct = sum(pct(h) for h in top)
        free = [h for h in top
                if (h.get("address") or "").lower() not in BURN_ADDRESSES and not int(_f(h.get("is_locked")))]
        r.top10_free_pct = sum(pct(h) for h in free)
        r.biggest_pct = max((pct(h) for h in free), default=0.0)
    if data.get("holder_count") not in (None, ""):
        r.holder_count = int(_f(data.get("holder_count")))

    score = 0
    conc = r.top10_free_pct if r.top10_free_pct is not None else r.top10_pct
    if conc is not None:
        if conc >= red:
            score += 40; r.flags.append(f"تركّز عالي جداً: {conc:.0f}% من الإمداد في 10 محافظ")
        elif conc >= yellow:
            score += 20; r.flags.append(f"تركّز متوسط: {conc:.0f}% في 10 محافظ")
    if (r.biggest_pct or 0) >= 20:
        score += 10; r.flags.append(f"محفظة واحدة تملك {r.biggest_pct:.0f}%")

    checks = [
        ("is_honeypot", 60, "Honeypot — ما تقدر تبيع"),
        ("cannot_sell_all", 25, "ما تقدر تبيع كل الكمية"),
        ("owner_change_balance", 30, "المالك يقدر يغيّر الأرصدة"),
        ("hidden_owner", 20, "مالك مخفي"),
        ("can_take_back_ownership", 20, "يقدر يسترجع الملكية"),
        ("is_mintable", 10, "قابل لسك توكنات جديدة"),
        ("transfer_pausable", 10, "التحويل قابل للإيقاف"),
        ("is_blacklisted", 10, "فيه قائمة حظر"),
        ("selfdestruct", 20, "العقد فيه selfdestruct"),
    ]
    for key, w, label in checks:
        if str(data.get(key, "0")) == "1":
            score += w; r.flags.append(label)
    if str(data.get("is_open_source", "1")) == "0":
        score += 15; r.flags.append("العقد غير موثّق (مو open source)")
    tax = max(_f(data.get("buy_tax")), _f(data.get("sell_tax"))) * 100
    if tax >= 10:
        score += 20; r.flags.append(f"ضريبة عالية {tax:.0f}%")
    if r.holder_count is not None and r.holder_count < 300:
        score += 5; r.flags.append(f"عدد حاملين قليل ({r.holder_count})")

    r.score = min(score, 100)
    r.verdict = "🔴" if r.score >= 50 else ("🟡" if r.score >= 20 else "🟢")
    return r


async def check_token(client: httpx.AsyncClient, chain: str, address: str,
                      red: float = 60, yellow: float = 35) -> RiskReport:
    chain = CHAIN_ALIASES.get(str(chain).lower(), str(chain))
    gp_chain = CHAIN_MAP.get(chain)
    if not gp_chain or not address:
        return RiskReport(chain=chain, address=address, ok=False, error="شبكة غير مدعومة أو بدون عقد")
    try:
        if gp_chain == "solana":
            url = f"{GOPLUS}/solana/token_security"
        else:
            url = f"{GOPLUS}/token_security/{gp_chain}"
        resp = await client.get(url, params={"contract_addresses": address}, timeout=20)
        resp.raise_for_status()
        body = resp.json()
        result = body.get("result") or {}
        data = result.get(address.lower()) or result.get(address) or (next(iter(result.values()), None) if result else None)
        if not data:
            return RiskReport(chain=chain, address=address, ok=False, error="GoPlus ما عنده بيانات بعد")
        return score_goplus(chain, address, data, red, yellow)
    except Exception as e:  # network / parse errors shouldn't kill the loop
        return RiskReport(chain=chain, address=address, ok=False, error=type(e).__name__)
