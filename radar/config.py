"""Settings loaded from environment variables (see .env.example)."""
from __future__ import annotations

import os
from dataclasses import dataclass, field


def _env(name: str, default: str = "") -> str:
    return os.getenv(name, default).strip()


def _list(name: str, default: str = "") -> list[str]:
    raw = _env(name, default)
    return [x.strip() for x in raw.split(",") if x.strip()]


@dataclass
class Settings:
    telegram_token: str = field(default_factory=lambda: _env("TELEGRAM_BOT_TOKEN"))
    telegram_chat_id: str = field(default_factory=lambda: _env("TELEGRAM_CHAT_ID"))
    db_path: str = field(default_factory=lambda: _env("DB_PATH", "data/radar.db"))

    # Poll intervals (seconds)
    alpha_interval: int = field(default_factory=lambda: int(_env("ALPHA_INTERVAL", "60")))
    announce_interval: int = field(default_factory=lambda: int(_env("ANNOUNCE_INTERVAL", "90")))
    x_interval: int = field(default_factory=lambda: int(_env("X_INTERVAL", "300")))
    unlock_check_interval: int = field(default_factory=lambda: int(_env("UNLOCK_INTERVAL", "3600")))

    # Optional X (Twitter) API v2 bearer token — reading timelines needs a paid X API tier
    x_bearer: str = field(default_factory=lambda: _env("X_BEARER_TOKEN").removeprefix("Bearer ").strip().strip('"').strip("'"))
    x_accounts: list[str] = field(default_factory=lambda: _list("X_ACCOUNTS", "BinanceWallet,binance"))

    # Keywords that mark an announcement / post as an early-access opportunity
    keywords: list[str] = field(default_factory=lambda: _list(
        "KEYWORDS",
        "pre-tge,pre tge,exclusive tge,tge,binance wallet,binance alpha,alpha points,"
        "booster,launchpool,hodler airdrop,megadrop,airdrop,prime sale",
    ))

    # Risk thresholds
    top10_red: float = field(default_factory=lambda: float(_env("TOP10_RED_PCT", "60")))
    top10_yellow: float = field(default_factory=lambda: float(_env("TOP10_YELLOW_PCT", "35")))

    # First run: store what exists without alerting on it
    silent_first_run: bool = field(default_factory=lambda: _env("SILENT_FIRST_RUN", "1") == "1")

    @property
    def telegram_enabled(self) -> bool:
        return bool(self.telegram_token and self.telegram_chat_id)
