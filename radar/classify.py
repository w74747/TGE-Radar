"""Classify an opportunity, decide if it's reachable for a small account, and say how to enter.

Access levels:
  open       — any amount, no Alpha Points (HODLer Airdrops, Launchpool, Megadrop)
  points     — needs Binance Alpha Points (Alpha airdrops, TGE, Pre-TGE, Booster)
  restricted — VIP / institutional / invite-only → never alerted
"""
from __future__ import annotations

import re
from dataclasses import dataclass

ALPHA_URL = "https://www.binance.com/en/alpha"
SIMPLE_EARN_URL = "https://www.binance.com/en/simple-earn"
LAUNCHPOOL_URL = "https://www.binance.com/en/launchpool"

RESTRICTED = ("vip", "institutional", "invite-only", "invite only", "private sale",
              "kol ", "whitelist only", "corporate account")

POINTS_RE = re.compile(
    r"(?:at least|minimum(?: of)?|≥|>=)?\s*(\d{2,3})\s*\+?\s*(?:or more\s*)?(?:binance\s*)?alpha\s*points",
    re.I)
POINTS_RE2 = re.compile(r"alpha\s*points?\D{0,25}?(\d{2,3})", re.I)


@dataclass
class Opportunity:
    kind: str            # hodler | launchpool | booster | pretge | tge | alpha_airdrop | other
    label: str
    access: str          # open | points | restricted
    min_points: int | None
    enter_url: str
    how: str
    results: str


def min_points(text: str) -> int | None:
    for rx in (POINTS_RE, POINTS_RE2):
        m = rx.search(text or "")
        if m:
            n = int(m.group(1))
            if 20 <= n <= 500:
                return n
    return None


def classify(text: str) -> Opportunity:
    low = (text or "").lower()
    pts = min_points(text)
    if any(r in low for r in RESTRICTED):
        return Opportunity("other", "مقيّدة", "restricted", pts, "", "", "")
    if "hodler" in low:
        return Opportunity(
            "hodler", "🪂 HODLer Airdrop", "open", None, SIMPLE_EARN_URL,
            "احتفظ بـ BNB في Simple Earn (مرن أو مقفل) — أي مبلغ، والتوزيع حسب حصتك.",
            "التوزيع تلقائي عادةً خلال ساعات إلى 24 ساعة من الإعلان، وقبل الإدراج. "
            "الـ snapshot يكون لفترة سابقة، فلازم تكون مشترك قبل الإعلان.")
    if "launchpool" in low or "megadrop" in low:
        return Opportunity(
            "launchpool", "🌾 Launchpool / Megadrop", "open", None, LAUNCHPOOL_URL,
            "اقفل BNB أو FDUSD في المسبح — أي مبلغ، والمكافأة حسب حصتك.",
            "المكافآت تنحسب يومياً طول فترة الـ farming (عادةً أيام)، وتقدر تسحب متى ما بغيت.")
    if "booster" in low:
        return Opportunity(
            "booster", "⚡ Booster Program", "points", pts or 61, ALPHA_URL,
            "مهام on-chain بسيطة داخل Binance Wallet (Keyless). الحد عادةً أقل من الـ TGE.",
            "المكافآت تتوزع على مراحل حسب جدول الـ vesting للمشروع.")
    if "pre-tge" in low or "pre tge" in low or "prime sale" in low:
        return Opportunity(
            "pretge", "🎯 Pre-TGE", "points", pts, ALPHA_URL,
            "اشترك بـ BNB من بانر الحدث في Binance Wallet. تقدر تشترك بأقل من الحد الأقصى، "
            "والتوزيع pro-rata والزايد يرجع لك.",
            "الاشتراك يفتح ساعتين تقريباً. التوكنات تنقفل لين موعد الـ TGE اللي يحدده المشروع.")
    if "tge" in low or "token generation" in low:
        return Opportunity(
            "tge", "🚀 TGE", "points", pts, ALPHA_URL,
            "اشترك بـ BNB من بانر الحدث في Binance Wallet خلال فترة الاشتراك.",
            "بعد ما تنتهي فترة الاشتراك تستلم التوكنات وترجع لك الـ BNB الزايدة.")
    if "alpha" in low and ("airdrop" in low or "claim" in low):
        return Opportunity(
            "alpha_airdrop", "🎁 Alpha Airdrop", "points", pts, ALPHA_URL,
            "استلم من صفحة Alpha Events. الاستلام يستهلك تقريباً 15 نقطة.",
            "نافذة الاستلام لين 24 ساعة، ومن يسبق يلحق. إذا بقت كمية، الحد ينزل 5 نقاط كل 5 دقايق. "
            "التوكنات توصل خلال يوم إلى يومين.")
    return Opportunity("other", "📌 فرصة", "points" if pts else "open", pts, ALPHA_URL, "", "")


def reachable(op: Opportunity, my_points: int) -> bool:
    """Only opportunities a small account can actually join."""
    if op.access == "restricted":
        return False
    if op.access == "open":
        return op.kind != "other"
    if op.min_points is not None:
        return my_points >= op.min_points
    # threshold not announced yet: only tell users who are already collecting points
    return my_points >= 61


def card(op: Opportunity, title: str, my_points: int) -> str:
    lines = [f"<b>{op.label}</b>", title.strip()[:500], ""]
    if op.access == "open":
        lines.append("✅ مفتوحة لأي مبلغ — بدون نقاط Alpha")
    elif op.min_points:
        lines.append(f"🟡 تحتاج {op.min_points}+ نقطة Alpha (عندك {my_points})")
    else:
        lines.append(f"🟡 تحتاج نقاط Alpha — الحد يُعلن لاحقاً (عندك {my_points})")
    if op.how:
        lines.append(f"<b>كيف تدخل:</b> {op.how}")
    if op.results:
        lines.append(f"<b>متى النتيجة:</b> {op.results}")
    return "\n".join(lines)
