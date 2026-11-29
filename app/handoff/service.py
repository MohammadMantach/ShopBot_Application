"""Human handoff with full context briefing for Ops agents."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from app.db import dumps, get_db, loads, row_to_dict, rows_to_list
from app.tenancy import get_shop_id

# Handoff itself means human is needed — never treat that as the customer's goal.
_HUMAN_ASK_RE = re.compile(
    r"\b(human|person|agent|colleague|representative|operator|someone|anybody|"
    r"speak\s+to|talk\s+to|real\s+person|customer\s+service)\b|"
    r"موظف|زمیل|شخص|حدا|بشري|خدمة\s*العم|احتاج\s*انسان|بدي\s*شخص",
    re.I,
)


def _transcript(session_id: str, limit: int = 12) -> list[dict[str, str]]:
    with get_db() as conn:
        rows = rows_to_list(
            conn.execute(
                "SELECT role, text, media_ids_json FROM messages WHERE session_id=? ORDER BY id DESC LIMIT ?",
                (session_id, limit),
            ).fetchall()
        )
    rows.reverse()
    out: list[dict[str, str]] = []
    for r in rows:
        text = (r.get("text") or "").strip()
        media_ids = loads(r.get("media_ids_json"), []) or []
        n_media = len(media_ids) if isinstance(media_ids, list) else 0
        if n_media:
            label = f"[{n_media} photo{'s' if n_media != 1 else ''} uploaded]"
            text = f"{text} {label}".strip() if text else label
        if not text:
            continue
        out.append({"role": r["role"], "text": text[:400]})
    return out


def _goal_from_text(text: str) -> str | None:
    t = (text or "").strip()
    if not t or _HUMAN_ASK_RE.search(t):
        return None
    low = t.lower()
    # Closings are not goals
    if re.search(
        r"^(ok(ay)?[,.\s]+)?(thanks|thank you|thx|bye|goodbye|i'?m good|nothing else)\b",
        low,
    ):
        return None
    if re.search(r"\b(add|remove|delete|put|show|see|view).*\bcart\b|\binto (the )?cart\b|\bmy cart\b", low):
        return t[:140]
    if re.search(r"\b(refund|money\s*back|استرجاع\s*المال|رجعولي\s*مصري)\b", low) or "refund" in low:
        m = re.search(r"(\d+(?:\.\d+)?)\s*(?:dollars?|\$)?", low)
        return f"Refund request" + (f" (${m.group(1)})" if m else "")
    if re.search(r"\b(return|send\s*back|ارجع|رجع|رجّع)\b", low) or "return" in low:
        return "Return an item from the order"
    if re.search(r"\b(cancel|الغ[يى]|الغي)\b", low):
        return "Cancel the order / item"
    if re.search(r"\b(where|track|status|eta|shipping|deliver|وين|طلبي|order)\b", low) or "طلب" in t:
        return "Order status / tracking / delivery ETA"
    if re.search(
        r"\b(photo|image|picture|show|color|size|sneaker|sobbat|jzden|kabbout|like these|like this|shoes?|حذاء|جزدان)\b",
        low,
    ) or re.search(r"[\u0600-\u06FF].*(لون|صورة|حجم)", t):
        return "Product help (browse / photos / variants)"
    if re.search(r"\b(address|change\s+address|عنوان)\b", low):
        return "Update shipping address"
    if len(t) > 8:
        return t[:140]
    return None


def _action_from_assistant(text: str) -> list[str]:
    """Extract concrete ShopBot actions from one assistant reply in this chat."""
    t = (text or "").strip()
    if not t:
        return []
    low = t.lower()
    out: list[str] = []

    # Cart mutations
    m = re.search(
        r"added\s+\*?\*?([^*\n(]+?)\*?\*?\s*(?:\(([^)]+)\))?\s*to (?:your )?cart",
        t,
        re.I,
    )
    if m:
        name = m.group(1).strip(" *")
        color = (m.group(2) or "").strip()
        out.append(f"Added {name}" + (f" ({color})" if color else "") + " to cart")
    m = re.search(
        r"removed\s+\*?\*?([^*\n(]+?)\*?\*?\s*(?:\(([^)]+)\))?\s*from (?:your )?cart",
        t,
        re.I,
    )
    if m:
        name = m.group(1).strip(" *")
        color = (m.group(2) or "").strip()
        out.append(f"Removed {name}" + (f" ({color})" if color else "") + " from cart")
    if re.search(r"\bcart:\s*", low) and not any("cart" in x.lower() for x in out):
        # "Cart: Pulse … x1. Total $69."
        cart_line = re.search(r"cart:\s*([^\n]+)", t, re.I)
        if cart_line:
            snippet = cart_line.group(1).strip()
            if len(snippet) > 8 and "empty" not in snippet.lower():
                out.append("Confirmed cart: " + snippet[:160])
            elif "empty" in snippet.lower():
                out.append("Confirmed cart is empty")
    if re.search(r"your cart is empty", low):
        out.append("Told customer the cart is empty")

    # Catalog / vision
    bold_names = [n.strip() for n in re.findall(r"\*\*([^*]+)\*\*", t) if n.strip()]
    if re.search(
        r"we have|colors in stock|that's our|closest we carry|checked all|photos? you uploaded|"
        r"more picks|in stock|i can send photos",
        low,
    ):
        if bold_names:
            uniq = list(dict.fromkeys(bold_names))[:3]
            out.append("Showed " + ", ".join(uniq))
        elif not out:
            out.append("Showed product / photo options")
    if re.search(r"don'?t carry|couldn'?t match|could not match|not in this store", low):
        label = bold_names[0] if bold_names else "requested item"
        out.append(f"Said we don't carry {label}")

    # Orders / shipping
    om = re.search(r"\border\s+([A-Z0-9-]+)\b", t, re.I)
    if om and re.search(r"status|shipping|eta|deliver|shipped|tracking|out for", low):
        out.append(f"Looked up order {om.group(1)} and shared status")
    elif re.search(r"\b(eta|out for delivery|tracking|delivered|shipped)\b", low) and om:
        out.append(f"Shared shipping update for order {om.group(1)}")

    # Returns / refunds
    if re.search(r"return noted|recorded (the )?return|return request|hand the item|ارجاع|إرجاع", low):
        out.append("Opened / noted a return")
    if re.search(r"refund\b.*\b(processed|queued|approved|sent|\$\d)", low) or re.search(
        r"recorded refund|refund of \$",
        low,
    ):
        amt = re.search(r"\$\s*(\d+(?:\.\d+)?)", t)
        out.append("Processed refund" + (f" ${amt.group(1)}" if amt else ""))
    if re.search(r"over (the )?limit|human (approval|review)|needs (a )?human.*refund", low):
        amt = re.search(r"\$\s*(\d+(?:\.\d+)?)", t)
        out.append("Flagged refund for human approval" + (f" (${amt.group(1)})" if amt else ""))

    # SMS / address / cancel
    if re.search(r"queued an sms|sms update|tracking sms", low):
        out.append("Queued tracking SMS")
    if re.search(r"address (updated|changed)|updated (the )?address", low):
        out.append("Updated shipping address")
    if re.search(r"cancel(led)? (the )?order|order (has been )?cancel", low):
        out.append("Handled cancel request")

    # Soft close
    if re.search(r"you'?re welcome|عفو", low):
        out.append("Closed politely after thanks")

    return out


def _want_brief(
    *,
    reason: str,
    last_user_text: str,
    state: dict[str, Any],
    transcript: list[dict[str, str]] | None = None,
) -> str:
    """What the customer is trying to accomplish in this chat (NOT 'wants a human')."""
    bits: list[str] = []

    if state.get("pending_return_name") or state.get("pending_return_amount") is not None:
        name = state.get("pending_return_name") or "an item"
        amt = state.get("pending_return_amount")
        bits.append(f"Return {name}" + (f" (${float(amt):.0f})" if amt is not None else ""))
    if reason == "refund_over_limit" or state.get("pending_refund_amount") is not None:
        amt = state.get("pending_refund_amount")
        bits.append(
            f"Refund decision needed"
            + (f" for ${float(amt):.0f} (over bot limit)" if amt is not None else "")
        )
    if state.get("order_id") and not bits:
        # Order was in play — infer from user turns
        pass

    for turn in reversed(transcript or []):
        if turn.get("role") != "user":
            continue
        goal = _goal_from_text(turn.get("text") or "")
        if goal and goal not in bits:
            bits.append(goal)
        if len(bits) >= 3:
            break

    if not bits:
        goal = _goal_from_text(last_user_text or "")
        if goal:
            bits.append(goal)

    if not bits and state.get("order_id"):
        bits.append(f"Help with order {state.get('order_id')}")

    if not bits:
        bits.append("Unclear goal from chat — review transcript")

    # Dedupe
    seen: set[str] = set()
    uniq: list[str] = []
    for b in bits:
        key = b.lower()
        if key in seen:
            continue
        seen.add(key)
        uniq.append(b)
    return " · ".join(uniq[:3])


def _done_brief(
    *,
    order_id: str | None,
    fused: dict[str, Any] | None,
    returns: list[dict[str, Any]],
    refunds: list[dict[str, Any]],
    state: dict[str, Any],
    transcript: list[dict[str, str]],
    session_id: str | None = None,
) -> str:
    """Live summary of what ShopBot did in THIS chat (from the transcript), not stale order history."""
    bits: list[str] = []

    # Chronological assistant actions from the conversation itself
    for turn in transcript or []:
        if turn.get("role") != "assistant":
            continue
        for action in _action_from_assistant(turn.get("text") or ""):
            bits.append(action)

    # Session cart — current outcome of add/remove turns
    if session_id:
        try:
            from app.tools import shop_api

            cart = shop_api.cart_snapshot(session_id)
            items = cart.get("items") or []
            if items:
                listing = ", ".join(
                    f"{i.get('name')} ({i.get('color')}) x{i.get('qty')}" for i in items[:4]
                )
                bits.append(f"Cart now: {listing}")
        except Exception:
            pass

        # SMS only if queued for THIS session (not other chats on same order)
        try:
            from app.tools import shop_api

            for s in shop_api.list_sms(limit=30):
                if s.get("session_id") == session_id:
                    bits.append(f"Queued tracking SMS to {s.get('to_phone')} · {s.get('status')}")
                    break
        except Exception:
            pass

    # Only add DB order/return/refund facts when the chat actually discussed them
    chat_blob = "\n".join(
        (t.get("text") or "").lower() for t in (transcript or []) if t.get("role") in {"assistant", "user"}
    )
    discussed_order = bool(order_id) and (
        (order_id or "").lower() in chat_blob
        or bool(
            re.search(
                r"\b(order status|shipping status|out for delivery|tracking|eta\b|delivered|shipped)\b",
                chat_blob,
            )
        )
    )
    if discussed_order and order_id and fused:
        bits.append(
            f"Order {order_id} on file: {fused.get('status')}/{fused.get('shipping_status')}, ETA {fused.get('eta') or '—'}"
        )

    discussed_return = bool(re.search(r"\b(return|ارجع|رجّع|استرجاع)\b", chat_blob))
    if discussed_return and returns:
        r0 = returns[0]
        amt = (r0.get("payload") or {}).get("amount")
        name = (r0.get("payload") or {}).get("product_name") or state.get("pending_return_name")
        bits.append(
            f"Return request #{r0.get('id')}"
            + (f" for {name}" if name else "")
            + f" · {r0.get('status')}"
            + (f" · ${float(amt):.0f}" if amt is not None else "")
        )
    elif discussed_return and state.get("pending_return_name"):
        bits.append(f"Captured return intent for {state.get('pending_return_name')}")

    discussed_refund = bool(re.search(r"\b(refund|money back)\b", chat_blob))
    if discussed_refund and refunds:
        rf = refunds[0]
        bits.append(f"Refund on file ${float(rf.get('amount') or 0):.0f} · {rf.get('status')}")
    elif discussed_refund and state.get("pending_refund_amount") is not None:
        bits.append(
            f"Flagged refund ${float(state['pending_refund_amount']):.0f} for human approval"
        )

    if state.get("offer_sms") and not any("SMS" in b for b in bits):
        bits.append("Offered tracking SMS; waiting for customer yes/no")

    agent_n = sum(1 for t in transcript if t.get("role") == "agent")
    if agent_n:
        bits.append(f"Human already sent {agent_n} message(s) in-thread")

    # Dedupe while preserving order (prefer later, more specific lines)
    seen: set[str] = set()
    uniq: list[str] = []
    for b in bits:
        key = re.sub(r"\s+", " ", b.lower()).strip()
        # collapse near-duplicates like "Showed X" repeated
        rough = re.sub(r"\([^)]*\)", "", key)[:48]
        if key in seen or rough in seen:
            continue
        seen.add(key)
        seen.add(rough)
        uniq.append(b)

    if not uniq:
        bot_n = sum(1 for t in transcript if t.get("role") == "assistant")
        uniq.append(
            f"Bot replied {bot_n} time(s); no concrete catalog/cart/order action extracted yet"
        )

    # Keep the freshest actions (end of chat) when truncating
    if len(uniq) > 8:
        uniq = uniq[-8:]
    return " · ".join(uniq)


def build_handoff_briefing(
    *,
    session_id: str,
    reason: str,
    last_user_text: str,
    phone: str | None,
    channel: str,
    customer: dict[str, Any] | None,
    state: dict[str, Any],
) -> tuple[str, dict[str, Any]]:
    """
    Build a human-readable summary + structured payload for Ops.
    Returns (summary_text, payload).
    """
    from app.tools import shop_api

    order_id = state.get("order_id")
    fused = shop_api.fused_order_record(order_id) if order_id else None
    returns = shop_api.get_returns(order_id) if order_id else []
    refunds = shop_api.get_refunds(order_id) if order_id else []
    transcript = _transcript(session_id, limit=40)
    # Include the triggering message even if not flushed to DB yet
    if (last_user_text or "").strip():
        last = transcript[-1]["text"] if transcript else ""
        if last.strip() != (last_user_text or "").strip():
            transcript = transcript + [{"role": "user", "text": (last_user_text or "").strip()[:400]}]

    cust_name = (customer or {}).get("name") or "Unknown"
    loyalty = (customer or {}).get("loyalty_tier") or "standard"
    phone_e164 = phone or (customer or {}).get("phone_e164") or "—"
    want = _want_brief(
        reason=reason,
        last_user_text=last_user_text,
        state=state,
        transcript=transcript,
    )
    done = _done_brief(
        order_id=order_id,
        fused=fused,
        returns=returns,
        refunds=refunds,
        state=state,
        transcript=transcript,
        session_id=session_id,
    )
    done_items = [b.strip() for b in done.split(" · ") if b.strip()]
    ch = (channel or "whatsapp").lower()
    action = "join_call" if ch in {"voice", "call"} else "send_message"

    lines: list[str] = [
        f"HANDOFF BRIEFING ({reason})",
        f"Customer: {cust_name} · {phone_e164} · loyalty={loyalty}",
        f"Channel: {channel} · language={state.get('language') or 'en'} · action={action}",
        f"What they want: {want}",
        f"Already done: {done}",
        f"Trigger message: {(last_user_text or '').strip()[:240] or '—'}",
    ]

    if fused:
        ship = fused.get("shipping_status") or "—"
        eta = fused.get("eta") or "—"
        lines.append(
            f"Order {order_id}: status={fused.get('status')} · shipping={ship} · ETA={eta} · total=${float(fused.get('total') or 0):.0f}"
        )
        item_bits = []
        for ln in fused.get("lines") or []:
            item_bits.append(
                f"{ln.get('product_name')} ({ln.get('color')}/{ln.get('size')}) x{ln.get('qty')} ${float(ln.get('unit_price') or 0):.0f}"
            )
        if item_bits:
            lines.append("Items: " + "; ".join(item_bits))
    elif order_id:
        lines.append(f"Order {order_id}: record not found")

    if state.get("pending_return_name") or state.get("pending_return_amount") is not None:
        lines.append(
            f"Pending return intent: {state.get('pending_return_name') or 'item'} "
            f"${float(state.get('pending_return_amount') or 0):.0f} "
            f"(variant={state.get('pending_return_variant_id') or '—'})"
        )
    if returns:
        latest = returns[0]
        payload_r = latest.get("payload") or {}
        lines.append(
            f"Return request #{latest.get('id')}: status={latest.get('status')} "
            f"amount=${float(payload_r.get('amount') or 0):.0f} reason={latest.get('reason')}"
        )
    if refunds:
        r0 = refunds[0]
        lines.append(
            f"Latest refund: ${float(r0.get('amount') or 0):.0f} status={r0.get('status')} reason={r0.get('reason')}"
        )
    if state.get("pending_refund_amount") is not None:
        lines.append(f"Pending refund review: ${float(state['pending_refund_amount']):.0f}")
    if state.get("pending_action"):
        lines.append(f"Bot pending_action: {state.get('pending_action')}")

    if transcript:
        lines.append("Recent conversation:")
        for turn in transcript[-10:]:
            who = "Customer" if turn["role"] == "user" else ("Human agent" if turn["role"] == "agent" else "ShopBot")
            lines.append(f"  - {who}: {turn['text'][:220]}")

    next_steps: list[str] = []
    if action == "join_call":
        next_steps.append(
            "Join this Call handoff in Ops (stay on Ops — do not open Console). "
            "Reply in the Ops desk; messages appear on the customer Call (spoken). History is kept."
        )
    else:
        next_steps.append("Reply directly in WhatsApp/SMS from Ops — prior chat messages stay in the thread.")
    if reason in {"user_requested", "frustration"}:
        next_steps.append("Acknowledge the customer and continue from the latest ask.")
    if reason == "refund_over_limit":
        next_steps.append("Review refund amount vs policy; approve/deny and reply with the decision.")
    if returns and (returns[0].get("status") or "") in {"awaiting_return", "pickup_scheduled"}:
        next_steps.append("Return is open — confirm with shipping when parcel is received, then refund.")
    if fused and str(fused.get("shipping_status") or "").startswith("return"):
        next_steps.append("Check shipping return events before promising a refund.")

    lines.append("Suggested next steps: " + " ".join(next_steps))
    summary = "\n".join(lines)

    draft = (
        f"Hi {cust_name.split()[0] if cust_name else 'there'}, thanks for waiting — I've picked up your chat. "
    )
    if order_id:
        draft += f"I can see order {order_id}"
        if fused:
            draft += f" ({fused.get('status')}/{fused.get('shipping_status')})"
        draft += ". "
    if state.get("pending_return_name"):
        draft += f"Regarding the return for {state.get('pending_return_name')}: "
    draft += "How can I help from here?"

    payload: dict[str, Any] = {
        "shop_id": get_shop_id(),
        "phone": phone_e164,
        "channel": channel,
        "action": action,
        "customer_want": want,
        "already_done": done,
        "already_done_items": done_items,
        "customer_want_items": [b.strip() for b in want.split(" · ") if b.strip()],
        "customer": {
            "id": (customer or {}).get("id"),
            "name": cust_name,
            "loyalty_tier": loyalty,
            "phone_e164": phone_e164,
        },
        "order_id": order_id,
        "order": {
            "status": (fused or {}).get("status"),
            "shipping_status": (fused or {}).get("shipping_status"),
            "eta": (fused or {}).get("eta"),
            "total": (fused or {}).get("total"),
            "lines": (fused or {}).get("lines") or state.get("last_order_lines") or [],
        }
        if order_id
        else None,
        "returns": returns[:3],
        "refunds": refunds[:3],
        "state": {
            k: state.get(k)
            for k in (
                "order_id",
                "language",
                "pending_action",
                "pending_return_amount",
                "pending_return_name",
                "pending_return_variant_id",
                "pending_refund_amount",
                "offer_sms",
                "offer_sms_sent",
            )
            if state.get(k) is not None
        },
        "transcript": transcript,
        "trigger_text": (last_user_text or "")[:300],
        "next_steps": next_steps,
        "assisted_draft": draft,
        "briefing": summary,
        "session_id": session_id,
    }
    return summary, payload


def create_handoff(session_id: str, reason: str, summary: str, payload: dict[str, Any]) -> dict[str, Any]:
    with get_db() as conn:
        if "assisted_draft" not in payload:
            draft = f"Suggested reply: Thank you for your patience. Regarding: {summary[:180]}"
            payload = {**payload, "assisted_draft": draft, "shop_id": get_shop_id()}
        else:
            payload = {**payload, "shop_id": payload.get("shop_id") or get_shop_id()}
        payload = {**payload, "session_id": payload.get("session_id") or session_id}
        cur = conn.execute(
            "INSERT INTO handoffs (shop_id, session_id, reason, summary, payload_json, status) VALUES (?,?,?,?,?,?)",
            (get_shop_id(), session_id, reason, summary, dumps(payload), "open"),
        )
        hid = cur.lastrowid
        # Mark session: AI muted from here on; history kept for human chat
        row_s = conn.execute("SELECT state_json FROM sessions WHERE session_id=?", (session_id,)).fetchone()
        if row_s:
            st = loads(row_s["state_json"], {})
            st["human_handoff_id"] = hid
            st["human_pending"] = True
            st["ai_muted"] = True
            conn.execute(
                "UPDATE sessions SET state_json=?, updated_at=CURRENT_TIMESTAMP WHERE session_id=?",
                (dumps(st), session_id),
            )
        row = conn.execute("SELECT * FROM handoffs WHERE id = ?", (hid,)).fetchone()
        out = row_to_dict(row) or {"id": hid, "reason": reason, "summary": summary}
        out["payload"] = payload
        out.pop("payload_json", None)
        return out


def _session_state(session_id: str) -> dict[str, Any]:
    with get_db() as conn:
        row = conn.execute("SELECT state_json FROM sessions WHERE session_id=?", (session_id,)).fetchone()
        if not row:
            return {}
        return loads(row["state_json"], {}) or {}


def refresh_handoff_live_briefs(row: dict[str, Any]) -> dict[str, Any]:
    """Recompute want/done from the live chat so Ops isn't stuck on a frozen snapshot."""
    if not row:
        return row
    p = dict(row.get("payload") or {})
    sid = row.get("session_id") or p.get("session_id")
    if not sid:
        return row
    try:
        from app.tools import shop_api

        state = _session_state(sid)
        order_id = state.get("order_id") or p.get("order_id")
        fused = shop_api.fused_order_record(order_id) if order_id else None
        returns = shop_api.get_returns(order_id) if order_id else []
        refunds = shop_api.get_refunds(order_id) if order_id else []
        transcript = _transcript(sid, limit=40)
        want = _want_brief(
            reason=row.get("reason") or "",
            last_user_text=p.get("trigger_text") or "",
            state=state,
            transcript=transcript,
        )
        done = _done_brief(
            order_id=order_id,
            fused=fused,
            returns=returns,
            refunds=refunds,
            state=state,
            transcript=transcript,
            session_id=sid,
        )
        p["customer_want"] = want
        p["already_done"] = done
        p["customer_want_items"] = [b.strip() for b in want.split(" · ") if b.strip()]
        p["already_done_items"] = [b.strip() for b in done.split(" · ") if b.strip()]
        p["transcript"] = transcript
        row["payload"] = p
    except Exception:
        pass
    return row


