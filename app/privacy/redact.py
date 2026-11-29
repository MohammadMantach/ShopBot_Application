"""PII pill redaction for Ops / history review."""

from __future__ import annotations

import re
from typing import Any

PHONE_RE = re.compile(r"(?<!\d)(\+?\d[\d\-\s()]{7,}\d)(?!\d)")
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
CARD_RE = re.compile(r"\b(?:\d[ -]*?){13,19}\b")
# Loose address / postal hints
ADDR_RE = re.compile(
    r"\b\d{1,5}\s+[A-Za-z][A-Za-z0-9\s]{2,40}\b(?:st|street|ave|avenue|rd|road|blvd|lane|ln|dr|drive)\b",
    re.I,
)


def redact_with_pills(
    text: str | None,
    *,
    extra_names: list[str] | None = None,
) -> dict[str, Any]:
    """
    Replace PII with labeled pills. Returns:
      { "text": "...«PHONE»...", "html": "...<span class='pii-pill'>PHONE</span>...", "pills": [...] }
    Originals are NOT returned (review-safe).
    """
    if not text:
        return {"text": "", "html": "", "pills": []}

    out = text
    pills: list[dict[str, str]] = []

    def _sub(pattern: re.Pattern[str], label: str, s: str) -> str:
        def repl(m: re.Match[str]) -> str:
            pills.append({"type": label.lower(), "label": label})
            return f"«{label}»"

        return pattern.sub(repl, s)

    out = _sub(EMAIL_RE, "EMAIL", out)
    out = _sub(CARD_RE, "CARD", out)
    out = _sub(PHONE_RE, "PHONE", out)
    out = _sub(ADDR_RE, "ADDRESS", out)

    for name in extra_names or []:
        name = (name or "").strip()
        if len(name) < 3:
            continue
        # Full name and first name
        parts = [name] + [p for p in name.split() if len(p) > 2]
        for part in parts:
            rx = re.compile(rf"\b{re.escape(part)}\b", re.I)
            if rx.search(out):
                out = rx.sub("«NAME»", out)
                pills.append({"type": "name", "label": "NAME"})

    # Build HTML with pills
    html = (
        out.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )
    for label in ("PHONE", "EMAIL", "CARD", "ADDRESS", "NAME"):
        html = html.replace(
            f"«{label}»",
            f'<span class="pii-pill" data-pii="{label.lower()}" title="Redacted {label.lower()}">{label}</span>',
        )

    return {"text": out, "html": html, "pills": pills}


def redact_text(text: str | None) -> str:
    return redact_with_pills(text)["text"]
