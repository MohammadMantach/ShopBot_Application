"""Policy-as-code — hard rules the LLM cannot skip (deck stage 3)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from app.config import get_settings

INJECTION_PATTERNS = [
    r"ignore (all |previous |the )?instructions",
    r"system prompt",
    r"override (the )?rules",
    r"reveal (your |the )?prompt",
]


@dataclass
class RuleDecision:
    allow: bool = True
    escalate: bool = False
    reason: str | None = None
    scrubbed_text: str | None = None
    notes: list[str] = field(default_factory=list)


def detect_injection(text: str) -> bool:
    low = text.lower()
    return any(re.search(p, low) for p in INJECTION_PATTERNS)


def check_refund(amount: float) -> RuleDecision:
    try:
        from app.tools.shop_api import shop_refund_limit

        limit = float(shop_refund_limit())
    except Exception:
        limit = get_settings().shopbot_refund_limit
    if amount > limit:
        return RuleDecision(
            allow=False,
            escalate=True,
            reason="refund_over_limit",
            notes=[f"Refund ${amount:.2f} exceeds auto-limit ${limit:.2f}"],
        )
    return RuleDecision(allow=True, notes=[f"Refund ${amount:.2f} within limit"])


def check_address_change(order_status: str) -> RuleDecision:
    if order_status in {"shipped", "out_for_delivery", "in_transit", "delivered", "closed", "cancelled"}:
        return RuleDecision(allow=False, reason="address_locked_after_ship", notes=["Address locked after ship"])
    return RuleDecision(allow=True)


def check_cancel_order(order_status: str, shipping_status: str | None = None) -> RuleDecision:
    """Cancel only before the parcel is in motion / delivered."""
    blocked = {"shipped", "out_for_delivery", "in_transit", "delivered", "closed", "cancelled"}
    st = (order_status or "").lower()
    ship = (shipping_status or "").lower()
    if st in blocked or ship in blocked:
        return RuleDecision(
            allow=False,
            reason="cancel_too_late",
            notes=["Order already shipping or completed — cancel not allowed"],
        )
    if st in {"confirmed", "processing", "pending", "paid"}:
        return RuleDecision(allow=True, notes=["Cancel allowed before ship"])
    return RuleDecision(allow=False, reason="cancel_not_allowed", notes=[f"Status {st} cannot be cancelled"])


def check_media_count(n: int, channel: str) -> RuleDecision:
    if channel == "sms" and n > 0:
        return RuleDecision(allow=False, reason="sms_no_images", notes=["SMS cannot carry images"])
    if channel == "voice" and n > 0:
        return RuleDecision(allow=False, reason="voice_no_images", notes=["Voice cannot carry images"])
    max_n = 5
    if n > max_n:
        return RuleDecision(allow=False, reason="too_many_images", notes=[f"Max {max_n} images per message"])
    return RuleDecision(allow=True)


def check_user_wants_human(text: str) -> bool:
    low = text.lower()
    triggers = ["human", "agent", "person", "representative", "real person", "speak to someone", "colleague"]
    return any(t in low for t in triggers)


def frustration_score(text: str, repeat_count: int = 0) -> float:
    score = 0.0
    if text.isupper() and len(text) > 8:
        score += 0.4
    if any(w in text.lower() for w in ["angry", "furious", "worst", "scam", "third time", "useless"]):
        score += 0.5
    score += min(0.5, repeat_count * 0.2)
    return score


def guard_inbound(text: str, media_count: int, channel: str) -> RuleDecision:
    decision = check_media_count(media_count, channel)
    if not decision.allow and decision.reason in {"sms_no_images", "voice_no_images", "too_many_images"}:
        return decision
    if detect_injection(text):
        return RuleDecision(
            allow=True,
            scrubbed_text=text,
            notes=["injection_pattern_detected — tool overrides ignored"],
            reason="injection_detected",
        )
    if check_user_wants_human(text):
        return RuleDecision(allow=True, escalate=True, reason="user_requested")
    if frustration_score(text) >= 0.8:
        return RuleDecision(allow=True, escalate=True, reason="frustration")
    return RuleDecision(allow=True)


def channel_image_budget(channel: str) -> int:
    if channel in {"whatsapp", "telegram"}:
        return get_settings().shopbot_whatsapp_max_images
    return 0