def get_handoff(handoff_id: int) -> dict[str, Any] | None:
    with get_db() as conn:
        row = row_to_dict(
            conn.execute(
                "SELECT * FROM handoffs WHERE id=? AND shop_id=?",
                (handoff_id, get_shop_id()),
            ).fetchone()
        )
        if not row:
            return None
        row["payload"] = loads(row.pop("payload_json"), {})
        return refresh_handoff_live_briefs(row)


def list_handoffs(status: str = "open") -> list[dict[str, Any]]:
    with get_db() as conn:
        rows = rows_to_list(
            conn.execute(
                "SELECT * FROM handoffs WHERE shop_id=? AND status=? ORDER BY id DESC",
                (get_shop_id(), status),
            ).fetchall()
        )
        for r in rows:
            r["payload"] = loads(r.pop("payload_json"), {})
            refresh_handoff_live_briefs(r)
        return rows


def resolve_handoff(handoff_id: int, note: str = "") -> dict[str, Any]:
    with get_db() as conn:
        row = row_to_dict(
            conn.execute(
                "SELECT * FROM handoffs WHERE id=? AND shop_id=?",
                (handoff_id, get_shop_id()),
            ).fetchone()
        )
        if not row:
            return {}
        conn.execute(
            "UPDATE handoffs SET status='resolved', summary=summary || ? WHERE id=? AND shop_id=?",
            (f" | resolved: {note}" if note else " | resolved", handoff_id, get_shop_id()),
        )
        sid = row.get("session_id")
        if sid:
            srow = conn.execute("SELECT state_json FROM sessions WHERE session_id=?", (sid,)).fetchone()
            if srow:
                st = loads(srow["state_json"], {})
                st["human_pending"] = False
                st["human_active"] = False
                st["ai_muted"] = False
                st.pop("human_handoff_id", None)
                conn.execute(
                    "UPDATE sessions SET state_json=?, updated_at=CURRENT_TIMESTAMP WHERE session_id=?",
                    (dumps(st), sid),
                )
        out = row_to_dict(conn.execute("SELECT * FROM handoffs WHERE id=?", (handoff_id,)).fetchone()) or {}
        if out.get("payload_json"):
            out["payload"] = loads(out.pop("payload_json"), {})
        return out


