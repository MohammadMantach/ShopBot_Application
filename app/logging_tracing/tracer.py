"""Structured traces with PII redaction — deck stage 9."""

from __future__ import annotations

import re
import uuid
from typing import Any

from app.config import get_settings
from app.db import dumps, get_db

PHONE_RE = re.compile(r"\+?\d[\d\-\s]{7,}\d")
EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")


def new_trace_id() -> str:
    return uuid.uuid4().hex[:16]


def redact_text(text: str | None) -> str:
    if not text:
        return ""
    text = PHONE_RE.sub("[PHONE]", text)
    text = EMAIL_RE.sub("[EMAIL]", text)
    text = re.sub(r"\b\d{13,19}\b", "[CARD]", text)
    return text


class Tracer:
    def __init__(self, session_id: str | None = None, trace_id: str | None = None):
        self.session_id = session_id
        self.trace_id = trace_id or new_trace_id()
        self.version_id = get_settings().shopbot_version
        self.events: list[dict[str, Any]] = []

    def log(self, event_type: str, payload: dict[str, Any] | None = None) -> None:
        safe = {}
        for k, v in (payload or {}).items():
            if isinstance(v, str):
                safe[k] = redact_text(v)
            else:
                safe[k] = v
        self.events.append({"event_type": event_type, "payload": safe})
        try:
            from app.tenancy import get_shop_id

            shop_id = get_shop_id()
        except Exception:
            shop_id = None
        with get_db() as conn:
            conn.execute(
                "INSERT INTO audit_logs (shop_id, trace_id, session_id, event_type, payload_redacted, version_id) VALUES (?,?,?,?,?,?)",
                (shop_id, self.trace_id, self.session_id, event_type, dumps(safe), self.version_id),
            )
