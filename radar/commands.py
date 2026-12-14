"""Telegram command handlers (pure functions where possible, easy to test)."""
from __future__ import annotations

from datetime import date

from . import points, risk

HELP = """<b>📡 TGE Radar</b>
البوت يرصد وينبّه فقط — الاشتراك والتداول يدوي منك.

/status — حالة البوت
/mypoints 75 — سجّل نقاط Alpha حقتك (تحدد أي فرص توصلك)
/points رصيد حجم_شراء_يومي [الهدف] [المصروف]
   مثال: <code>/points 1500 64 200</code>
/risk شبكة عقد — فحص تركّز الإمداد ومخاطر العقد
   مثال: <code>/risk bsc 0x...</code>
/unlock رمز YYYY-MM-DD [ملاحظة] — تذكير بفك القفل
/unlocks — قائمة التذكيرات
/delunlock رقم — حذف تذكير"""


def cmd_points(args: list[str]) -> str:
    try:
        bal = float(args[0]); vol = float(args[1])
        target = int(args[2]) if len(args) > 2 else 0
        spent = int(args[3]) if len(args) > 3 else 0
    except (IndexError, ValueError):
        return "الصيغة: /points رصيد حجم_شراء_يومي [الهدف] [المصروف]\nمثال: /points 1500 64 200"
    p = points.plan(bal, vol, target, spent)
    b = points.balance_points(bal); v = points.volume_points(vol)
    lines = [f"<b>🧮 تقدير نقاط Alpha</b>",
             f"نقاط الرصيد/يوم: {b} | نقاط الحجم/يوم: {v if b else 0}",
             f"المجموع اليومي: {p.daily}",
             f"المتوقع خلال 15 يوم: {p.total_15d}"]
    if b == 0:
        lines.append("⚠️ رصيدك أقل من $100 — نقاط الحجم ما تنحسب.")
    if target:
        if p.days_to_target:
            lines.append(f"✅ توصل {target} نقطة بعد ~{p.days_to_target} يوم")
        else:
            lines.append(f"❌ ما توصل {target} نقطة خلال 15 يوم بهذا المعدل")
        if p.volume_needed_per_day is not None:
            lines.append(f"حجم الشراء اليومي المطلوب: ~${p.volume_needed_per_day:,.0f}")
    lines.append("ℹ️ تقدير حسب القواعد المنشورة؛ تأكد من الرقم الفعلي في التطبيق. "
                 "تكلفة الحجم = الانزلاق + الرسوم، احسبها قبل.")
    return "\n".join(lines)


def parse_unlock(args: list[str]) -> tuple[str, date, str] | str:
    try:
        sym = args[0]
        d = date.fromisoformat(args[1])
    except (IndexError, ValueError):
        return "الصيغة: /unlock رمز YYYY-MM-DD [ملاحظة]\nمثال: /unlock BTW 2027-01-15 Pre-TGE"
    return sym, d, " ".join(args[2:])


def format_unlocks(rows) -> str:
    if not rows:
        return "ما فيه تذكيرات فك قفل."
    today = date.today()
    out = ["<b>🔓 مواعيد فك القفل</b>"]
    for r in rows:
        d = date.fromisoformat(r["unlock_date"])
        out.append(f"#{r['id']} {r['symbol']} — {d} (بعد {(d - today).days} يوم) {r['note'] or ''}")
    return "\n".join(out)


def due_unlock_alerts(rows, today: date | None = None) -> list[tuple[int, list[str], str]]:
    """Return (id, columns_to_mark, message) for reminders due now — at most one message per row."""
    today = today or date.today()
    out = []
    for r in rows:
        days = (date.fromisoformat(r["unlock_date"]) - today).days
        cols = [c for c, n in (("notified_3d", 3), ("notified_1d", 1), ("notified_0d", 0))
                if days <= n and not r[c]]
        if cols:
            when = "اليوم" if days <= 0 else f"بعد {days} يوم"
            out.append((r["id"], cols,
                        f"<b>🔓 فك قفل {r['symbol']} {when}</b> ({r['unlock_date']})\n"
                        f"{r['note'] or ''}\nراقب ضغط البيع وقرر خطتك قبل الموعد."))
    return out


async def cmd_risk(client, args: list[str], red: float, yellow: float) -> str:
    if len(args) < 2:
        return "الصيغة: /risk شبكة عقد\nالشبكات: bsc, eth, base, arb, sol"
    rep = await risk.check_token(client, args[0], args[1], red, yellow)
    return f"<b>🔍 فحص {args[1][:10]}…</b>\n{rep.summary_ar()}"