def agent_reply_to_session(
    handoff_id: int,
    text: str,
    *,
    resolve: bool = True,
    note: str = "",
) -> dict[str, Any]:
    """
    Human agent sends a message into the customer session (WhatsApp/SMS/Call).
    Does NOT wipe prior messages — appends an `agent` role turn.
    """
    handoff = get_handoff(handoff_id)
    if not handoff:
        return {"ok": False, "error": "handoff_not_found"}
    if handoff.get("status") != "open":
        return {"ok": False, "error": "handoff_not_open", "handoff": handoff}

    payload = handoff.get("payload") or {}
    channel = (payload.get("channel") or "whatsapp").lower()
    # Call / WhatsApp / SMS — same Ops reply desk path (no special-case block)

    session_id = handoff.get("session_id") or payload.get("session_id")
    body = (text or "").strip()
    if not session_id or not body:
        return {"ok": False, "error": "missing_session_or_text"}

    posted = post_agent_message(session_id, body, handoff_id=handoff_id)
    if not posted.get("ok"):
        return posted

    # Keep Call tickets open for back-and-forth unless Ops explicitly resolves
    resolved = None
    if resolve and channel not in {"voice", "call"}:
        resolved = resolve_handoff(handoff_id, note or f"agent replied: {body[:120]}")

    return {
        "ok": True,
        "session_id": session_id,
        "channel": "voice" if channel in {"voice", "call"} else channel,
        "message": {"role": "agent", "text": body},
        "handoff": resolved or get_handoff(handoff_id),
        "ai_muted": True,
        "history_preserved": True,
    }


