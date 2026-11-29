"""Spoken-text cleanup for Call TTS — no markdown, dashes, or robot punctuation."""

from __future__ import annotations

import re


_STATUS_WORDS = {
    "out_for_delivery": "out for delivery",
    "in_transit": "in transit",
    "return_pending": "waiting on return",
    "return_received": "return received",
    "refund_over_limit": "refund over limit",
    "address_locked_after_ship": "address locked after ship",
}

_STATUS_WORDS_AR = {
    "out_for_delivery": "طالع للتوصيل",
    "out for delivery": "طالع للتوصيل",
    "in_transit": "بالطريق",
    "in transit": "بالطريق",
    "return_pending": "بانتظار الإرجاع",
    "return pending": "بانتظار الإرجاع",
    "return_received": "وصل الإرجاع",
    "return received": "وصل الإرجاع",
    "cancelled": "ملغي",
    "canceled": "ملغي",
}


def clean_for_speech(text: str, language: str = "en") -> str:
    """Make assistant text speakable: strip **, `, _, bullets, ugly dashes."""
    if not text:
        return ""
    s = text
    table = _STATUS_WORDS_AR if language == "ar" else _STATUS_WORDS
    for k, v in table.items():
        s = re.sub(re.escape(k), v, s, flags=re.I)
    if language == "ar":
        s = re.sub(r"\bSara\b", "سارة", s)
        s = re.sub(r"\bOmar\b", "عمر", s)
        s = re.sub(r"\bShopBot\b", "شوب بوت", s, flags=re.I)
        s = re.sub(r"\bAura Runner Sneaker\b", "كندرة أورا رانر", s, flags=re.I)
    # markdown
    s = re.sub(r"\*\*(.+?)\*\*", r"\1", s)
    s = re.sub(r"\*(.+?)\*", r"\1", s)
    s = re.sub(r"`([^`]+)`", r"\1", s)
    s = re.sub(r"[*_#~>`]", "", s)
    # bullets / dash lists → pause
    s = re.sub(r"(?m)^\s*[-–—•]\s+", "", s)
    s = re.sub(r"\s+[-–—]\s+", ", ", s)
    # underscores left in codes
    s = s.replace("_", " ")
    # collapse separators
    s = re.sub(r"\s*[·|]\s*", ". ", s)
    s = re.sub(r"\s{2,}", " ", s)
    s = s.strip(" ,;.")
    # Keep short for voice
    if language == "ar":
        if len(s) > 280:
            s = s[:277].rstrip() + "…"
    else:
        parts = re.split(r"(?<=[.!?؟])\s+", s)
        if len(parts) > 3:
            s = " ".join(parts[:3])
        if len(s) > 280:
            s = s[:277].rstrip() + "..."
    return s.strip()
