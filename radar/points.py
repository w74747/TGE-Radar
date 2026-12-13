"""Binance Alpha Points estimator.

Rules as published by Binance (verify in the app — Binance changes them):
  * Balance points/day:  $100-999 -> 1, $1k-9.9k -> 2, $10k-99.9k -> 3, $100k+ -> 4
  * Volume points/day:   floor(log2(buy volume in USD)); $2 -> 1, $4 -> 2, $8 -> 3 ...
    (only Alpha-token BUY volume counts; a promo multiplier may apply)
  * If balance points are 0 that day, volume points do not count.
  * Your total = sum of the last 15 days, minus points spent (e.g. ~15 per event).
"""
from __future__ import annotations

import math
from dataclasses import dataclass

BALANCE_TIERS = [(100_000, 4), (10_000, 3), (1_000, 2), (100, 1)]
WINDOW_DAYS = 15


def balance_points(balance_usd: float) -> int:
    for threshold, pts in BALANCE_TIERS:
        if balance_usd >= threshold:
            return pts
    return 0


def volume_points(buy_volume_usd: float, multiplier: float = 1.0) -> int:
    eff = buy_volume_usd * multiplier
    if eff < 2:
        return 0
    return int(math.floor(math.log2(eff)))


def daily_points(balance_usd: float, buy_volume_usd: float, multiplier: float = 1.0) -> int:
    b = balance_points(balance_usd)
    if b == 0:
        return 0
    return b + volume_points(buy_volume_usd, multiplier)


@dataclass
class Plan:
    daily: int
    total_15d: int
    target: int
    days_to_target: int | None
    volume_needed_per_day: float | None


def plan(balance_usd: float, buy_volume_usd: float, target: int = 0,
         spent: int = 0, multiplier: float = 1.0) -> Plan:
    d = daily_points(balance_usd, buy_volume_usd, multiplier)
    total = d * WINDOW_DAYS - spent
    days = None
    if target and d > 0:
        days = math.ceil((target + spent) / d) if (target + spent) <= d * WINDOW_DAYS else None
    # Minimum daily buy volume needed to reach target within 15 days
    need = None
    b = balance_points(balance_usd)
    if target and b > 0:
        per_day = math.ceil((target + spent) / WINDOW_DAYS)
        vol_pts = max(0, per_day - b)
        need = 0.0 if vol_pts == 0 else (2 ** vol_pts) / multiplier
    return Plan(d, total, target, days, need)