def join_call_handoff(handoff_id: int, *, note: str = "") -> dict[str, Any]:
    """Mark human joining a voice handoff; return console deep-link params. History kept."""
    handoff = get_handoff(handoff_id)
    if not handoff:
        return {"ok": False, "error": "handoff_not_found"}
    payload = handoff.get("payload") or {}
    channel = (payload.get("channel") or "voice").lower()
    if channel not in {"voice", "call"}:
        return {"ok": False, "error": "use_send_message", "handoff": handoff}

    session_id = handoff.get("session_id") or payload.get("session_id")
    phone = payload.get("phone") or (payload.get("customer") or {}).get("phone_e164")
    with get_db() as conn:
        if session_id:
            srow = conn.execute("SELECT state_json FROM sessions WHERE session_id=?", (session_id,)).fetchone()
            if srow:
                st = loads(srow["state_json"], {})
                st["human_active"] = True
                st["human_pending"] = False
                st["human_handoff_id"] = handoff_id
                conn.execute(
                    "UPDATE sessions SET state_json=?, updated_at=CURRENT_TIMESTAMP WHERE session_id=?",
                    (dumps(st), session_id),
                )
            conn.execute(
                "INSERT INTO messages (shop_id, session_id, role, text, media_ids_json, channel_meta_json, trace_id) VALUES (?,?,?,?,?,?,?)",
                (
                    get_shop_id(),
                    session_id,
                    "system",
                    "Human agent joined the call (history preserved).",
                    dumps([]),
                    dumps({"handoff_id": handoff_id, "from": "ops"}),
                    f"ops-join-{handoff_id}",
                ),
            )

    # Keep handoff open until agent marks resolved after the call; record join on payload
    with get_db() as conn:
        p = dict(payload)
        p["agent_joined"] = True
        p["join_note"] = note or "agent joined call"
        conn.execute(
            "UPDATE handoffs SET payload_json=? WHERE id=? AND shop_id=?",
            (dumps(p), handoff_id, get_shop_id()),
        )

    shop_id = get_shop_id()
    qs = (
        f"resume=1&session_id={session_id}&channel=voice"
        f"&shop_id={shop_id}&phone={phone or ''}&handoff={handoff_id}&keep_history=1"
    )
    return {
        "ok": True,
        "session_id": session_id,
        "channel": "voice",
        "phone": phone,
        "shop_id": shop_id,
        "handoff_id": handoff_id,
        "console_url": f"/?{qs}",
        "history_preserved": True,
        "handoff": get_handoff(handoff_id),
    }


