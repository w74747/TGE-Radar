"""Keyword matching shared by the announcement and X watchers."""
from __future__ import annotations


def match(text: str, keywords: list[str], excludes: list[str]) -> list[str]:
    """Keywords found in text, or [] when the text contains any exclude phrase."""
    low = (text or "").lower()
    if any(x.lower() in low for x in excludes):
        return []
    return [k for k in keywords if k.lower() in low]
