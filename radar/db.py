"""Tiny SQLite store: what we've already seen, and unlock reminders."""
from __future__ import annotations

import json
import os
import sqlite3
from datetime import date

SCHEMA = """
CREATE TABLE IF NOT EXISTS seen (
    source TEXT NOT NULL,
    key    TEXT NOT NULL,
    data   TEXT,
    first_seen TEXT DEFAULT CURRENT_TIMESTAMP,
    PRIMARY KEY (source, key)
);
CREATE TABLE IF NOT EXISTS unlocks (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    symbol TEXT NOT NULL,
    unlock_date TEXT NOT NULL,
    note TEXT,
    notified_3d INTEGER DEFAULT 0,
    notified_1d INTEGER DEFAULT 0,
    notified_0d INTEGER DEFAULT 0
);
"""


class Store:
    def __init__(self, path: str):
        if path != ":memory:":
            os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        self.conn = sqlite3.connect(path)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    # ---- seen items -------------------------------------------------
    def has_any(self, source: str) -> bool:
        return self.conn.execute("SELECT 1 FROM seen WHERE source=? LIMIT 1", (source,)).fetchone() is not None

    def get(self, source: str, key: str) -> dict | None:
        row = self.conn.execute("SELECT data FROM seen WHERE source=? AND key=?", (source, key)).fetchone()
        return json.loads(row["data"]) if row and row["data"] else None

    def is_seen(self, source: str, key: str) -> bool:
        return self.conn.execute("SELECT 1 FROM seen WHERE source=? AND key=?", (source, key)).fetchone() is not None

    def upsert(self, source: str, key: str, data: dict | None = None) -> None:
        self.conn.execute(
            "INSERT INTO seen(source,key,data) VALUES(?,?,?) "
            "ON CONFLICT(source,key) DO UPDATE SET data=excluded.data",
            (source, key, json.dumps(data or {}, ensure_ascii=False)),
        )
        self.conn.commit()

    # ---- unlock reminders ------------------------------------------
    def add_unlock(self, symbol: str, unlock_date: date, note: str = "") -> int:
        cur = self.conn.execute(
            "INSERT INTO unlocks(symbol,unlock_date,note) VALUES(?,?,?)",
            (symbol.upper(), unlock_date.isoformat(), note),
        )
        self.conn.commit()
        return cur.lastrowid

    def list_unlocks(self, include_past: bool = False) -> list[sqlite3.Row]:
        q = "SELECT * FROM unlocks"
        if not include_past:
            q += " WHERE unlock_date >= date('now','-1 day')"
        return self.conn.execute(q + " ORDER BY unlock_date").fetchall()

    def delete_unlock(self, uid: int) -> bool:
        cur = self.conn.execute("DELETE FROM unlocks WHERE id=?", (uid,))
        self.conn.commit()
        return cur.rowcount > 0

    def mark_unlock(self, uid: int, col: str) -> None:
        assert col in ("notified_3d", "notified_1d", "notified_0d")
        self.conn.execute(f"UPDATE unlocks SET {col}=1 WHERE id=?", (uid,))
        self.conn.commit()