def list_session_messages(
    session_id: str,
    limit: int = 200,
    *,
    redact: bool = False,
) -> list[dict[str, Any]]:
    from app.privacy.redact import redact_with_pills

    with get_db() as conn:
        rows = rows_to_list(
            conn.execute(
                "SELECT id, role, text, media_ids_json, channel_meta_json, created_at FROM messages "
                "WHERE session_id=? AND shop_id=? ORDER BY id ASC LIMIT ?",
                (session_id, get_shop_id(), limit),
            ).fetchall()
        )
        sess = conn.execute("SELECT phone_e164 FROM sessions WHERE session_id=?", (session_id,)).fetchone()
        cust_names: list[str] = []
        if sess and sess["phone_e164"]:
            crow = conn.execute(
                "SELECT name FROM customers WHERE phone_e164=? AND shop_id=?",
                (sess["phone_e164"], get_shop_id()),
            ).fetchone()
            if crow and crow["name"]:
                cust_names.append(crow["name"])

    from app.config import user_media_url

    out: list[dict[str, Any]] = []
    for r in rows:
        raw = r.get("text") or ""
        meta = loads(r.get("channel_meta_json"), {})
        media_ids = loads(r.get("media_ids_json"), []) or []
        # Catalog photos live on assistant meta; customer uploads are media_ids → resolve URLs
        images: list[dict[str, Any]] = []
        for img in meta.get("images") or []:
            if isinstance(img, dict) and img.get("url"):
                images.append(
                    {
                        "url": img["url"],
                        "color_hint": img.get("color_hint") or img.get("angle") or "photo",
                        "image_id": img.get("image_id"),
                    }
                )
        if r.get("role") == "user" and media_ids and not images:
            with get_db() as conn:
                for mid in media_ids:
                    mrow = conn.execute(
                        "SELECT media_id, path, session_id FROM media WHERE media_id=?",
                        (mid,),
                    ).fetchone()
                    if not mrow:
                        continue
                    fname = Path(mrow["path"]).name
                    images.append(
                        {
                            "url": user_media_url(mrow["session_id"] or session_id, fname),
                            "color_hint": "uploaded",
                            "media_id": mid,
                        }
                    )
        item: dict[str, Any] = {
            "id": r.get("id"),
            "role": r.get("role"),
            "text": raw,
            "media_ids": media_ids,
            "meta": meta,
            "images": images,
            "created_at": r.get("created_at"),
        }
        if redact:
            red = redact_with_pills(raw, extra_names=cust_names)
            item["text"] = red["text"]
            item["text_html"] = red["html"]
            item["pills"] = red["pills"]
            item["redacted"] = True
            # Keep image URLs (catalog), not customer PII
        out.append(item)
    return out


