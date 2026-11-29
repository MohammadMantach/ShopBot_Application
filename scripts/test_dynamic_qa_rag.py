"""Paraphrased could/why/how-many questions must get grounded RAG (+ order) answers."""

from __future__ import annotations

from app.agents.intent import classify
from app.agents.orchestrator import ensure_session, handle_turn
from app.knowledge import rag
from app.tenancy import set_shop_id


def _check(ok_flag: list[int], label: str, cond: bool, detail: str = "") -> None:
    ok_flag[0] += 1 if cond else 0
    ok_flag[1] += 1
    print(("OK" if cond else "FAIL"), label, (detail or "")[:160])


def main() -> int:
    set_shop_id("aura")
    score = [0, 0]

    # Keep demo order usable across test runs
    from app.db import get_db

    with get_db() as conn:
        conn.execute("UPDATE orders SET status='confirmed' WHERE order_id='66002' AND shop_id='aura'")

    # RAG retrieve basics
    hit = rag.answer_from_knowledge("how many days can I return?", loyalty_tier="loyalty")
    _check(score, "rag return days loyalty", hit.get("found") and "45" in (hit.get("answer") or ""), hit.get("answer", ""))
    hit2 = rag.answer_from_knowledge("how long does shipping take?")
    a2 = (hit2.get("answer") or "").lower()
    _check(
        score,
        "rag shipping time",
        hit2.get("found") and ("business" in a2 or "3" in a2 or "carrier" in a2) and "how long does" not in a2,
        hit2.get("answer", ""),
    )
    hit3 = rag.answer_from_knowledge("could I change my address?")
    a3 = (hit3.get("answer") or "").lower()
    _check(
        score,
        "rag address could",
        hit3.get("found") and ("address" in a3 or "carrier" in a3) and "how long does" not in a3,
        hit3.get("answer", ""),
    )

    # Intent routing
    for q, want in [
        ("how many days to return?", "knowledge"),
        ("could I change my address?", "address"),
        ("why isn't it shipping?", "orders"),
        ("قديش يوم للإرجاع", "knowledge"),
    ]:
        st = {"order_id": "66002"} if "shipping" in q or "why" in q else {}
        intents = classify(q, has_media=False, state=st).intents
        _check(score, f"intent {q}", want in intents, str(intents))

    phone = "+15551230001"
    sess = ensure_session("voice", phone=phone, session_id=None)
    sid = sess["session_id"]
    handle_turn(session_id=sid, text="Hello", channel="voice", phone=phone, media_ids=[], language_pref="en")

    # Paraphrase return window (English session)
    for q in ["how many days can I return?", "can I still return after 40 days?"]:
        r = handle_turn(session_id=sid, text=q, channel="voice", phone=phone, media_ids=[], language_pref="en")
        t = r.get("tts") or r.get("text") or ""
        _check(
            score,
            f"answer {q}",
            "Go ahead" not in t and "ShopBot" not in t and ("day" in t.lower() or "45" in t or "30" in t or "40" in t),
            t,
        )

    # Arabic paraphrase on its own session (don't sticky-contaminate EN flow)
    sess_ar = ensure_session("voice", phone=phone, session_id=None)
    sid_ar = sess_ar["session_id"]
    handle_turn(session_id=sid_ar, text="مرحبا", channel="voice", phone=phone, media_ids=[], language_pref="ar")
    r_ar = handle_turn(session_id=sid_ar, text="قديش يوم للإرجاع", channel="voice", phone=phone, media_ids=[], language_pref="ar")
    t_ar = r_ar.get("tts") or r_ar.get("text") or ""
    _check(
        score,
        "answer قديش يوم للإرجاع",
        "Go ahead" not in t_ar and ("يوم" in t_ar or "تلاتين" in t_ar or "45" in t_ar or "أربعين" in t_ar or "خمسة" in t_ar),
        t_ar,
    )

    # Last order then why shipping
    r1 = handle_turn(session_id=sid, text="where is my last order", channel="voice", phone=phone, media_ids=[], language_pref="en")
    t1 = r1.get("tts") or r1.get("text") or ""
    _check(
        score,
        "last order",
        ("66002" in t1 or "ستة ستة صفر" in t1 or "ستّة ستّة صفر" in t1)
        and ("confirmed" in t1.lower() or "مؤكد" in t1 or "بالمتجر" in t1 or "carrier" in t1.lower()),
        t1,
    )
    for q in ["why isn't it shipping?", "where is it in shipping or what?", "why is it only confirmed?"]:
        r = handle_turn(session_id=sid, text=q, channel="voice", phone=phone, media_ids=[], language_pref="en")
        t = r.get("tts") or r.get("text") or ""
        tl = t.lower()
        _check(
            score,
            f"why shipping {q}",
            ("carrier" in tl or "not with" in tl or "shop" in tl or "بالمتجر" in t or "الشحن" in t)
            and "Go ahead" not in t
            and "ShopBot" not in t,
            t,
        )

    # Could I change address on confirmed order
    r = handle_turn(session_id=sid, text="could I change my address?", channel="voice", phone=phone, media_ids=[], language_pref="en")
    t = r.get("tts") or r.get("text") or ""
    _check(
        score,
        "could change address",
        (("yes" in t.lower() or "still" in t.lower() or "نعم" in t or "فيك" in t) and "Go ahead" not in t),
        t,
    )

    # General shipping how-long (no order-specific)
    sess2 = ensure_session("voice", phone=phone, session_id=None)
    sid2 = sess2["session_id"]
    handle_turn(session_id=sid2, text="Hello", channel="voice", phone=phone, media_ids=[], language_pref="en")
    r = handle_turn(session_id=sid2, text="how long does shipping take?", channel="voice", phone=phone, media_ids=[], language_pref="en")
    t = r.get("tts") or r.get("text") or ""
    _check(score, "how long shipping", ("business" in t.lower() or "day" in t.lower()) and "Go ahead" not in t, t)

    # Multi-question policy: return window AND cancel window in one turn
    sess3 = ensure_session("voice", phone=phone, session_id=None)
    sid3 = sess3["session_id"]
    handle_turn(session_id=sid3, text="Hello", channel="voice", phone=phone, media_ids=[], language_pref="en")
    q_multi = (
        "how much the duration or time that i can return an order "
        "and the duration that i can cancel an order"
    )
    r = handle_turn(session_id=sid3, text=q_multi, channel="voice", phone=phone, media_ids=[], language_pref="en")
    t = (r.get("tts") or r.get("text") or "").lower()
    _check(
        score,
        "multi return+cancel duration",
        ("day" in t or "30" in t or "45" in t)
        and "cancel" in t
        and ("before" in t or "ship" in t)
        and "which order" not in t
        and "go ahead" not in t,
        t,
    )
    r = handle_turn(
        session_id=sid3,
        text="how long can I cancel an order?",
        channel="voice",
        phone=phone,
        media_ids=[],
        language_pref="en",
    )
    t = (r.get("tts") or r.get("text") or "").lower()
    _check(
        score,
        "cancel window only",
        "cancel" in t and ("before" in t or "ship" in t) and "which order" not in t,
        t,
    )

    print(f"SCORE {score[0]}/{score[1]}")
    return 0 if score[0] == score[1] else 1


if __name__ == "__main__":
    raise SystemExit(main())
