"""Regression: order price / contents / status asks must resolve from live order data."""

from __future__ import annotations

import re
import uuid

from app.agents.intent import classify
from app.agents.orchestrator import ensure_session, handle_turn
from app.tenancy import set_shop_id


def _check(score: list[int], label: str, cond: bool, detail: str = "") -> None:
    score[0] += 1 if cond else 0
    score[1] += 1
    print(("OK" if cond else "FAIL"), label, (detail or "")[:200])


def _reply(r: dict) -> str:
    return (r.get("tts") or r.get("text") or "")


def _has_money(t: str) -> bool:
    return bool(re.search(r"\$\d+|\d+\s*dollar|دولار|ثمان|مئة|تسعة|تسعة وأربعون|108|59|287|49", t, re.I))


def main() -> int:
    set_shop_id("aura")
    score = [0, 0]
    phone = "+15551230001"  # Sara — orders 48213 ($108) + 66002 ($59)

    # Intent routing snapshots
    for q, want in [
        ("how much was my order?", "orders"),
        ("how much did I pay?", "orders"),
        ("what's the total of my order?", "orders"),
        ("what did I order?", "orders"),
        ("what's in my order?", "orders"),
        ("قديش الطلب", "orders"),
        ("كم دفعت", "orders"),
        ("how much is my refund?", "returns"),
        ("how many days can I return?", "knowledge"),
    ]:
        intents = classify(q, has_media=False, state={"order_id": "66002"}).intents
        _check(score, f"intent {q}", want in intents, str(intents))
    _refund_intents = classify("how much is my refund?", has_media=False, state={"order_id": "66002"}).intents
    _check(score, "intent refund not orders-first", _refund_intents[0] == "returns", str(_refund_intents))

    sid = f"ord-info-{uuid.uuid4().hex[:8]}"
    ensure_session("voice", phone=phone, session_id=sid)
    handle_turn(session_id=sid, text="Hello", channel="voice", phone=phone, media_ids=[], language_pref="en")

    scenarios = [
        # (utterance, must_have_substrings_or_callables, must_not)
        ("how much was my last order?", ["59", "66002"], ["which order", "don't know", "Go ahead", "refund"]),
        ("how much did I pay for my order?", ["59"], ["which order", "I do not know", "refund"]),
        ("what's the price of my order?", ["59"], ["which order", "ShopBot"]),
        ("what did I order?", ["66002"], ["I do not know", "Go ahead"]),
        ("what's in my order?", ["66002"], ["I do not know"]),
        ("tell me about my order", ["66002"], ["I do not know", "Go ahead"]),
        ("where is my last order", ["66002"], ["I do not know", "total is"]),
        ("how much?", ["59"], ["refund", "which order"]),  # sticky after last order
        ("order 48213", ["48213"], []),
        ("how much was that order?", ["108"], ["refund", "which order"]),
        ("what did I buy on that order?", ["108", "48213"], ["I do not know"]),
        ("the order with the sneakers", ["48213"], ["I do not know", "WhatsApp"]),
    ]

    for q, need, ban in scenarios:
        r = handle_turn(session_id=sid, text=q, channel="voice", phone=phone, media_ids=[], language_pref="en")
        t = _reply(r)
        tl = t.lower()
        ok_need = all(
            (n.lower() in tl) or (n.isdigit() and n in t) or (callable(n) and n(t))
            for n in need
        )
        # Money scenarios: also accept spoken word amounts
        if any(n in {"59", "108", "287", "49"} for n in need) and not ok_need:
            ok_need = _has_money(t) and all(
                n.lower() in tl for n in need if n not in {"59", "108", "287", "49"}
            )
        ok_ban = not any(b.lower() in tl for b in ban)
        _check(score, f"en {q}", ok_need and ok_ban, t)

    # Explicit order number + price
    sid2 = f"ord-info-{uuid.uuid4().hex[:8]}"
    ensure_session("voice", phone=phone, session_id=sid2)
    handle_turn(session_id=sid2, text="Hello", channel="voice", phone=phone, media_ids=[], language_pref="en")
    r = handle_turn(
        session_id=sid2,
        text="how much was order 48213?",
        channel="voice",
        phone=phone,
        media_ids=[],
        language_pref="en",
    )
    t = _reply(r)
    _check(score, "en order 48213 price", ("108" in t or _has_money(t)) and "which order" not in t.lower(), t)

    # Contents by product cue across multi-order account
    r = handle_turn(
        session_id=sid2,
        text="what's in my sneaker order?",
        channel="voice",
        phone=phone,
        media_ids=[],
        language_pref="en",
    )
    t = _reply(r)
    _check(
        score,
        "en sneaker order contents",
        ("48213" in t or "sneaker" in t.lower() or "runner" in t.lower() or _has_money(t))
        and "i do not know" not in t.lower(),
        t,
    )

    # Arabic / Arabizi
    sid_ar = f"ord-info-ar-{uuid.uuid4().hex[:8]}"
    ensure_session("voice", phone=phone, session_id=sid_ar)
    handle_turn(session_id=sid_ar, text="مرحبا", channel="voice", phone=phone, media_ids=[], language_pref="ar")
    for q, need_any in [
        ("قديش الطلب الأخير", ["دولار", "تسعة", "خمسين", "59", "ستّة", "66002"]),
        ("كم دفعت", ["دولار", "تسعة", "59"]),
        ("شو طلبت", ["طلب", "66002", "chino", "بنطلون", "شينو"]),
    ]:
        r = handle_turn(session_id=sid_ar, text=q, channel="voice", phone=phone, media_ids=[], language_pref="ar")
        t = _reply(r)
        ok = any(n.lower() in t.lower() for n in need_any) and "go ahead" not in t.lower()
        _check(score, f"ar {q}", ok, t)

    # Omar — refund vs order price
    phone_o = "+15551230002"
    sid_o = f"ord-omar-{uuid.uuid4().hex[:8]}"
    ensure_session("voice", phone=phone_o, session_id=sid_o)
    handle_turn(session_id=sid_o, text="Hello", channel="voice", phone=phone_o, media_ids=[], language_pref="en")
    r = handle_turn(
        session_id=sid_o,
        text="how much was my last order?",
        channel="voice",
        phone=phone_o,
        media_ids=[],
        language_pref="en",
    )
    t = _reply(r)
    _check(score, "omar last order price", ("49" in t or _has_money(t)) and "refund" not in t.lower(), t)
    r = handle_turn(
        session_id=sid_o,
        text="how much is my refund?",
        channel="voice",
        phone=phone_o,
        media_ids=[],
        language_pref="en",
    )
    t = _reply(r)
    _check(score, "omar refund amount", "refund" in t.lower() or "40" in t, t)

    # Policy still works (not stolen by order-info)
    sid_p = f"ord-pol-{uuid.uuid4().hex[:8]}"
    ensure_session("voice", phone=phone, session_id=sid_p)
    handle_turn(session_id=sid_p, text="Hello", channel="voice", phone=phone, media_ids=[], language_pref="en")
    r = handle_turn(
        session_id=sid_p,
        text="how many days can I return an order?",
        channel="voice",
        phone=phone,
        media_ids=[],
        language_pref="en",
    )
    t = _reply(r).lower()
    _check(score, "policy return days still", ("day" in t or "30" in t or "45" in t) and "which order" not in t, t)

    print(f"SCORE {score[0]}/{score[1]}")
    return 0 if score[0] == score[1] else 1


if __name__ == "__main__":
    raise SystemExit(main())