def get_session_row(session_id: str) -> dict[str, Any] | None:
    with get_db() as conn:
        row = row_to_dict(conn.execute("SELECT * FROM sessions WHERE session_id=?", (session_id,)).fetchone())
        if not row:
            return None
        row["state"] = loads(row.pop("state_json"), {})
        return row


def list_recent_sessions(limit: int = 40) -> list[dict[str, Any]]:
    with get_db() as conn:
        rows = rows_to_list(
            conn.execute(
                "SELECT session_id, channel, phone_e164, version_id, updated_at, state_json "
                "FROM sessions WHERE shop_id=? ORDER BY updated_at DESC LIMIT ?",
                (get_shop_id(), limit),
            ).fetchall()
        )
    out: list[dict[str, Any]] = []
    for r in rows:
        st = loads(r.pop("state_json"), {})
        out.append(
            {
                **r,
                "order_id": st.get("order_id"),
                "ai_muted": bool(st.get("ai_muted") or st.get("human_active")),
                "human_handoff_id": st.get("human_handoff_id"),
                "language": st.get("language"),
            }
        )
    return out


def post_agent_message(
    session_id: str,
    text: str,
    *,
    handoff_id: int | None = None,
    voice_url: str | None = None,
    voice_mime: str | None = None,
) -> dict[str, Any]:
    """Human worker → customer. Appends agent message; keeps AI muted; preserves history."""
    body = (text or "").strip()
    vurl = (voice_url or "").strip()
    if not session_id or (not body and not vurl):
        return {"ok": False, "error": "missing_session_or_text"}
    row = get_session_row(session_id)
    if not row:
        return {"ok": False, "error": "session_not_found"}
    payload = {"from": "human_agent", "handoff_id": handoff_id}
    if vurl:
        payload["voice_url"] = vurl
    if voice_mime:
        payload["voice_mime"] = voice_mime

    with get_db() as conn:
        conn.execute(
            "INSERT INTO messages (shop_id, session_id, role, text, media_ids_json, channel_meta_json, trace_id) VALUES (?,?,?,?,?,?,?)",
            (
                get_shop_id(),
                session_id,
                "agent",
                body or "Voice message",
                dumps([]),
                dumps(payload),
                f"agent-{handoff_id or 'live'}",
            ),
        )
        st = dict(row.get("state") or {})
        st["ai_muted"] = True
        st["human_active"] = True
        st["human_pending"] = False
        if handoff_id:
            st["human_handoff_id"] = handoff_id
        conn.execute(
            "UPDATE sessions SET state_json=?, updated_at=CURRENT_TIMESTAMP WHERE session_id=?",
            (dumps(st), session_id),
        )
    return {
        "ok": True,
        "session_id": session_id,
        "channel": row.get("channel"),
        "message": {"role": "agent", "text": body or "Voice message", "voice_url": vurl or None},
        "ai_muted": True,
        "history_preserved": True,
    }


def post_customer_voice(
    session_id: str,
    *,
    voice_url: str,
    voice_mime: str | None = None,
    transcript: str = "",
    handoff_id: int | None = None,
) -> dict[str, Any]:
    """Store real customer voice clip during call handoff so Ops can hear it live."""
    vurl = (voice_url or "").strip()
    if not session_id or not vurl:
        return {"ok": False, "error": "missing_session_or_voice"}
    row = get_session_row(session_id)
    if not row:
        return {"ok": False, "error": "session_not_found"}
    body = (transcript or "").strip() or "Voice message"
    payload = {"from": "customer_voice", "voice_url": vurl}
    if voice_mime:
        payload["voice_mime"] = voice_mime
    if handoff_id:
        payload["handoff_id"] = handoff_id

    with get_db() as conn:
        conn.execute(
            "INSERT INTO messages (shop_id, session_id, role, text, media_ids_json, channel_meta_json, trace_id) VALUES (?,?,?,?,?,?,?)",
            (
                get_shop_id(),
                session_id,
                "user",
                body,
                dumps([]),
                dumps(payload),
                f"cust-voice-{handoff_id or 'live'}",
            ),
        )
    return {
        "ok": True,
        "session_id": session_id,
        "channel": row.get("channel"),
        "message": {"role": "user", "text": body, "voice_url": vurl},
        "history_preserved": True,
    }


def set_customer_mute(handoff_id: int, muted: bool, *, note: str = "") -> dict[str, Any]:
    """
    Ops control for Call handoffs: temporarily block customer speech turns.
    Keeps history and handoff state intact.
    """
    handoff = get_handoff(handoff_id)
    if not handoff:
        return {"ok": False, "error": "handoff_not_found"}
    payload = handoff.get("payload") or {}
    channel = (payload.get("channel") or "whatsapp").lower()
    if channel not in {"voice", "call"}:
        return {"ok": False, "error": "call_only", "handoff": handoff}

    session_id = handoff.get("session_id") or payload.get("session_id")
    if not session_id:
        return {"ok": False, "error": "missing_session"}

    with get_db() as conn:
        srow = conn.execute("SELECT state_json FROM sessions WHERE session_id=?", (session_id,)).fetchone()
        if not srow:
            return {"ok": False, "error": "session_not_found"}
        st = loads(srow["state_json"], {})
        st["customer_muted"] = bool(muted)
        conn.execute(
            "UPDATE sessions SET state_json=?, updated_at=CURRENT_TIMESTAMP WHERE session_id=?",
            (dumps(st), session_id),
        )
        conn.execute(
            "INSERT INTO messages (shop_id, session_id, role, text, media_ids_json, channel_meta_json, trace_id) VALUES (?,?,?,?,?,?,?)",
            (
                get_shop_id(),
                session_id,
                "system",
                "Ops muted customer mic." if muted else "Ops unmuted customer mic.",
                dumps([]),
                dumps({"handoff_id": handoff_id, "ops_customer_muted": bool(muted), "note": note}),
                f"ops-customer-mute-{handoff_id}",
            ),
        )
    return {
        "ok": True,
        "handoff_id": handoff_id,
        "session_id": session_id,
        "customer_muted": bool(muted),
        "handoff": get_handoff(handoff_id),
    }


def report_problem(
    *,
    session_id: str,
    text: str,
    channel: str,
    phone: str | None,
) -> dict[str, Any]:
    """Customer reports a problem mid-chat — creates/updates handoff, mutes AI."""
    from app.tools import shop_api

    body = (text or "").strip() or "Customer reported a problem"
    row = get_session_row(session_id)
    if not row:
        return {"ok": False, "error": "session_not_found"}
    st = dict(row.get("state") or {})
    customer = shop_api.lookup_customer_by_phone(phone or row.get("phone_e164"))
    summary, payload = build_handoff_briefing(
        session_id=session_id,
        reason="customer_report",
        last_user_text=body,
        phone=phone or row.get("phone_e164"),
        channel=channel or row.get("channel") or "whatsapp",
        customer=customer,
        state=st,
    )
    payload["customer_want"] = _want_brief(
        reason="customer_report",
        last_user_text=body,
        state=st,
        transcript=_transcript(session_id, limit=20),
    )
    if body and "report" not in (payload.get("customer_want") or "").lower():
        payload["customer_want"] = f"{payload['customer_want']} · Report: {body[:120]}"

    with get_db() as conn:
        conn.execute(
            "INSERT INTO messages (shop_id, session_id, role, text, media_ids_json, channel_meta_json, trace_id) VALUES (?,?,?,?,?,?,?)",
            (
                get_shop_id(),
                session_id,
                "user",
                f"[Report] {body}",
                dumps([]),
                dumps({"report": True}),
                "customer-report",
            ),
        )

    # Reuse open handoff if present
    open_h = None
    for h in list_handoffs("open"):
        if h.get("session_id") == session_id:
            open_h = h
            break
    if open_h:
        ticket = open_h
        with get_db() as conn:
            p = dict(ticket.get("payload") or {})
            p["customer_want"] = payload.get("customer_want")
            p["report_note"] = body
            conn.execute(
                "UPDATE handoffs SET summary=?, payload_json=? WHERE id=?",
                (summary + f"\nCustomer report: {body[:200]}", dumps(p), ticket["id"]),
            )
            st["ai_muted"] = True
            st["human_pending"] = True
            st["human_handoff_id"] = ticket["id"]
            conn.execute(
                "UPDATE sessions SET state_json=?, updated_at=CURRENT_TIMESTAMP WHERE session_id=?",
                (dumps(st), session_id),
            )
        ticket = get_handoff(ticket["id"]) or ticket
    else:
        ticket = create_handoff(session_id, "customer_report", summary, payload)

    ack = (
        "Thanks — we logged your report and a colleague will take it from here. The bot won’t keep answering this chat."
        if (st.get("language") or "en") == "en"
        else "شُكراً — سَجَّلنا بلاغَك وْزَميل رَح يِكمِّل مَعك. البوت مِش رَح يِجاوب بَعد هَلْأ."
    )
    with get_db() as conn:
        conn.execute(
            "INSERT INTO messages (shop_id, session_id, role, text, media_ids_json, channel_meta_json, trace_id) VALUES (?,?,?,?,?,?,?)",
            (
                get_shop_id(),
                session_id,
                "system",
                ack,
                dumps([]),
                dumps({"report_ack": True, "handoff_id": ticket.get("id")}),
                "customer-report-ack",
            ),
        )
    return {"ok": True, "handoff": ticket, "ack": ack, "ai_muted": True, "history_preserved": True}
