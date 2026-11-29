"""Orchestrator — dynamic routing to specialists, merge reply, enforce rules."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any
from uuid import uuid4

from app.agents.intent import classify
from app.config import DATA_DIR, get_settings
from app.fusion.normalize import normalize
from app.handoff.service import build_handoff_briefing, create_handoff
from app.knowledge import rag
from app.logging_tracing import Tracer
from app.output.formatters import format_for_channel
from app.rules.policy import check_address_change, check_cancel_order, check_refund, guard_inbound
from app.tools import shop_api
from app.vision.pipeline import run_vision


_CART_STOP = re.compile(
    r"\b(add|remove|delete|take|put|please|the|a|an|my|into|to|from|off|cart|basket|"
    r"checkout|draft|order|of|me|this|that|them|it|item|items|into|want|wanna|can|you|"
    r"could|would|for|and|with|in|on)\b",
    re.I,
)


def _cart_query_from_text(text: str) -> str:
    low = (text or "").lower().replace("aurora", "aura")
    cleaned = _CART_STOP.sub(" ", low)
    # Drop leftover action words from clause fragments
    cleaned = re.sub(
        r"\b(replace|swap|switch|instead|with|for|one|ones|it|them|this|that)\b",
        " ",
        cleaned,
        flags=re.I,
    )
    return re.sub(r"\s+", " ", cleaned).strip(" .,!?")


def _parse_cart_actions(text: str) -> list[dict[str, str]]:
    """
    Split multi-step cart asks into ordered ops.
    e.g. "remove the black shoe from the cart and add the blue one"
         "replace the black sneaker with the blue one"
    """
    low = re.sub(r"\s+", " ", (text or "").lower().replace("aurora", "aura")).strip()
    actions: list[dict[str, str]] = []

    # remove X … and add / replace with / replace or add Y  (before standalone replace —
    # otherwise "… and replace it with Y" steals only the replace clause)
    m = re.search(
        r"\b(?:remove|delete|take(?:\s+out)?)\s+(?:the\s+)?(.+?)"
        r"(?:\s+(?:off|from)(?:\s+the)?\s+cart)?"
        r"\s*(?:,?\s*(?:and|then)\s+)"
        r"(?:"
        r"replace(?:\s+(?:it|them))?(?:\s+(?:with|for)|\s+or\s+(?:add|put))?"
        r"|swap(?:\s+(?:it|them))?(?:\s+(?:with|for)|\s+or\s+(?:add|put))?"
        r"|add|put|include"
        r")\s+(?:the\s+)?(.+?)"
        r"(?:\s+(?:to|into|in)(?:\s+the)?\s+cart)?(?:[.!?]|$)",
        low,
    )
    if m:
        return [
            {"op": "remove", "query": m.group(1).strip()},
            {"op": "add", "query": m.group(2).strip()},
        ]

    # add X and also remove Y (rarer order)
    m = re.search(
        r"\b(?:add|put)\s+(?:the\s+)?(.+?)"
        r"(?:\s+(?:to|into|in)(?:\s+the)?\s+cart)?"
        r"\s*(?:,?\s*(?:and|then)\s+)"
        r"(?:remove|delete|take(?:\s+out)?)\s+(?:the\s+)?(.+?)"
        r"(?:\s+(?:off|from)(?:\s+the)?\s+cart)?(?:[.!?]|$)",
        low,
    )
    if m:
        return [
            {"op": "add", "query": m.group(1).strip()},
            {"op": "remove", "query": m.group(2).strip()},
        ]

    # Standalone replace/swap/switch X with/for Y
    m = re.search(
        r"^(?:please\s+)?(?:replace|swap|switch)\s+(?:the\s+)?(.+?)\s+(?:with|for|to)\s+(?:the\s+)?(.+?)(?:[.!?]|$)",
        low,
    )
    if m:
        return [
            {"op": "remove", "query": m.group(1).strip()},
            {"op": "add", "query": m.group(2).strip()},
        ]

    # Single-op fallbacks
    if re.search(r"\b(remove|delete|take)\b", low) and (
        re.search(r"\bcart\b", low) or re.search(r"\b(shoe|sneaker|tee|blazer|chino|tote|item)\b", low)
    ):
        q = low
        q = re.sub(r"\b(remove|delete|take(?:\s+out)?)\b", " ", q)
        q = re.sub(r"\bfrom(?:\s+the)?\s+cart\b", " ", q)
        q = re.sub(r"\bcart\b", " ", q)
        actions.append({"op": "remove", "query": re.sub(r"\s+", " ", q).strip(" .,!?")})
        return actions

    if re.search(r"\b(add|put)\b", low) or re.search(r"(into|to)(?:\s+the)?\s+cart", low):
        q = low
        q = re.sub(r"\b(add|put|include)\b", " ", q)
        q = re.sub(r"\b(into|to|in)(?:\s+the)?\s+cart\b", " ", q)
        q = re.sub(r"\bcart\b", " ", q)
        actions.append({"op": "add", "query": re.sub(r"\s+", " ", q).strip(" .,!?")})
        return actions

    return actions


def _resolve_variant_for_cart(
    text: str,
    state: dict[str, Any],
    *,
    product_hint: str | None = None,
) -> dict[str, Any] | None:
    """Pick the variant named in the message, else the latest shown product."""
    query = _cart_query_from_text(text)
    if product_hint:
        # "the blue one" after removing a black sneaker → search "blue sneaker"
        hint_toks = [t for t in re.findall(r"[a-z0-9]+", product_hint.lower()) if len(t) > 2]
        q_toks = set(re.findall(r"[a-z0-9]+", query))
        for ht in hint_toks:
            if ht not in q_toks and ht not in {"aura", "soft", "slim", "night", "city", "runner"}:
                # Prefer product family words
                if ht in {"sneaker", "shoe", "shoes", "tee", "blazer", "chino", "tote", "runner"} or not q_toks:
                    query = f"{query} {ht}".strip()
                    break
        else:
            # If query is only a color ("blue"), append a compact product hint
            if re.fullmatch(r"(black|blue|red|green|navy|white|beige|brown|gray|grey)( one| ones)?", query or ""):
                for ht in hint_toks:
                    if ht in {"sneaker", "shoe", "shoes", "tee", "blazer", "chino", "tote", "runner"}:
                        query = f"{query} {ht}".strip()
                        break
                if query == _cart_query_from_text(text):
                    query = f"{query} {hint_toks[0]}".strip()

    cands = list(state.get("last_candidates") or []) + list(state.get("last_style_suggestions") or [])

    def _score_blob(blob: str, tokens: list[str]) -> int:
        return sum(1 for t in tokens if t and t in blob)

    tokens = [t for t in re.findall(r"[a-z0-9]+", query) if len(t) > 1]
    # Normalize shoe→sneaker for catalog match
    if "shoe" in tokens or "shoes" in tokens:
        tokens = [("sneaker" if t in {"shoe", "shoes"} else t) for t in tokens]
        if "sneaker" not in query:
            query = f"{query} sneaker".strip()
    if tokens:
        # Prefer a live catalog hit when the customer named a product (don't steal
        # "Pulse Court Sneaker" into the last-shown Aura Runner just because both say sneaker)
        rows = shop_api.search_catalog(query=query) or shop_api.search_catalog(query=" ".join(tokens[:2]))
        if rows:
            color_tokens = [t for t in tokens if t in {"black", "blue", "red", "green", "navy", "white", "beige", "brown", "gray", "grey"}]
            for r in rows:
                blob = f"{r.get('name') or ''} {r.get('color') or ''}".lower()
                if all(t in blob for t in tokens if t not in {"court", "soft", "slim", "night", "city", "the", "one", "ones"}):
                    return r
            # Strong color preference when asked ("blue one")
            if color_tokens:
                color_hits = [r for r in rows if (r.get("color") or "").lower() in color_tokens]
                if color_hits:
                    rows = color_hits
            scored = sorted(
                (
                    (
                        sum(1 for t in tokens if t in f"{r.get('name') or ''} {r.get('color') or ''}".lower()),
                        r,
                    )
                    for r in rows
                ),
                key=lambda x: x[0],
                reverse=True,
            )
            if scored and scored[0][0] >= max(2, len(tokens) // 2):
                return scored[0][1]
            if scored and scored[0][0] >= 1 and len(tokens) <= 2:
                return scored[0][1]
        best: tuple[int, dict[str, Any]] | None = None
        for c in cands:
            blob = f"{c.get('name') or ''} {c.get('color') or ''} {c.get('sku') or ''}".lower()
            sc = _score_blob(blob, tokens)
            if sc and (best is None or sc > best[0]):
                best = (sc, c)
        # Require a strong overlap so a lone shared word ("sneaker") can't win
        if best and best[0] >= max(2, (len(tokens) + 1) // 2):
            return best[1]
        if rows:
            return rows[0]

    # "add it / add this" → most recent candidate
    if cands:
        return cands[0]
    return None


def _format_cart_line(cart: dict[str, Any]) -> str:
    items = cart.get("items") or []
    if not items:
        return "Cart is empty."
    listing = ", ".join(f"{i['name']} ({i['color']}) x{i['qty']}" for i in items)
    total = cart.get("total")
    if total is None:
        total = sum(float(i.get("price") or 0) * int(i.get("qty") or 0) for i in items)
    return f"Cart: {listing}. Total ${float(total):.0f}."


def _session_get(session_id: str) -> dict[str, Any] | None:
    from app.db import get_db, loads, row_to_dict

    with get_db() as conn:
        row = conn.execute("SELECT * FROM sessions WHERE session_id = ?", (session_id,)).fetchone()
        if not row:
            return None
        d = row_to_dict(row)
        assert d
        d["state"] = loads(d.pop("state_json"), {})
        return d


def _session_save_state(session_id: str, state: dict[str, Any], customer_id: int | None = None) -> None:
    from app.db import dumps, get_db

    with get_db() as conn:
        if customer_id is not None:
            conn.execute(
                "UPDATE sessions SET state_json=?, customer_id=?, updated_at=CURRENT_TIMESTAMP WHERE session_id=?",
                (dumps(state), customer_id, session_id),
            )
        else:
            conn.execute(
                "UPDATE sessions SET state_json=?, updated_at=CURRENT_TIMESTAMP WHERE session_id=?",
                (dumps(state), session_id),
            )


def _save_message(session_id: str, role: str, text: str, media_ids: list[str], trace_id: str, meta: dict | None = None) -> None:
    from app.db import dumps, get_db
    from app.tenancy import get_shop_id

    with get_db() as conn:
        conn.execute(
            "INSERT INTO messages (shop_id, session_id, role, text, media_ids_json, channel_meta_json, trace_id) VALUES (?,?,?,?,?,?,?)",
            (get_shop_id(), session_id, role, text, dumps(media_ids), dumps(meta or {}), trace_id),
        )


def ensure_session(channel: str, phone: str | None = None, session_id: str | None = None) -> dict[str, Any]:
    from app.db import dumps, get_db
    from app.tenancy import get_shop_id

    settings = get_settings()
    shop_id = get_shop_id()
    if session_id:
        existing = _session_get(session_id)
        if existing:
            # Keep session on its shop if already created
            if existing.get("shop_id"):
                from app.tenancy import set_shop_id

                set_shop_id(existing["shop_id"])
            # App phone is source of truth — re-bind customer when phone is present.
            if phone and (
                existing.get("phone_e164") != phone
                or not existing.get("customer_id")
            ):
                customer = shop_api.lookup_customer_by_phone(phone)
                with get_db() as conn:
                    conn.execute(
                        "UPDATE sessions SET phone_e164=?, customer_id=?, updated_at=CURRENT_TIMESTAMP WHERE session_id=?",
                        (phone, customer["id"] if customer else None, session_id),
                    )
                existing = _session_get(session_id) or existing
            return existing
    sid = session_id or f"sess-{uuid4().hex[:12]}"
    customer = shop_api.lookup_customer_by_phone(phone) if phone else None
    with get_db() as conn:
        conn.execute(
            "INSERT INTO sessions (session_id, shop_id, customer_id, phone_e164, channel, version_id, state_json) VALUES (?,?,?,?,?,?,?)",
            (sid, shop_id, customer["id"] if customer else None, phone, channel, settings.shopbot_version, dumps({})),
        )
    sess = _session_get(sid)
    assert sess
    return sess


def _media_paths(media_ids: list[str]) -> list[Path]:
    paths = []
    from app.db import get_db

    with get_db() as conn:
        for mid in media_ids:
            row = conn.execute("SELECT path FROM media WHERE media_id = ?", (mid,)).fetchone()
            if row:
                p = DATA_DIR / row["path"] if not Path(row["path"]).is_absolute() else Path(row["path"])
                if p.exists():
                    paths.append(p)
    return paths


def _resolve_customer(nin, sess: dict[str, Any], phone: str | None) -> dict[str, Any] | None:
    """Always prefer the app/session phone — never ask the caller for their number."""
    if nin and nin.customer:
        return nin.customer
    cid = sess.get("customer_id") or (sess.get("state") or {}).get("customer_id")
    if cid:
        cust = shop_api.get_customer(int(cid))
        if cust:
            return cust
    ph = (phone or (nin.phone if nin else None) or sess.get("phone_e164") or "").strip()
    if ph:
        return shop_api.lookup_customer_by_phone(ph)
    return None


def _orders_newest_first(orders: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return sorted(orders or [], key=lambda o: o.get("placed_at") or "", reverse=True)


def _wants_last_order(text: str) -> bool:
    low = (text or "").lower()
    return bool(
        re.search(
            r"\b(last|latest|recent|newest|most recent)\b|"
            r"آخر|الاخير|الأخير|آخر طلب|الطلب الأخير|akher|akheer|laste|el akher",
            low,
            re.I,
        )
    )


def _has_product_content_cue(text: str) -> bool:
    """True when the user named a product/color — not a vague 'where's my order'."""
    low = (text or "").lower()
    if not low.strip():
        return False
    if re.search(
        r"\b(where|status|track|tracking|update|eta|shipping|arrive|delivery)\b|"
        r"وين|وينو|وضع|تتبع|التتبع|الشحن|يوصل",
        low,
        re.I,
    ) and not any(any(a in low for a in aliases) for aliases in _PRODUCT_ALIASES.values()):
        # Pure tracking ask with no product word → not a contents pick
        if not re.search(
            r"\b(sneaker|runner|shoe|shoes|tee|t-?shirt|blazer|jacket|chino|tote|bag|"
            r"black|blue|red|navy|beige|green|white|"
            r"sobbat|sababit|kabbout|kabboot|كندرة|حذاء|أحذية|تيشيرت|بليزر|بنطلون|شنطة|"
            r"أسود|ازرق|أزرق|أحمر|احمر|كحلي|بيج)\b",
            low,
            re.I,
        ):
            return False
    if any(any(a in low for a in aliases) for aliases in _PRODUCT_ALIASES.values()):
        return True
    return bool(
        re.search(
            r"\b(sneaker|runner|shoe|shoes|tee|t-?shirt|blazer|jacket|chino|tote|bag|"
            r"black|blue|red|navy|beige|green|white|"
            r"sobbat|sababit|kabbout|كندرة|حذاء|أحذية|تيشيرت|بليزر|بنطلون|شنطة)\b|"
            r"فيه|في طلب|اللي فيه|اللي فيها|with the|the one with",
            low,
            re.I,
        )
    )


def _match_customer_order_by_contents(
    orders: list[dict[str, Any]], text: str, state: dict[str, Any]
) -> str | None:
    """Match an order by product/contents the customer mentioned."""
    if not orders or not _has_product_content_cue(text or ""):
        return None
    low = (text or "").lower()
    scored: list[tuple[int, str]] = []
    for o in orders:
        fused = shop_api.fused_order_record(o["order_id"]) or {}
        # Require an actual product cue match — never treat single-line orders as automatic hits.
        line = None
        for _key, aliases in _PRODUCT_ALIASES.items():
            if any(a in low for a in aliases):
                for ln in fused.get("lines") or []:
                    name = (ln.get("product_name") or "").lower()
                    if any(a in name for a in aliases):
                        line = ln
                        break
            if line:
                break
        if line:
            scored.append((3, o["order_id"]))
            continue
        blob = " ".join(
            f"{ln.get('product_name') or ''} {ln.get('color') or ''} {ln.get('sku') or ''}"
            for ln in (fused.get("lines") or [])
        ).lower()
        hits = 0
        stop = {
            "order",
            "talab",
            "طلب",
            "the",
            "and",
            "with",
            "my",
            "about",
            "status",
            "where",
            "one",
            "that",
            "this",
            "last",
            "from",
        }
        for tok in re.findall(r"[a-zA-Z\u0600-\u06FF]{3,}", low):
            if tok in stop:
                continue
            if tok in blob:
                hits += 1
        if hits:
            scored.append((hits, o["order_id"]))
    if not scored:
        return None
    scored.sort(key=lambda x: x[0], reverse=True)
    best = scored[0][0]
    winners = [oid for score, oid in scored if score == best]
    return winners[0] if len(winners) == 1 else None


def _format_order_choices(orders: list[dict[str, Any]], lang: str = "en") -> str:
    bits: list[str] = []
    for o in _orders_newest_first(orders)[:5]:
        fused = shop_api.fused_order_record(o["order_id"]) or {}
        lines = fused.get("lines") or []
        names = []
        for ln in lines[:2]:
            n = (ln.get("product_name") or ln.get("variant_id") or "item").strip()
            names.append(n)
        items = ", ".join(names) if names else "items"
        if len(lines) > 2:
            items += "…"
        status = fused.get("shipping_status") or fused.get("status") or o.get("status") or "?"
        if lang in {"ar", "arabizi"}:
            bits.append(f"{o['order_id']} ({items} — {status})")
        else:
            bits.append(f"{o['order_id']} ({items} — {status})")
    return "; ".join(bits)


def _pick_order_id(nin, customer, state, text: str = "") -> str | None:
    """
    Resolve which order the customer means:
    explicit number → last/latest → contents → single order → sticky state.
    Returns None when multiple orders need a clarifying question.
    """
    spoken = text or (nin.clean_text if nin else "") or ""
    # Explicit number always wins (and must belong to this customer when known)
    if nin and nin.order_ids:
        oid = nin.order_ids[0]
        if customer:
            owned = {o["order_id"] for o in shop_api.get_orders_for_customer(customer["id"])}
            if oid in owned:
                return oid
            # Wrong number for this account — don't silently use another customer's order
            return None
        return oid

    if not customer:
        return state.get("order_id")

    orders = shop_api.get_orders_for_customer(customer["id"])
    if not orders:
        return None

    if _wants_last_order(spoken):
        return _orders_newest_first(orders)[0]["order_id"]

    by_contents = _match_customer_order_by_contents(orders, spoken, state)
    if by_contents:
        return by_contents

    if len(orders) == 1:
        return orders[0]["order_id"]

    # Sticky when they clearly refer back ("it", "that order") or ask shipping/price/contents
    if state.get("order_id") and re.search(
        r"\b(it|that|this|same|the order|my order)\b|"
        r"\b(ship|shipping|shipped|tracking|eta|delivery|delivered|carrier|status|package|parcel|"
        r"price|total|cost|paid|pay|amount|bill|items?|contents?|details?|how much)\b|"
        r"where\s+(is\s+)?(it|that|now)|"
        r"هيدا|هيدا الطلب|نفس|هاد|هذا|بالشحن|انشحن|التتبع|وينو|وين صار|قديش|كم دفعت|شو طلب|مجموع",
        spoken,
        re.I,
    ):
        owned = {o["order_id"] for o in orders}
        if state.get("order_id") in owned:
            return state.get("order_id")

    # Price / contents / "my order" without a sticky id → newest order (call-friendly)
    if _is_order_info_ask(spoken) or re.search(
        r"\b(my order|the order|order status|where.*(order|package|parcel))\b|"
        r"طلبي|الطلب",
        spoken,
        re.I,
    ):
        return _orders_newest_first(orders)[0]["order_id"]

    # Multiple orders + vague ask → caller should prompt which one
    return None


def _is_order_info_ask(text: str) -> bool:
    """Price, total, paid, contents, or 'tell me about my order' — live order facts, not policy."""
    low = (text or "").lower()
    return bool(
        re.search(
            r"how much (was|is|did|do).*(order|pay|i pay|i paid|cost|total|it cost)|"
            r"(price|total|cost|amount) (of |for )?(my |the |this |that )?order|"
            r"order (price|total|cost|amount|bill|details?)|"
            r"(my |the )?(order )?total\b|"
            r"how much did i (pay|spend)|"
            r"what did (it|the order|my order) cost|"
            r"what('?s| is) the (price|total|cost|bill)|"
            r"what (did|do) i (order|buy|get|purchase)|"
            r"what('?s| is) in (my |the )?order|"
            r"(items?|contents?|products?) (in |of |on )?(my |the )?order|"
            r"tell me (about )?(my |the )?order|"
            r"قديش\s*(ال)?طلب|كم\s*دفعت|شو\s*طلبت|شو\s*في\s*(ال)?طلب|مجموع\s*(ال)?طلب|"
            r"(2adesh|addeesh|2addeesh).{0,12}(talab|order)|kam (el )?(total|talab)",
            low,
            re.I,
        )
    )


def _is_order_price_ask(text: str) -> bool:
    low = (text or "").lower()
    return bool(
        re.search(
            r"how much|price|total|cost|paid|pay|amount|bill|قديش|كم دفعت|مجموع|"
            r"2adesh|addeesh|kam (el )?total",
            low,
            re.I,
        )
    ) and not re.search(
        r"\b(refund|money back|استرجاع|duration|window|return|cancel|ship|shipping)\b",
        low,
        re.I,
    )


def _is_policy_window_ask(text: str) -> bool:
    """True when the customer asks about durations/windows/policies, not to act now."""
    low = (text or "").lower()
    # Order price / what I ordered is live order data — not a policy window
    if _is_order_info_ask(low) and not re.search(
        r"\b(return|cancel|refund|duration|window|days?\s+to|how many days)\b|"
        r"قديش يوم|كم يوم|م(?:دة|دّة)",
        low,
        re.I,
    ):
        return False
    return bool(
        re.search(
            r"\b(how many|how long|how much|duration|window|until when|time (to|that|for|i can)|"
            r"days?\s+(to|can|for|i)|policy|eligible|before (it |the order )?ships?)\b|"
            r"قديش|كم يوم|م(?:دة|دّة)|حتى متى|لحد متى",
            low,
            re.I,
        )
    )


def _is_cancel_action_ask(text: str) -> bool:
    """True when they want to cancel an order now (not ask cancel policy)."""
    low = (text or "").lower()
    if not re.search(r"\bcancel\b|الغي|ألغي|إلغاء|الغاء|alghi|elghi", low):
        return False
    if _is_policy_window_ask(low) and not re.search(
        r"\b(please cancel|i want to cancel|cancel (my|the|this|that) order|cancel it|cancel now)\b|"
        r"بدي الغي|بدي ألغي|الغي الطلب",
        low,
    ):
        return False
    return True


def _specialize_open_qa_tasks(tasks: list[str], text: str, state: dict[str, Any]) -> list[str]:
    """Map open could/why/how questions onto the right specialist buckets."""
    low = (text or "").lower()
    out = list(tasks)

    # Live order facts (price / contents / what did I order) → orders specialist
    if _is_order_info_ask(low):
        if "orders" not in out:
            out.insert(0, "orders")
        out = [t for t in out if t not in {"help", "greeting", "vision", "knowledge", "returns", "cancel"}]
        if "orders" not in out:
            out.insert(0, "orders")
        return out

    is_open = bool(
        re.search(
            r"\b(could i|can i|why|how many|how long|how much|when can|is it possible)\b|"
            r"ليش|قديش|ممكن|بقدر|أقدر|اقدر|فيني",
            low,
            re.I,
        )
    )
    if not is_open and "knowledge" not in out:
        return out

    # Policy duration asks (return window, cancel window, or both) → knowledge specialist(s)
    # Multi-agent still merges parts; we just avoid firing cancel/return ACTION flows.
    if _is_policy_window_ask(low) and re.search(
        r"\b(return|cancel|refund|ship|shipping|delivery)\b|مرتجع|إرجاع|ارجاع|الغاء|إلغاء|شحن",
        low,
        re.I,
    ):
        if "knowledge" not in out:
            out.insert(0, "knowledge")
        drop = {"help", "greeting", "vision", "orders"}
        if not _is_cancel_action_ask(low):
            drop.add("cancel")
        # Duration/window return asks are knowledge, not open-a-return / refund-status
        if re.search(r"\b(return|مرتجع|إرجاع|ارجاع)\b", low) and not re.search(
            r"\b(want to return|return (it|this|that|my|the)|please return|i want to return)\b|"
            r"بدي ارجع|فيني ارجع",
            low,
        ):
            drop.add("returns")
        out = [t for t in out if t not in drop]
        if "knowledge" not in out:
            out.insert(0, "knowledge")
        return out

    # Address eligibility
    if re.search(r"\baddress\b|عنوان|change.*(address|ship)", low, re.I):
        if "address" not in out:
            out.insert(0, "address")
        out = [t for t in out if t not in {"help", "greeting", "vision"}]
        return out

    # Return window / could I return
    if re.search(
        r"\breturn\b|refund|مرتجع|إرجاع|ارجاع|send back|how many days|قديش|كم يوم",
        low,
        re.I,
    ):
        if "returns" not in out and "knowledge" not in out:
            out.insert(0, "knowledge")
        out = [t for t in out if t not in {"help", "greeting", "vision"}]
        return out

    # General how-long shipping → knowledge (not order picker)
    if re.search(r"how long.*ship|shipping take|delivery take|قديش.*شحن", low, re.I):
        if "knowledge" not in out:
            out.insert(0, "knowledge")
        out = [t for t in out if t not in {"help", "greeting", "vision", "orders"}]
        return out

    # Why/where shipping on a known order → orders; else knowledge
    if re.search(
        r"\b(ship|shipping|shipped|delivery|carrier|tracking|eta)\b|شحن|بالشحن|انشحن",
        low,
        re.I,
    ):
        order_specific = bool(
            state.get("order_id")
            and re.search(
                r"\b(why|where|status|is it|isn'?t|my order|\bit\b|this order|that order)\b|ليش|وين",
                low,
                re.I,
            )
        )
        if order_specific:
            if "orders" not in out:
                out.insert(0, "orders")
            out = [t for t in out if t not in {"help", "greeting", "vision", "knowledge"}]
        elif "knowledge" not in out:
            out.insert(0, "knowledge")
            out = [t for t in out if t not in {"help", "greeting", "vision"}]
        return out

    if is_open and "knowledge" not in out and not ({"orders", "returns", "address", "cancel"} & set(out)):
        out.insert(0, "knowledge")
        out = [t for t in out if t not in {"help", "greeting"}]
    return out


def _grounded_open_answer(
    text: str,
    *,
    customer: dict[str, Any] | None,
    order_id: str | None,
    out_lang: str,
) -> str | None:
    """
    Merge live order facts + policy RAG for could/why/how questions.
    Returns a short grounded answer, or None if not an open-QA ask.
    """
    low = (text or "").lower()
    is_open = bool(
        re.search(
            r"\b(could i|can i|why|how many|how long|how much|when can|is it possible|how does|what if)\b|"
            r"ليش|قديش|ممكن|بقدر|أقدر|اقدر|فيني",
            low,
            re.I,
        )
    )
    if not is_open:
        return None

    tier = (customer or {}).get("loyalty_tier", "standard")
    kb = rag.answer_from_knowledge(text or "", loyalty_tier=tier)
    policy = (kb.get("answer") or "").strip()
    fused = shop_api.fused_order_record(order_id) if order_id else None

    # Why / shipping justification with live order
    if fused and re.search(
        r"\b(why|ship|shipping|shipped|delivery|status|where|tracking|carrier)\b|ليش|شحن|وين",
        low,
        re.I,
    ):
        status = str(fused.get("status") or "")
        ship = fused.get("shipping_status")
        oid = fused.get("order_id")
        pre_ship = not ship and status.lower() in {"confirmed", "processing", "pending", "placed", "packed"}
        if out_lang == "ar":
            if pre_ship:
                core = (
                    f"طلبك رقم {oid} لسا بالمتجر ({status}) — لسا ما انسلم لشركة الشحن، "
                    "لهيك ما في تتبع شحن هلّأ."
                )
            elif ship:
                core = f"طلبك رقم {oid} وضع الشحن: {ship}."
                if fused.get("eta"):
                    core += f" الوصول المتوقع {fused.get('eta')}."
            else:
                core = f"طلبك رقم {oid} وضعه: {status}."
            if policy and "I do not know" not in policy:
                # Keep Arabic core; skip English policy dump on AR call
                return core
            return core
        if pre_ship:
            core = (
                f"Order {oid} is {status} at the shop — it has not been handed to the carrier yet, "
                "so there is no live shipping scan."
            )
        elif ship:
            core = f"Order {oid} shipping status is {str(ship).replace('_', ' ')}."
            if fused.get("eta"):
                core += f" ETA {fused.get('eta')}."
        else:
            core = f"Order {oid} status is {status}."
        if policy and "I do not know" not in policy:
            # One short policy reinforcement if it adds shipping context
            if re.search(r"carrier|business day|ship", policy, re.I):
                first = re.split(r"(?<=[.!?])\s+", policy)[0].strip()
                if first and first.lower() not in core.lower():
                    core = f"{core} {first}"
        return core

    # Could I change address — policy + live eligibility
    if fused and re.search(r"\baddress\b|عنوان", low, re.I):
        decision = check_address_change(str(fused.get("status") or ""))
        if out_lang == "ar":
            if decision.allow:
                return f"نعم، على طلب {fused.get('order_id')} لسا فيك تغيّر العنوان لأنّه ما انشحن بعد. قولي العنوان الجديد: شارع، مدينة، بلد."
            return f"لا، طلب {fused.get('order_id')} صار بالشحن أو مكتمل — ما فيني غيّر العنوان هلأ. في زميل يقدر يشوف خيار اعتراض الشحنة."
        if decision.allow:
            return (
                f"Yes — on order {fused.get('order_id')} you can still change the address because it has not shipped yet. "
                "Tell me the new address as: street, city, country."
            )
        return (
            f"No — order {fused.get('order_id')} has already shipped or completed, so the address is locked. "
            "A colleague can check intercept options."
        )

    # Order price / total / contents from live fused record
    if fused and _is_order_info_ask(low):
        total = fused.get("total")
        lines = fused.get("lines") or []
        oid = fused.get("order_id")
        if out_lang == "ar":
            from app.output.arabic_speech import speak_amount

            items = "، ".join(
                f"{ln.get('product_name') or 'قطعة'} بـ {speak_amount(int(float(ln.get('unit_price') or 0)))} دولار"
                for ln in lines[:4]
            )
            if total is not None:
                return (
                    f"طلبك رقم {oid} مجموعه {speak_amount(int(float(total)))} دولار"
                    + (f". فيه: {items}." if items else ".")
                )
            return f"طلبك رقم {oid}" + (f" فيه: {items}." if items else ".")
        items = ", ".join(
            f"{ln.get('product_name') or 'item'} (${float(ln.get('unit_price') or 0):.0f})"
            for ln in lines[:4]
        )
        if total is not None:
            return f"Order {oid} total is ${float(total):.0f}" + (f". Items: {items}." if items else ".")
        return f"Order {oid}" + (f" items: {items}." if items else ".")

    # Default: speakable RAG policy answer
    if kb.get("found") and policy:
        if out_lang == "ar":
            from app.i18n.replies import localize_reply

            localized = localize_reply(policy, "ar")
            if re.search(r"[\u0600-\u06FF]", localized):
                return localized
        return policy
    return None


def _maybe_llm_paraphrase_grounded(text: str, grounded: str, *, out_lang: str, channel: str) -> str:
    """Optional LLM polish of already-grounded facts — never the only source of truth."""
    if not grounded or channel != "voice":
        return grounded
    try:
        from app.llm.client import get_llm

        llm = get_llm()
        if not llm.available:
            return grounded
        drafted = llm.draft_reply(
            channel=channel,
            user_text=text or "",
            tool_facts={"facts": [grounded], "tasks": ["knowledge"], "reply_language": out_lang},
            rule_flags={"channel": channel, "reply_language": out_lang, "grounded_only": True},
            history=[],
            reply_language=out_lang,
        )
        if drafted and len(drafted.strip()) > 12:
            # Reject drafts that invent different day counts than the grounded line
            g_nums = set(re.findall(r"\b\d+\b", grounded))
            d_nums = set(re.findall(r"\b\d+\b", drafted))
            if g_nums and d_nums and not d_nums.issubset(g_nums | {"1", "2", "3", "4", "5"}):
                return grounded
            return drafted.strip()
    except Exception:
        return grounded
    return grounded


_PRODUCT_ALIASES = {
    "sneaker": ("sneaker", "runner", "shoe", "shoes", "sobbat", "sababit", "حذاء", "أحذية"),
    "tee": ("tee", "t-shirt", "tshirt", "shirt"),
    "blazer": ("blazer", "jacket", "coat", "kabbout", "kabboot", "كابوت"),
}


def _match_order_line(fused: dict[str, Any] | None, text: str, state: dict[str, Any]) -> dict[str, Any] | None:
    """Pick an order line from spoken/typed product cues or pending return context."""
    if not fused:
        return None
    lines = fused.get("lines") or []
    if not lines:
        return None
    low = (text or "").lower()
    pending_vid = state.get("pending_return_variant_id")
    if pending_vid:
        for ln in lines:
            if ln.get("variant_id") == pending_vid:
                return ln
    pending_name = (state.get("pending_return_name") or "").lower()
    if pending_name:
        for ln in lines:
            name = (ln.get("product_name") or "").lower()
            if pending_name in name or any(tok and tok in name for tok in pending_name.split()):
                return ln
    for _key, aliases in _PRODUCT_ALIASES.items():
        if any(a in low for a in aliases):
            for ln in lines:
                name = (ln.get("product_name") or "").lower()
                if any(a in name for a in aliases):
                    return ln
    # Last catalog product discussed
    for cand in state.get("last_candidates") or []:
        pname = (cand.get("name") or "").lower()
        for ln in lines:
            if pname and pname in (ln.get("product_name") or "").lower():
                return ln
    if len(lines) == 1:
        return lines[0]
    return None


def _infer_refund_amount(nin, order_id: str | None, state: dict[str, Any], text: str) -> float | None:
    """Prefer shop/shipping-confirmed return amount; never invent a wrong total."""
    forced = state.pop("_force_refund_amount", None)
    if forced is not None:
        return float(forced)
    if order_id:
        eligible = shop_api.eligible_refund_for_order(order_id)
        if eligible.get("ok") and eligible.get("amount") is not None:
            return float(eligible["amount"])
        # Confirmed return already refunded — surface that amount for messaging
        if eligible.get("error") == "already_refunded" and eligible.get("amount") is not None:
            return float(eligible["amount"])
    if state.get("pending_return_amount") is not None:
        return float(state["pending_return_amount"])
    if not order_id:
        return float(nin.amount) if nin.amount is not None else None
    fused = shop_api.fused_order_record(order_id)
    line = _match_order_line(fused, text or nin.clean_text or "", state)
    if line:
        return float(line.get("unit_price") or 0) * int(line.get("qty") or 1)
    if nin.amount is not None:
        return float(nin.amount)
    low = (nin.clean_text or text or "").lower()
    if re.search(r"\b(my money|the money|whole|full|total|kullo|kello|كل)\b", low) and fused:
        # Only allow full total if every line is in a confirmed return (rare)
        return None
    return None


def _short_clarify(lang: str = "en") -> str:
    """Mid-chat clarify — never re-dump the full «Hi Sara / مرحبا» intro."""
    from app.tools import shop_api

    rows = shop_api.search_catalog()
    names: list[str] = []
    seen: set[str] = set()
    for r in rows:
        n = r.get("name") or ""
        if n and n not in seen:
            seen.add(n)
            names.append(n)
        if len(names) >= 5:
            break
    catalog = ", ".join(names) if names else "our catalog items"
    if lang in {"ar", "arabizi"}:
        return (
            f"ما لقيت هالمنتج بهالمتجر. عنا مثلاً: {catalog}. "
            "قِلّي اسم منتج، ابعت صورة، أو اسأل عن طلبك/الإرجاع."
        )
    return (
        f"I couldn't find that in this store. We carry items like: {catalog}. "
        "Name a product, send a photo, or ask about your order/return."
    )


def _help_text(channel: str, lang: str = "en", customer_name: str | None = None) -> str:
    from app.tenancy import get_shop

    shop = get_shop() or {}
    shop_name = shop.get("name") or get_settings().shop_name
    first = (customer_name or "").split()[0] if customer_name else ""
    # Arabic + Arabizi output → Arabic script always
    if lang in {"ar", "arabizi"}:
        name_ar = {"sara": "سارة", "omar": "عُمَر"}.get(first.lower(), "") if first else ""
        greet = f"مرحبا {name_ar}. " if name_ar else ("مرحبا. " if not first else "مرحبا. ")
        base = (
            f"أنا شوب بوت لمتجر {shop_name}. بقدر أساعدك بتتبع الطلبات، المرتجعات والاسترجاع، "
            "تغيير العنوان، صور المنتجات، الألوان، واللوك بوك."
        )
        if channel == "sms":
            return greet + base + " على SMS اختصر. واتساب للصور."
        if channel == "voice":
            # Short for fast Arabic TTS on Call — no Latin names
            return greet + "أنا شوب بوت. قِلّي عَن طَلَبَك أو الإرْجاع."
        return greet + base + " أرسل صورة، اسأل عن منتج، أو قل وين طلبك."
    greet = f"Hi {first}. " if first else "Hi. "
    base = (
        f"I'm ShopBot for {shop_name}. I can help with order tracking, returns & refunds, "
        "address changes, product photos, other colors, lookbooks, and style ideas (best 3–4)."
    )
    if channel == "sms":
        return greet + base + " On SMS keep it short. Switch to WhatsApp for photos."
    if channel == "voice":
        return greet + "I'm ShopBot. Tell me about your order or return."
    return greet + base + " Send a photo, ask for a product, or say where your order is."


def _reply_matches_language(text: str, lang: str, *, channel: str = "whatsapp") -> bool:
    """Reject LLM drafts that ignore the reply language (Arabic script for ar + arabizi)."""
    if not text or not text.strip():
        return False
    has_ar = bool(re.search(r"[\u0600-\u06FF]", text))
    # Arabic OR Arabizi mode → agent always writes Arabic letters
    if lang in {"ar", "arabizi"}:
        return has_ar
    return not has_ar


def handle_turn(
    *,
    session_id: str,
    text: str,
    channel: str,
    phone: str | None = None,
    media_ids: list[str] | None = None,
    language_pref: str | None = None,
) -> dict[str, Any]:
    media_ids = media_ids or []
    sess = ensure_session(channel, phone=phone, session_id=session_id)
    state = dict(sess.get("state") or {})
    tracer = Tracer(session_id=sess["session_id"])
    tracer.log("ingress", {"channel": channel, "text": text, "media_count": len(media_ids), "language_pref": language_pref})

    # After handoff: AI stays silent — customer messages wait for the human agent
    if state.get("ai_muted") or state.get("human_active"):
        _save_message(sess["session_id"], "user", text, media_ids, tracer.trace_id, {"awaiting_human": True})
        tracer.log("ai_muted", {"handoff_id": state.get("human_handoff_id")})
        _session_save_state(sess["session_id"], state, customer_id=state.get("customer_id"))
        lang = state.get("language") or "en"
        return {
            "text": "",
            "images": [],
            "session_id": sess["session_id"],
            "trace_id": tracer.trace_id,
            "version_id": tracer.version_id,
            "handoff": {"id": state.get("human_handoff_id")} if state.get("human_handoff_id") else None,
            "tasks": ["human_mode"],
            "ai_muted": True,
            "human_mode": True,
            "language": lang,
            "tts_lang": None,
            "skip_tts": True,
        }

    inbound = guard_inbound(text, len(media_ids), channel)
    tracer.log("rule_decision", {"inbound": inbound.reason or "ok", "notes": inbound.notes})

    if inbound.reason == "sms_no_images":
        reply = format_for_channel(
            channel,
            "SMS cannot carry images. Switch to WhatsApp (or Telegram later) to send photos.",
            [],
        )
        _save_message(sess["session_id"], "user", text, media_ids, tracer.trace_id)
        _save_message(sess["session_id"], "assistant", reply["text"], [], tracer.trace_id, reply)
        return {**reply, "session_id": sess["session_id"], "trace_id": tracer.trace_id, "version_id": tracer.version_id, "handoff": None, "tasks": ["channel_guard"]}

    force_lang = language_pref if language_pref in {"en", "ar", "arabizi"} else None
    # Call: if they spoke Arabic/Arabizi, never force English — agent must speak Arabic
    if channel == "voice":
        from app.i18n.language import detect_language

        spoken = detect_language(text or "", sticky=state.get("language"))
        if spoken in {"ar", "arabizi"}:
            force_lang = spoken
        elif force_lang == "en" and state.get("language") in {"ar", "arabizi"}:
            # Keep sticky Arabic on the call after first Arabic turn
            force_lang = state.get("language")
    app_phone = (phone or sess.get("phone_e164") or "").strip() or None
    nin = normalize(
        text,
        phone=app_phone,
        channel=channel,
        media_ids=media_ids,
        sticky_language=state.get("language"),
        force_language=force_lang if channel == "voice" else None,
    )
    customer = _resolve_customer(nin, sess, app_phone)
    if customer:
        state["customer_id"] = customer["id"]
        # Keep session row in sync with the app identity
        if not sess.get("customer_id") or sess.get("phone_e164") != (app_phone or sess.get("phone_e164")):
            from app.db import get_db

            with get_db() as conn:
                conn.execute(
                    "UPDATE sessions SET customer_id=?, phone_e164=COALESCE(?, phone_e164), updated_at=CURRENT_TIMESTAMP WHERE session_id=?",
                    (customer["id"], app_phone, sess["session_id"]),
                )
            sess["customer_id"] = customer["id"]
            if app_phone:
                sess["phone_e164"] = app_phone
    sticky = state.get("language")
    lang = force_lang or nin.language or sticky or "en"
    # If message clearly Arabic/Arabizi, prefer that over a stale sticky en
    if nin.language in {"ar", "arabizi"} and not (channel == "voice" and force_lang):
        lang = nin.language
    # Keep sticky AR/Arabizi for short English affirmations / continuations mid-chat
    if (
        not force_lang
        and sticky in {"ar", "arabizi"}
        and nin.language == "en"
        and (
            re.match(
                r"^(yes|yeah|yep|ok|okay|sure|please|yes please|eh|aywa|tmam|na3am)[!?.\s]*$",
                (text or "").strip(),
                re.I,
            )
            or re.search(
                r"give me my refund|you should know|return (it|the|them)|could i\??$",
                (text or "").lower(),
            )
        )
    ):
        lang = sticky
    state["language"] = lang
    # Input may be Arabizi/Arabic; agent OUTPUT is always Arabic script for both modes
    out_lang = "ar" if lang in {"ar", "arabizi"} else "en"

    # Route on corrected / glossed text (typos + Arabizi/Arabic gloss) so intents stay dynamic
    routed_text = nin.clean_text or text
    intent = classify(routed_text, has_media=bool(media_ids), state=state)
    tasks = list(intent.intents)

    # Sticky order: status / shipping / price / contents follow-ups stay on that order.
    _sticky_txt = routed_text or text or ""
    _bare_how_much = bool(re.fullmatch(r"\s*how much\??\s*", _sticky_txt, re.I)) or bool(
        re.fullmatch(r"\s*قديش\??\s*", _sticky_txt)
    )
    _refund_pending = state.get("pending_refund_amount") is not None or state.get("pending_return_amount") is not None
    _refund_ask = bool(re.search(r"\b(refund|money back|استرجاع)\b", _sticky_txt, re.I))
    if state.get("order_id") and not _refund_ask and not (_bare_how_much and _refund_pending) and (
        _is_order_info_ask(_sticky_txt)
        or re.search(
            r"\b(ship|shipping|shipped|tracking|eta|delivery|delivered|carrier|package|parcel|status|"
            r"where\s+is\s+it|where\s+is\s+that|where\s+now|on the way|in transit|out for delivery|"
            r"why\s+(isn'?t|is\s+not|hasn'?t|won'?t)|not\s+(shipping|shipped|moving|left)|"
            r"how much|price|total|cost|paid|pay)\b|"
            r"وين|صار|بالشحن|انشحن|التتبع|يوصل|وصل|وينو|ليش|قديش|كم دفعت|شو طلب|مجموع",
            _sticky_txt,
            re.I,
        )
    ):
        tasks = [t for t in tasks if t not in {"help", "greeting", "vision", "continue", "knowledge"}]
        if "orders" not in tasks:
            tasks.insert(0, "orders")

    tasks = _specialize_open_qa_tasks(tasks, routed_text or text or "", state)

    tracer.log("route", {"tasks": tasks, "scores": intent.scores, "out_lang": out_lang})

    # Early human / frustration escalate — full briefing for Ops
    if inbound.escalate and inbound.reason in {"user_requested", "frustration"} or "human" in tasks:
        # Ensure order_id is on state before briefing
        oid_pre = _pick_order_id(nin, customer, state, text or "")
        if oid_pre:
            state["order_id"] = oid_pre
        reason = inbound.reason or "user_requested"
        summary, payload = build_handoff_briefing(
            session_id=sess["session_id"],
            reason=reason,
            last_user_text=text or "",
            phone=phone,
            channel=channel,
            customer=customer,
            state=state,
        )
        ticket = create_handoff(sess["session_id"], reason, summary, payload)
        state["ai_muted"] = True
        state["human_pending"] = True
        state["human_handoff_id"] = ticket.get("id")
        tracer.log("handoff_created", {"id": ticket.get("id"), "reason": reason, "order_id": state.get("order_id")})
        if out_lang == "ar":
            handoff_txt = (
                f"تَمام — وَصَّلْتَك مَع زَميل هَلَّأ (تَذْكِرة #{ticket.get('id')}). "
                "شارَكْت معُه مُلَخَّص المُحادَثة وْتَفاصيل الطَّلَب. البوت مِش رَح يِجاوب بَعد هَلْأ."
            )
        else:
            handoff_txt = (
                f"Connecting you now with a colleague (ticket #{ticket.get('id')}). "
                "I shared a full conversation summary and order notes with them. "
                "I'll step aside — a human will continue this chat."
            )
        reply = format_for_channel(channel, handoff_txt, [], language=out_lang)
        reply["language"] = lang
        reply["tts_lang"] = "ar-EG" if out_lang == "ar" else "en-US"
        reply["ai_muted"] = True
        reply["human_mode"] = True
        _save_message(sess["session_id"], "user", text, media_ids, tracer.trace_id)
        _save_message(sess["session_id"], "assistant", reply["text"], [], tracer.trace_id, {"handoff_id": ticket["id"]})
        _session_save_state(sess["session_id"], state, customer_id=customer["id"] if customer else None)
        return {**reply, "session_id": sess["session_id"], "trace_id": tracer.trace_id, "version_id": tracer.version_id, "handoff": ticket, "tasks": ["human"], "ai_muted": True, "human_mode": True}

    # If we asked "which order?" last turn, treat this reply as order selection.
    if state.get("pending_action") == "pick_order" and customer:
        # Don't also fire catalog/vision while the user is naming which order.
        tasks = [t for t in tasks if t not in {"vision", "help", "greeting", "knowledge"}]
        if "orders" not in tasks:
            tasks.append("orders")
        picked = _pick_order_id(nin, customer, state, text or "")
        if picked:
            state["order_id"] = picked
            state["pending_action"] = None
            state.pop("pending_order_ids", None)

    order_id = _pick_order_id(nin, customer, state, text or "")
    # Keep last order for pronoun follow-ups ("can I cancel it?", "refund it")
    if order_id and ({"orders", "cancel", "returns", "address"} & set(tasks)):
        state["order_id"] = order_id

    parts: list[str] = []
    outbound_images: list[dict[str, Any]] = []
    handoff = None

    # Affirmation / SMS offer follow-up
    declined_sms = False
    soft_no = bool(
        re.match(
            r"^(no|nope|nah|la|لا|لأ|كلا|ما بدي|ما بِدّي|not now|no thanks|no thank you)[!?.\s]*$",
            (text or "").strip(),
            re.I,
        )
    )
    if state.get("offer_sms") and soft_no and not (intent.is_affirmation or "affirmation" in tasks):
        state["offer_sms"] = False
        declined_sms = True
        if out_lang == "ar":
            parts.append("تَمام، ما في مُشْكِلة. بَدَّك تِتْأَكَّد مِن الإرْجاع أو شِي تاني؟")
        else:
            parts.append("Okay, no SMS. Want to check a return, or something else?")
        # Don't re-run orders/help — keep the decline line as the reply
        tasks = ["continue"]

    if intent.is_affirmation or "affirmation" in tasks:
        pending_act = state.get("pending_action")
        # Shared session action: SMS offer wins only when that is the pending act
        if pending_act == "sms_offer" or (state.get("offer_sms") and pending_act in {None, "sms_offer"}):
            if order_id and not (state.get("pending_return_amount") is not None and pending_act == "confirm_return"):
                phone_to = nin.phone or (customer or {}).get("phone_e164")
                fused = shop_api.fused_order_record(order_id)
                if phone_to and fused:
                    sms = shop_api.queue_sms(
                        phone_to,
                        f"Aura Shop: order {order_id} arrives {fused.get('eta')}.",
                        session_id=sess["session_id"],
                        order_id=order_id,
                    )
                    tracer.log("sms_queued", {"id": sms.get("id"), "to": phone_to, "order_id": order_id})
                    if out_lang == "ar":
                        parts.append("تَمام. سَجَّلْت إرْسال تَحْديث SMS. في شِي تاني؟")
                    else:
                        parts.append("Done. I queued an SMS update. Anything else?")
                    state["offer_sms"] = False
                    state["offer_sms_sent"] = True
                    state["pending_action"] = None
                    tasks = ["continue"]
                else:
                    if out_lang == "ar":
                        parts.append("ما قْدِرْت أَبْعَت الـ SMS — ناقِص رَقَم أو طَلَب.")
                    else:
                        parts.append("I could not send the SMS — missing phone or order.")
            elif state.get("pending_return_amount") is not None and order_id:
                tasks = [t for t in tasks if t != "affirmation"]
                if "returns" not in tasks:
                    tasks.append("returns")
                state["offer_sms"] = False
                state["pending_action"] = None
                shop_api.create_return_request(
                    order_id,
                    variant_id=state.get("pending_return_variant_id"),
                    reason="customer_return",
                    amount=float(state["pending_return_amount"]),
                )
                if out_lang == "ar":
                    parts.append(
                        f"تَمام — سَجَّلْت الإرْجاع عَ طَلَب {order_id}. "
                        "رَجِّع القطعة مَع التَّوْصيل — المَتجَر أو الشَّحْن بْيِأكِّدوا الاِسْتِلام."
                    )
                else:
                    parts.append(
                        f"Okay — return noted on order {order_id}. "
                        "Hand the item to delivery. Shop/shipping will confirm receipt, then I can refund."
                    )
            else:
                if out_lang == "ar":
                    parts.append("تمام. شو بتحب أعمل بعدين؟")
                else:
                    parts.append("Got it. What would you like me to do next?")
        elif pending_act == "pick_return_line" and order_id:
            tasks = [t for t in tasks if t != "affirmation"]
            if "returns" not in tasks:
                tasks.append("returns")
            state["offer_sms"] = False
        elif state.get("pending_return_amount") is not None and order_id:
            tasks = [t for t in tasks if t != "affirmation"]
            if "returns" not in tasks:
                tasks.append("returns")
            state["offer_sms"] = False
            state["pending_action"] = None
            shop_api.create_return_request(
                order_id,
                variant_id=state.get("pending_return_variant_id"),
                reason="customer_return",
                amount=float(state["pending_return_amount"]),
            )
            if out_lang == "ar":
                parts.append(
                    f"تَمام — سَجَّلْت الإرْجاع عَ طَلَب {order_id}. "
                    "رَجِّع القطعة مَع التَّوْصيل — المَتجَر أو الشَّحْن بْيِأكِّدوا الاِسْتِلام."
                )
            else:
                parts.append(
                    f"Okay — return noted on order {order_id}. "
                    "Hand the item to delivery. Shop/shipping will confirm receipt, then I can refund."
                )
        elif state.get("pending_clarify") == "which_color":
            parts.append("Which color would you like? For example: black, red, blue, or green.")
        else:
            if out_lang == "ar":
                parts.append("تمام. شو بتحب أعمل بعدين؟")
            else:
                parts.append("Got it. What would you like me to do next?")
    substantive = {"vision", "orders", "returns", "address", "cart", "knowledge", "human", "cancel"}
    # Polite closing on call/chat — never "we don't carry thanks"
    if "thanks" in tasks and not media_ids:
        if out_lang == "ar":
            parts.append("عفوا! إذا حابب شي تاني، أحذية، طلب، أو إرجاع، قلّي.")
        else:
            parts.append("You're welcome! Anything else — shoes, an order, or a return — just say the word.")
        tasks = ["thanks"]

    only_help = (
        not declined_sms
        and (intent.is_greeting or "greeting" in tasks or "help" in tasks)
        and not (substantive & set(tasks))
    )
    if only_help:
        # Full intro ONLY on a true first greeting — never again mid-chat / unknown product
        already_greeted = bool(state.get("call_greeted") or state.get("intro_sent"))
        if intent.is_greeting and not already_greeted:
            parts.append(_help_text(channel, lang=out_lang, customer_name=(customer or {}).get("name")))
            state["intro_sent"] = True
            if channel == "voice":
                state["call_greeted"] = True
        elif channel == "voice" and already_greeted:
            if out_lang == "ar":
                parts.append("تْفَضَّل — قِلّي عَن الطَّلَب أو الإرْجاع وْبْقَدِّر ساعدِك.")
            else:
                parts.append("Go ahead — tell me about your order or return and I’ll help.")
            tasks = ["continue"]
        else:
            # Unknown / weak STT mid-session → short clarify with catalog hints
            parts.append(_short_clarify(out_lang))
            tasks = ["continue"]
            state["intro_sent"] = True

    # Mid return/refund: never dump "couldn't find that in this store" for short answers
    if (
        "vision" not in tasks
        and only_help
        and (
            state.get("pending_return_amount") is not None
            or state.get("pending_refund_amount") is not None
            or state.get("pending_action")
            in {
                "pick_return_line",
                "await_shipping_return",
                "confirm_return",
                "await_refund_amount",
                "await_refund_item",
            }
        )
    ):
        parts.clear()
        if "returns" not in tasks:
            tasks.append("returns")
        only_help = False

    # Vision
    if "vision" in tasks and not (
        # Protect active return/refund threads from accidental catalog not-found
        media_ids
        or state.get("pending_clarify") == "which_color"
        or intent.is_followup
        or not (
            state.get("pending_return_amount") is not None
            or state.get("pending_refund_amount") is not None
            or state.get("pending_action")
            in {
                "pick_return_line",
                "await_shipping_return",
                "confirm_return",
                "await_refund_amount",
                "await_refund_item",
            }
        )
    ):
        # Drop vision; continue returns instead
        tasks = [t for t in tasks if t != "vision"]
        if "returns" not in tasks:
            tasks.append("returns")
        if parts and any("couldn't find" in p.lower() or "don't carry" in p.lower() or "ما لقيت" in p for p in parts):
            parts.clear()

    # Photos alone must run vision even if the text classifier under-scored it
    if media_ids and "vision" not in tasks:
        tasks.append("vision")

    # Thanks / cart: don't also run catalog "we don't carry X"
    if ("thanks" in tasks or "cart" in tasks) and not media_ids:
        tasks = [t for t in tasks if t != "vision"]

    if "vision" in tasks:
        paths = _media_paths(media_ids)
        tracer.log("vision_media", {"media_ids": len(media_ids), "resolved_paths": len(paths)})
        vr = run_vision(routed_text, paths, channel, state, customer=customer, order_id=order_id)
        tracer.log(
            "vision_match",
            {
                "intent": vr.intent,
                "match_type": vr.match_type,
                "confidence": vr.confidence,
                "candidates": len(vr.candidates or []),
                "outbound": len(vr.outbound_images or []),
            },
        )
        if vr.text:
            parts.append(vr.text)
        outbound_images.extend(vr.outbound_images)
        if vr.candidates:
            state["last_candidates"] = [
                {k: c.get(k) for k in ("variant_id", "product_id", "name", "color", "price", "sku", "category", "stock_qty")}
                for c in vr.candidates
                if c
            ]
        if vr.style_suggestions:
            state["last_style_suggestions"] = [
                {k: c.get(k) for k in ("variant_id", "product_id", "name", "color", "price", "sku", "category", "stock_qty")}
                for c in vr.style_suggestions
                if c
            ]
        if vr.pending_clarify:
            state["pending_clarify"] = vr.pending_clarify
        else:
            state.pop("pending_clarify", None)
        if vr.intent == "DAMAGE_RETURN" and "returns" not in tasks:
            tasks.append("returns")

    fused_for_spoken: dict[str, Any] | None = None

    # Orders (skip when the turn is primarily a refund action)
    refund_action_turn = "returns" in tasks and bool(
        re.search(r"please (refund|give)|want a refund|refund my|money back for|give me my money", (text or "").lower())
    )
    if "orders" in tasks and "affirmation" not in tasks and not refund_action_turn and "cancel" not in tasks:
        cust_orders = shop_api.get_orders_for_customer(customer["id"]) if customer else []
        # Wrong explicit number for this account
        if customer and nin.order_ids and not order_id:
            if out_lang == "ar":
                parts.append(
                    f"ما لقيت الطلب {nin.order_ids[0]} على حسابك. "
                    f"طلباتك: {_format_order_choices(cust_orders, out_lang)}. أي طلب تقصد؟"
                )
            else:
                parts.append(
                    f"I don't see order {nin.order_ids[0]} on your account. "
                    f"Your orders: {_format_order_choices(cust_orders, out_lang)}. Which one do you mean?"
                )
            state["pending_action"] = "pick_order"
            state["pending_order_ids"] = [o["order_id"] for o in cust_orders]
        elif not customer and not order_id:
            # App should always send phone — this is a last-resort fallback only.
            if app_phone:
                if out_lang == "ar":
                    parts.append("ما لقيت حساب مرتبط بهالرقم بهالمتجر. تأكد من رقم الهاتف بالتطبيق، أو قِلّي رقم الطلب.")
                else:
                    parts.append(
                        "I couldn't find an account for this app phone on this store. "
                        "Check the phone selected in the app, or tell me your order number."
                    )
            else:
                if out_lang == "ar":
                    parts.append("اختَر رقم الهاتف بالتطبيق حتى أشوف طلباتك، أو قِلّي رقم الطلب.")
                else:
                    parts.append("Select your phone in the app so I can see your orders, or tell me your order number.")
        elif customer and not order_id and not cust_orders:
            if out_lang == "ar":
                parts.append("ما في طلبات على حسابك حالياً. بتحب تسأل عن منتج أو إرجاع؟")
            else:
                parts.append("I don't see any orders on your account yet. Want to ask about a product or a return?")
            state["pending_action"] = None
        elif customer and not order_id and len(cust_orders) > 1:
            # Known customer, multiple orders, vague ask → ask which (last / contents / number)
            choices = _format_order_choices(cust_orders, out_lang)
            if out_lang == "ar":
                parts.append(
                    f"عندك أكثر من طلب: {choices}. "
                    "قِلّي رقم الطلب، أو الأخير، أو شو فيه (مثلاً الكندرة)."
                )
            else:
                parts.append(
                    f"You have more than one order: {choices}. "
                    "Tell me the order number, say last order, or what's inside it (e.g. the sneakers)."
                )
            state["pending_action"] = "pick_order"
            state["pending_order_ids"] = [o["order_id"] for o in cust_orders]
            tasks = ["orders", "continue"]
        elif order_id:
            fused = shop_api.fused_order_record(order_id)
            if not fused:
                parts.append(f"I could not find order {order_id}.")
            elif customer and fused["customer_id"] != customer["id"]:
                parts.append("For privacy, I can only share orders linked to this phone number.")
            else:
                state["order_id"] = order_id
                if state.get("pending_action") == "pick_order":
                    state["pending_action"] = None
                state.pop("pending_order_ids", None)
                fused_for_spoken = fused
                parts.append(shop_api.format_order_summary(fused, language=out_lang))
                if nin.wants_sms_update or "sms" in nin.clean_text.lower():
                    phone_to = app_phone or nin.phone or (customer or {}).get("phone_e164")
                    if phone_to:
                        sms = shop_api.queue_sms(
                            phone_to,
                            f"Aura Shop: order {order_id} update — ETA {fused.get('eta')}.",
                            session_id=sess["session_id"],
                            order_id=order_id,
                        )
                        tracer.log("sms_queued", {"id": sms.get("id"), "to": phone_to, "order_id": order_id})
                        if out_lang == "ar":
                            parts.append("تَمام. سَجَّلْت إرْسال تَحْديث SMS.")
                        else:
                            parts.append("Done. I queued an SMS update.")
                        state["offer_sms"] = False
                        state["offer_sms_sent"] = True
                        state["pending_action"] = None
                elif (
                    not _is_order_info_ask(nin.clean_text or text or "")
                    and (fused.get("eta") or fused.get("shipping_status") in {"out_for_delivery", "shipped", "in_transit"})
                ):
                    if channel != "sms" and not state.get("offer_sms_sent"):
                        if out_lang == "ar":
                            parts.append("تبغى وصلك تحديث SMS؟")
                        else:
                            parts.append("Want an SMS update?")
                        state["offer_sms"] = True
                        state["pending_action"] = "sms_offer"
                # Share order lines with other specialists in this session
                state["last_order_lines"] = [
                    {
                        "variant_id": ln.get("variant_id"),
                        "product_name": ln.get("product_name"),
                        "unit_price": ln.get("unit_price"),
                        "qty": ln.get("qty"),
                    }
                    for ln in (fused.get("lines") or [])
                ]

    # Address
    if "address" in tasks:
        addr_order = order_id or state.get("order_id")
        # explicit order in text wins
        if nin.order_ids:
            addr_order = nin.order_ids[0]
        eligibility_ask = bool(
            re.search(r"\b(could i|can i|is it possible|am i able|ممكن|فيني|بقدر|أقدر)\b", nin.clean_text or "", re.I)
        ) and not re.search(r"(?:to|address(?:\s+is)?)\s+[^,]+\s*,\s*\w+", nin.clean_text or "", re.I)
        if eligibility_ask:
            grounded = _grounded_open_answer(
                nin.clean_text or text or "",
                customer=customer,
                order_id=addr_order,
                out_lang=out_lang,
            )
            if grounded:
                parts.append(grounded)
                tasks = [t for t in tasks if t != "knowledge"]
            elif not addr_order:
                parts.append("Which order should I update the address for?")
            else:
                fused = shop_api.fused_order_record(addr_order)
                decision = check_address_change((fused or {}).get("status") or "")
                if decision.allow:
                    parts.append("Yes — you can still change the address. Tell me: street, city, country.")
                else:
                    parts.append("I cannot change the address after the order has shipped. A colleague can check intercept options.")
                tasks = [t for t in tasks if t != "knowledge"]
        elif not addr_order:
            parts.append("Which order should I update the address for?")
        else:
            fused = shop_api.fused_order_record(addr_order)
            if not fused:
                parts.append(f"Order {addr_order} not found.")
            else:
                decision = check_address_change(fused["status"])
                tracer.log("rule_decision", {"address": decision.reason or "ok"})
                if not decision.allow:
                    parts.append("I cannot change the address after the order has shipped. A colleague can check intercept options.")
                else:
                    m = re.search(r"(?:to|address(?:\s+is)?)\s+(.+)$", nin.clean_text, re.I)
                    if m:
                        bits = [b.strip() for b in m.group(1).split(",")]
                        line1 = bits[0] if bits else "New address"
                        city = bits[1] if len(bits) > 1 else "Unknown"
                        country = bits[2] if len(bits) > 2 else "US"
                        # strip leading "order NNNN to"
                        line1 = re.sub(r"^order\s+\d+\s+", "", line1, flags=re.I)
                        line1 = re.sub(r"^for\s+order\s+\d+\s+", "", line1, flags=re.I)
                        res = shop_api.update_address(addr_order, line1, city, country)
                        parts.append("New address saved." if res.get("ok") else f"Could not update address: {res.get('error')}")
                    else:
                        parts.append("Tell me the new address as: street, city, country.")

    # Cancel order (before ship) — persists cancelled in DB
    # Policy/duration asks ("how long can I cancel?") stay on knowledge — do not cancel here.
    if "cancel" in tasks and _is_cancel_action_ask(nin.clean_text or text or ""):
        state["offer_sms"] = False
        if state.get("pending_action") == "sms_offer":
            state["pending_action"] = None
        oid = order_id or state.get("order_id")
        if not oid:
            if out_lang == "ar":
                parts.append("أَيّ طَلَب بَدَّك تِلْغيه؟ قُول رَقَم الطَّلَب.")
            else:
                parts.append("Which order should I cancel? Share the order number.")
        else:
            fused = shop_api.fused_order_record(oid)
            st = (fused or {}).get("status") or ""
            ship = (fused or {}).get("shipping_status")
            decision = check_cancel_order(st, ship)
            tracer.log("rule_decision", {"cancel": decision.reason or "ok", "order_id": oid})
            if not decision.allow:
                if out_lang == "ar":
                    parts.append(
                        f"ما فيني أَلْغي الطَّلَب {oid} هَلَّأ — صار بِالشَّحْن أو مْسَلَّم (حالة: {st}/{ship or '—'})."
                    )
                else:
                    parts.append(
                        f"I can't cancel order {oid} anymore — it's already shipping or completed "
                        f"(status: {st}/{ship or 'n/a'})."
                    )
            else:
                res = shop_api.cancel_order(oid)
                if res.get("ok"):
                    state["order_id"] = oid
                    if out_lang == "ar":
                        parts.append(
                            f"تَم. لَغَيْت الطَّلَب **{oid}** بِالقاعِدة — مَش رَح يِنْشَحِن."
                        )
                    else:
                        parts.append(
                            f"Done. Order **{oid}** is **cancelled** in our system — it will not ship."
                        )
                else:
                    parts.append(f"Could not cancel order {oid}: {res.get('error')}.")

    # Returns / refunds
    if "returns" in tasks:
        low = nin.clean_text.lower()
        scores = intent.scores or {}
        # Past-tense receipt only — "can i return it" / فيني ارجعه must NOT hit this
        received_cue = float((intent.scores or {}).get("return_received") or 0) >= 2.0 or bool(
            re.search(
                r"\bi (already )?returned\b|\balready returned\b|\breturned it\b|"
                r"gave it (back )?to|delivery (took|picked|collected)|"
                r"رجّعته|رجعته|رجعتها|سلّمته|سلمته|اخدوه|أخذوه",
                low,
            )
        )
        if re.search(r"\b(can|could|want to|fini|fiyi|بدي|فيني)\b.{0,20}\breturn\b|فيني ارجع|بدي ارجع", low):
            received_cue = False
        is_refund_status = scores.get("refund_status", 0) >= scores.get("refund", 0) and scores.get("refund_status", 0) > 0
        # Order price/contents and policy windows are not refund-status
        status_cue = (
            not _is_policy_window_ask(low)
            and not _is_order_info_ask(low)
            and (
                is_refund_status
                or bool(
                    re.search(
                        r"how much.*(refund|money)|where.*(is|did).*refund|"
                        r"refund.*(status|amount|go through|processed)|did (the |my )?refund",
                        low,
                    )
                )
            )
        )
        action_cue = bool(
            re.search(
                r"please refund|want a refund|can you refund|refund my|give me my (money|refund)|"
                r"get my money|money back|ok give me|give me my|you should know|بدي الاسترجاع|بدي الاسْتِرْجاع",
                low,
            )
        ) or (scores.get("refund", 0) > scores.get("refund_status", 0) and "refund" in low and not status_cue)
        if state.get("pending_return_amount") is not None and re.search(
            r"you should know|that one|the sneaker|it back|refund|money|nafs|hayda|hayde",
            low,
        ):
            action_cue = True
        if state.get("_force_refund_amount") is not None:
            action_cue = True

        return_cue = bool(
            re.search(
                r"\breturn\b|send (it|them|this)?\s*back|can i return|can'?t return|want to return|"
                r"رجّع|رجع|رجعه|ارجع|أرجعه?|ارجعه|مرتجع|إرجاع|ارجاع|arja3|arje3|raj3|"
                r"\b\d+\s*days?\b|بعد\s*\d+|يوم|return window|loyalty",
                low,
            )
        ) and not action_cue and not received_cue
        if (
            not return_cue
            and not action_cue
            and not status_cue
            and not received_cue
            and "returns" in tasks
            and (order_id or state.get("order_id"))
        ):
            return_cue = True

        if received_cue:
            # Customer claim does NOT write the DB — only shop/shipping confirmation does
            oid = order_id or state.get("order_id")
            if not oid:
                parts.append("Which order are you asking about? Share the order number.")
            else:
                eligible = shop_api.eligible_refund_for_order(oid)
                tracer.log(
                    "return_status_check",
                    {
                        "order_id": oid,
                        "eligible": eligible.get("ok"),
                        "error": eligible.get("error"),
                        "amount": eligible.get("amount"),
                    },
                )
                if eligible.get("ok"):
                    amt = eligible.get("amount")
                    state["pending_return_amount"] = amt
                    if out_lang == "ar":
                        parts.append(
                            f"المَتجَر/الشَّحْن أَكَّدوا إرْجاع الطَّلَب {oid}. "
                            f"فيني أَعْمَل الاسْتِرْجاع بِـ **${float(amt):.0f}** — قُول بَدِّي الاسْتِرْجاع."
                        )
                    else:
                        parts.append(
                            f"Shop/shipping already confirmed return on order {oid}. "
                            f"I can refund **${float(amt):.0f}** — say “give me my refund”."
                        )
                elif eligible.get("error") == "already_refunded":
                    parts.append(
                        eligible.get("message")
                        or f"Order {oid} was already refunded."
                    )
                else:
                    open_ret = eligible.get("open_return")
                    if out_lang == "ar":
                        parts.append(
                            f"لَسّا ما وَصَل تَأكيد مِن المَتجَر أو الشَّحْن عَ إرْجاع الطَّلَب {oid}. "
                            "رَجِّع القطعة مَع التَّوْصيل — مِن بعد التَّأكيد بْقَدِّر أَفْتَح الاسْتِرْجاع."
                            + (" (في إرْجاع مَفْتوح بِانْتِظار التَّأكيد.)" if open_ret else "")
                        )
                    else:
                        parts.append(
                            f"I can't mark that myself — the **shop or shipping system** confirms receipt. "
                            f"Return for order {oid} is still waiting on their confirmation"
                            + (", then I can refund." if open_ret else ". Open a return first if you haven't.")
                        )
        elif status_cue and not action_cue:
            pending_amt = state.get("pending_refund_amount")
            if order_id:
                refunds = shop_api.get_refunds(order_id)
                if refunds:
                    r = refunds[0]
                    if nin.amount is not None:
                        matched = [x for x in refunds if abs(float(x["amount"]) - nin.amount) < 0.01]
                        if matched:
                            r = matched[0]
                    parts.append(f"Your ${float(r['amount']):.0f} refund on order {order_id} is **{r['status']}**.")
                elif pending_amt is not None:
                    parts.append(
                        f"Your refund request for **${float(pending_amt):.0f}** on order {order_id} "
                        f"is with a colleague (over the auto-limit). They will confirm the amount."
                    )
                else:
                    parts.append("I do not see a refund yet on that order. Tell me an amount if you want to request one.")
            elif pending_amt is not None:
                parts.append(f"Your pending refund request is **${float(pending_amt):.0f}**, waiting on a colleague.")
            else:
                parts.append("Which order's refund should I check?")
        elif (
            action_cue
            or ("refund" in low or "money back" in low)
            or state.get("pending_action") in {"await_refund_amount", "await_refund_item"}
            or (
                state.get("pending_return_amount") is not None
                and (
                    nin.amount is not None
                    or re.search(
                        r"\$?\d+(?:\.\d{1,2})?\b|\b(sneaker|runner|tee|chino|blazer|tote|it|this|that|them)\b",
                        low,
                    )
                )
            )
        ):
            amount = _infer_refund_amount(nin, order_id, state, text or "")
            if amount is None:
                state["pending_action"] = "await_refund_amount"
                if out_lang == "ar":
                    parts.append("قدّيش بدي أرجعلك؟ قلّي المبلغ أو اسم القطعة من طلبك.")
                else:
                    parts.append("How much should I refund? Tell me a dollar amount or which item from your order.")
            else:
                if state.get("pending_action") in {"await_refund_amount", "await_refund_item"}:
                    state["pending_action"] = None
                decision = check_refund(amount)
                tracer.log("rule_decision", {"refund": decision.reason or "ok", "amount": amount})
                if decision.escalate:
                    state["pending_refund_amount"] = amount
                    existing = None
                    try:
                        from app.handoff.service import list_handoffs

                        for h in list_handoffs("open"):
                            if h.get("reason") == "refund_over_limit" and (
                                (h.get("payload") or {}).get("order_id") == order_id
                                or h.get("session_id") == sess["session_id"]
                            ):
                                existing = h
                                break
                    except Exception:
                        existing = None
                    if existing:
                        handoff = existing
                        state["ai_muted"] = True
                        state["human_pending"] = True
                        state["human_handoff_id"] = existing.get("id")
                        parts.append(
                            f"A colleague is already reviewing your **${amount:.0f}** refund request"
                            + (f" for order {order_id}." if order_id else ".")
                            + f" (Handoff #{existing.get('id')}) I'll step aside now."
                        )
                    else:
                        state["pending_refund_amount"] = amount
                        if order_id:
                            state["order_id"] = order_id
                        summary, payload = build_handoff_briefing(
                            session_id=sess["session_id"],
                            reason="refund_over_limit",
                            last_user_text=text or "",
                            phone=phone,
                            channel=channel,
                            customer=customer,
                            state=state,
                        )
                        payload["amount"] = amount
                        handoff = create_handoff(sess["session_id"], "refund_over_limit", summary, payload)
                        state["ai_muted"] = True
                        state["human_pending"] = True
                        state["human_handoff_id"] = handoff.get("id")
                        tracer.log("handoff_created", {"id": handoff.get("id"), "reason": "refund_over_limit", "amount": amount})
                        parts.append(
                            f"Refunds above the auto-limit need a colleague. "
                            f"I opened handoff #{handoff.get('id')} for **${amount:.0f}**"
                            + (f" on order {order_id}." if order_id else ".")
                            + " I shared the full case summary with them. I'll step aside — a human continues from here."
                        )
                elif order_id:
                    # Always process the shop-confirmed return amount (request_refund corrects mismatches)
                    res = shop_api.request_refund(order_id, amount, reason="customer_request")
                    if res.get("ok"):
                        paid = float(res.get("amount") or amount)
                        state.pop("pending_refund_amount", None)
                        state.pop("pending_return_amount", None)
                        state.pop("pending_return_name", None)
                        note = f"Done. Refund of ${paid:.0f} marked **{res['refund']['status']}**."
                        if res.get("corrected"):
                            note = f"Refunded the confirmed return amount **${paid:.0f}** ({res['refund']['status']})."
                        parts.append(note)
                    elif res.get("error") == "already_refunded":
                        if out_lang == "ar":
                            parts.append(res.get("message") or "هَالطَّلَب مْسْتَرْجَع قَبْل — ما فيني أَعِيد الاسْتِرْجاع.")
                        else:
                            parts.append(res.get("message") or "This order was already refunded — I can't refund it again.")
                    elif res.get("error") == "return_not_received":
                        if out_lang == "ar":
                            parts.append(
                                "الاِسْتِرْجاع بَعْد تَأكيد المَتجَر أو الشَّحْن إِنّو وَصَل الإرْجاع. "
                                "رَجِّع القطعة مَع التَّوْصيل وْنِسْتَنّى تَأكيدهُن."
                            )
                        else:
                            parts.append(
                                "Refund unlocks only after the **shop or shipping system** confirms "
                                "they received your return. Hand the item to delivery — I'll refund once they mark it."
                            )
                    elif res.get("error") == "refund_cap":
                        parts.append(res.get("message") or "Refund would exceed what remains on this order.")
                    else:
                        parts.append(res.get("message") or f"Could not refund: {res.get('error')}.")
                else:
                    parts.append("Which order should I refund?")
        elif return_cue:
            # Collaborate with order specialist: clear SMS offer, reuse shared order_id/lines
            state["offer_sms"] = False
            if state.get("pending_action") == "sms_offer":
                state["pending_action"] = None
            fused = shop_api.fused_order_record(order_id) if order_id else None
            line = _match_order_line(fused, text or nin.clean_text or "", state)
            policy_only = _is_policy_window_ask(low) or bool(
                re.search(
                    r"\d+\s*days?|بعد\s*\d+|return window|how many days|كم يوم|قديش.*يوم|policy|بعد أربعين",
                    low,
                )
            )
            return_action = bool(
                re.search(
                    r"want to return|i want to return|return (it|this|that|my|the)|"
                    r"return my order|can i return (it|this|my|the)?|"
                    r"بدي (ارجع|أرجع|رجّع)|ارجع(ه|ها|و)?|رجّع|أرجعه?|ارجع طلبي",
                    low,
                )
            ) and not policy_only
            if not line and fused and (fused.get("lines") or []):
                lines = fused["lines"]
                if len(lines) == 1:
                    line = lines[0]
                elif return_action or re.search(
                    r"\bit\b|ارجعه|أرجعه|arja3o|arje3o|return it|رجعه|طلبي|my order",
                    low,
                ):
                    # Shared session: after order status, resolve "return it/my order" without re-asking
                    line = lines[0]
                elif state.get("pending_action") == "pick_return_line":
                    line = _match_order_line(fused, text or "", state) or lines[0]
                elif state.get("pending_return_variant_id") or state.get("last_candidates"):
                    line = _match_order_line(fused, text or "", state)
            tier = (customer or {}).get("loyalty_tier", "standard")
            kb = rag.answer_from_knowledge(nin.clean_text or "return policy", loyalty_tier=tier)
            tracer.log("rag_hit", {"found": kb["found"], "passages": kb.get("passages")})
            if out_lang == "ar":
                policy_ar = (
                    "عَنا مُدّة إرْجاع ٣٠ يوْم، وْمَع الّويالْتي عنْدِك ٤٥ يوْم."
                    if "45" in (kb.get("answer") or "") or tier == "loyalty"
                    else "عَنا مُدّة إرْجاع ٣٠ يوْم لِلطَّلَبات العادِيّة."
                )
            else:
                policy_ar = kb["answer"]
            if policy_only and not return_action:
                parts.append(policy_ar if out_lang == "ar" else kb["answer"])
            elif line and order_id:
                amt = float(line.get("unit_price") or 0) * int(line.get("qty") or 1)
                state["pending_return_amount"] = amt
                state["pending_return_name"] = line.get("product_name")
                state["pending_return_variant_id"] = line.get("variant_id")
                state["offer_sms"] = False
                state["pending_action"] = "await_shipping_return"
                name = line.get("product_name") or "item"
                ret = shop_api.create_return_request(
                    order_id,
                    variant_id=line.get("variant_id"),
                    reason="customer_return",
                    amount=amt,
                )
                tracer.log("return_opened", {"order_id": order_id, "return": (ret.get("return") or {}).get("id")})
                if channel == "voice":
                    from app.output.spoken import spoken_return_opened

                    parts.append(spoken_return_opened(name, order_id, amt, out_lang))
                elif out_lang == "ar":
                    parts.append(
                        f"فَتَحْت طَلَب إرْجاع لـ **{name}** مِن طَلَب {order_id} (${amt:.0f}). {policy_ar} "
                        "رَجِّع القطعة مَع التَّوْصيل — الاِسْتِرْجاع بَعْد ما المَتجَر أو الشَّحْن يِأكِّدوا الاِسْتِلام."
                    )
                else:
                    parts.append(
                        f"I opened a return for **{name}** on order {order_id} (**${amt:.0f}**). {policy_ar} "
                        "Hand the item back with delivery — refund unlocks only after the "
                        "**shop or shipping system** confirms they received it."
                    )
            else:
                if out_lang == "ar":
                    parts.append(policy_ar)
                    if order_id and fused and (fused.get("lines") or []):
                        listing = "، ".join(
                            f"{ln.get('product_name')} (${float(ln.get('unit_price') or 0):.0f})"
                            for ln in fused["lines"]
                        )
                        parts.append(f"عَ الطَّلَب {order_id} عِنْدِي: {listing}. أَيّ قِطْعة بَدَّك تِرْجَعها؟")
                        state["pending_action"] = "pick_return_line"
                else:
                    parts.append(kb["answer"])
                    if order_id and fused and (fused.get("lines") or []):
                        listing = ", ".join(
                            f"{ln.get('product_name')} (${float(ln.get('unit_price') or 0):.0f})"
                            for ln in fused["lines"]
                        )
                        parts.append(f"On order {order_id} I see: {listing}. Which item are you returning?")
                        state["pending_action"] = "pick_return_line"
        else:
            tier = (customer or {}).get("loyalty_tier", "standard")
            kb = rag.answer_from_knowledge(nin.clean_text or "return policy", loyalty_tier=tier)
            tracer.log("rag_hit", {"found": kb["found"], "passages": kb.get("passages")})
            parts.append(kb["answer"])

    # Knowledge / open Q&A (could I, why, how many) — grounded RAG + live order context.
    # Runs even alongside other specialists so multi-question turns can merge answers.
    if "knowledge" in tasks:
        # Skip if returns already spoke a policy-only answer for a return-only ask
        already_policy = bool(parts) and "returns" in tasks and _is_policy_window_ask(
            nin.clean_text or text or ""
        ) and not re.search(r"\bcancel\b|الغي|إلغاء|الغاء", nin.clean_text or text or "", re.I)
        if not already_policy:
            grounded = _grounded_open_answer(
                nin.clean_text or text or "",
                customer=customer,
                order_id=order_id or state.get("order_id"),
                out_lang=out_lang,
            )
            if grounded:
                polished = _maybe_llm_paraphrase_grounded(
                    nin.clean_text or text or "",
                    grounded,
                    out_lang=out_lang,
                    channel=channel,
                )
                tracer.log("rag_hit", {"found": True, "grounded_open_qa": True})
                # Avoid duplicating the same policy sentence already added by returns
                if not any(polished.strip() == (p or "").strip() for p in parts):
                    parts.append(polished)
            else:
                tier = (customer or {}).get("loyalty_tier", "standard")
                kb = rag.answer_from_knowledge(nin.clean_text or text or "", loyalty_tier=tier)
                tracer.log("rag_hit", {"found": kb["found"], "topic": kb.get("topic")})
                ans = kb.get("answer") or ""
                if ans and not any(ans.strip() == (p or "").strip() for p in parts):
                    parts.append(ans)

    # Cart — supports multi-step asks (remove X and add/replace with Y)
    cart_payload: dict[str, Any] | None = None
    if "cart" in tasks:
        low = nin.clean_text.lower().replace("aurora", "aura")
        cust_id = customer["id"] if customer else None
        if "draft" in low or "checkout" in low:
            draft = shop_api.draft_order_from_cart(sess["session_id"])
            if draft.get("ok"):
                parts.append(
                    f"Draft order **{draft['draft_order_id']}** total ${draft['total']:.2f} "
                    f"with {len(draft['items'])} item(s). (Mock — not charged.)"
                )
            else:
                parts.append("Your cart is empty. Ask for photos or an outfit, then say “add it to cart”.")
            cart_payload = shop_api.cart_snapshot(sess["session_id"], cust_id)
        else:
            cart_actions = _parse_cart_actions(nin.clean_text or text or "")
            if cart_actions:
                last_removed_name = None
                did_change = False
                for act in cart_actions:
                    op = act.get("op")
                    q = act.get("query") or ""
                    if op == "remove":
                        cand = _resolve_variant_for_cart(q, state)
                        cart = shop_api.remove_from_cart(
                            sess["session_id"],
                            variant_id=(cand or {}).get("variant_id"),
                            name_query=_cart_query_from_text(q) or q or (cand or {}).get("name"),
                            customer_id=cust_id,
                        )
                        if cart.get("ok") and cart.get("removed"):
                            rm = cart["removed"]
                            last_removed_name = rm.get("name") or ""
                            parts.append(f"Removed **{rm.get('name')}** ({rm.get('color')}) from your cart.")
                            did_change = True
                        elif cart.get("error") == "empty_cart":
                            parts.append("Your cart is already empty.")
                        else:
                            parts.append(
                                "I couldn't find that item in your cart. Say “show my cart” to list what's there."
                            )
                    elif op == "add":
                        cand = _resolve_variant_for_cart(q, state, product_hint=last_removed_name)
                        if cand and cand.get("variant_id"):
                            cart = shop_api.add_to_cart(
                                sess["session_id"], cand["variant_id"], customer_id=cust_id
                            )
                            if cart.get("ok"):
                                parts.append(
                                    f"Added **{cand.get('name')}** ({cand.get('color')}) to your cart."
                                )
                                did_change = True
                                state["last_candidates"] = [
                                    {
                                        k: cand.get(k)
                                        for k in (
                                            "variant_id",
                                            "product_id",
                                            "name",
                                            "color",
                                            "price",
                                            "sku",
                                            "category",
                                            "stock_qty",
                                        )
                                    }
                                ]
                            else:
                                parts.append("Could not add to cart.")
                        else:
                            parts.append(
                                "Which product should I add? Name it (e.g. blue Aura Runner) or open a product first."
                            )
                snap = shop_api.cart_snapshot(sess["session_id"], cust_id)
                if did_change:
                    parts.append(_format_cart_line(snap))
                cart_payload = snap
            else:
                cart = shop_api.cart_snapshot(sess["session_id"], cust_id)
                if not cart["items"]:
                    parts.append("Your cart is empty.")
                else:
                    parts.append(_format_cart_line(cart))
                cart_payload = cart

    # Deduplicate near-identical parts
    cleaned: list[str] = []
    for p in parts:
        p = (p or "").strip()
        if p and p not in cleaned:
            cleaned.append(p)
    if not cleaned:
        if intent.is_greeting and not state.get("intro_sent"):
            cleaned.append(_help_text(channel, lang=out_lang, customer_name=(customer or {}).get("name")))
            state["intro_sent"] = True
            if channel == "voice":
                state["call_greeted"] = True
        else:
            cleaned.append(_short_clarify(out_lang))
            if "help" in tasks or "greeting" in tasks:
                tasks = ["continue"]
            state["intro_sent"] = True

    from app.i18n.replies import localize_reply, tts_locale, voice_filler, voice_listening_hint
    from app.output.spoken import facts_to_spoken
    from app.tenancy import get_shop

    shop_name = (get_shop() or {}).get("name") or get_settings().shop_name
    facts_blob = {
        "tasks": tasks,
        "facts": cleaned,
        "customer": {"name": (customer or {}).get("name"), "loyalty": (customer or {}).get("loyalty_tier")} if customer else None,
        "order_id": order_id,
        "fused_order": (
            {
                "order_id": fused_for_spoken.get("order_id"),
                "shipping_status": fused_for_spoken.get("shipping_status"),
                "status": fused_for_spoken.get("status"),
                "eta": fused_for_spoken.get("eta"),
                "total": fused_for_spoken.get("total"),
                "currency": fused_for_spoken.get("currency"),
                "lines": [
                    {
                        "product_name": ln.get("product_name"),
                        "unit_price": ln.get("unit_price"),
                        "qty": ln.get("qty"),
                        "color": ln.get("color"),
                    }
                    for ln in (fused_for_spoken.get("lines") or [])[:5]
                ],
            }
            if fused_for_spoken
            else None
        ),
        "images_being_sent": [
            {"name": i.get("color_hint") or i.get("angle"), "url": i.get("url")} for i in outbound_images[:4]
        ],
        "candidates": state.get("last_candidates"),
        "channel_hint": "spoken short sentences only" if channel == "voice" else channel,
    }
    rule_flags = {
        "handoff": bool(handoff),
        "handoff_reason": (handoff or {}).get("reason") if handoff else None,
        "channel": channel,
    }

    # Keep every specialist answer when the customer asked 2+ things
    multi_ask = len([t for t in tasks if t in substantive]) >= 2
    if multi_ask and cleaned:
        if out_lang == "ar":
            merged = " ".join(cleaned).strip()
        else:
            merged = " ".join(cleaned).strip()
    else:
        merged = " ".join(cleaned).strip()
    llm_meta = {"used": False, "provider": "none"}
    # LLM + formatters write Arabic script for both ar and arabizi modes
    rule_flags["reply_language"] = out_lang
    facts_blob["reply_language"] = out_lang
    facts_blob["input_mode"] = lang
    facts_blob["multi_ask"] = multi_ask

    # Call: deterministic short spoken reply (Arabic script for ar/arabizi)
    spoken_seed = None
    if channel == "voice":
        # Localize English tool facts before spoken templates (vision/cart/etc.)
        spoken_facts = cleaned
        if out_lang == "ar":
            spoken_facts = [localize_reply(p, "ar") for p in cleaned]
        spoken_seed = facts_to_spoken(
            spoken_facts,
            language=out_lang,
            tasks=tasks,
            customer=customer,
            fused_order=fused_for_spoken,
            shop_name=shop_name,
            user_text=nin.clean_text or text or "",
        )
        merged = spoken_seed

    try:
        from app.llm.client import get_llm

        llm = get_llm()
        # Prefer structured spoken templates for voice; also skip LLM when catalog
        # photo facts are already clear (LLM was appending "blackbluered" noise).
        catalog_photo_turn = "vision" in tasks and (bool(outbound_images) or bool(cleaned))
        # Structured tool answers are already clear — don't wait on Gemini to rewrite them
        has_tool_facts = bool(cleaned) and bool(
            {"vision", "orders", "returns", "cancel", "address", "cart", "knowledge", "human", "thanks"}
            & set(tasks)
        )
        voice_structured = channel == "voice" and (
            fused_for_spoken is not None
            or "returns" in tasks
            or "greeting" in tasks
            or "help" in tasks
            or "continue" in tasks
            or only_help
            or declined_sms
            or multi_ask
            or has_tool_facts
        )
        # Multi-ask / catalog / order / return: keep specialist text; LLM was the main latency
        skip_llm = (
            voice_structured
            or catalog_photo_turn
            or multi_ask
            or has_tool_facts
            or bool(outbound_images)
            or ("returns" in tasks and state.get("pending_return_amount") is not None)
        )
        if llm.available and not skip_llm:
            history = _recent_history(sess["session_id"])
            drafted = llm.draft_reply(
                channel=channel,
                user_text=text or "(photo message)",
                tool_facts=facts_blob,
                rule_flags=rule_flags,
                history=history,
                reply_language=out_lang,
            )
            if drafted and _reply_matches_language(drafted, out_lang, channel=channel):
                merged = drafted.strip()
                llm_meta = {"used": True, "provider": llm.provider()}
                tracer.log("model_call", {"provider": llm.provider(), "ok": True, "lang": out_lang})
            elif drafted:
                tracer.log("model_call", {"ok": False, "error": "lang_mismatch", "lang": out_lang})
                if channel == "voice" and spoken_seed:
                    merged = spoken_seed
    except Exception as e:
        tracer.log("model_call", {"ok": False, "error": str(e)[:120]})

    # Offline / LLM-skip: phrase-localize English fact templates into Arabic script
    if not llm_meta.get("used") and channel != "voice":
        merged = localize_reply(merged, out_lang)
    elif channel == "voice" and not spoken_seed:
        merged = facts_to_spoken(
            [localize_reply(merged, out_lang)],
            language=out_lang,
            tasks=tasks,
            customer=customer,
            fused_order=fused_for_spoken,
            shop_name=shop_name,
            user_text=nin.clean_text or text or "",
        )

    reply = format_for_channel(channel, merged, outbound_images, language=out_lang)
    if channel == "voice":
        reply["filler"] = voice_filler(out_lang)
        reply["listening_hint"] = voice_listening_hint(out_lang)
        from app.output.spoken import spoken_still_there, spoken_repeat

        reply["still_there"] = spoken_still_there(out_lang)
        reply["repeat_prompt"] = spoken_repeat(out_lang)
    # Keep mode label (arabizi vs ar) for UI/sticky; text itself is Arabic script
    reply["language"] = lang
    reply["tts_lang"] = tts_locale(out_lang)
    tracer.log("format", {"channel": channel, "images": len(reply.get("images") or []), "llm": llm_meta, "lang": lang, "out_lang": out_lang})
    tracer.log("egress", {"text": reply["text"][:240], "lang": lang, "out_lang": out_lang})

    _session_save_state(sess["session_id"], state, customer_id=customer["id"] if customer else None)
    _save_message(sess["session_id"], "user", text, media_ids, tracer.trace_id)
    _save_message(
        sess["session_id"],
        "assistant",
        reply["text"],
        [i.get("image_id") for i in reply.get("images") or []],
        tracer.trace_id,
        {**reply, "llm": llm_meta},
    )

    if cart_payload is None:
        try:
            cart_payload = shop_api.cart_snapshot(
                sess["session_id"], customer["id"] if customer else None
            )
        except Exception:
            cart_payload = None

    return {
        **reply,
        "session_id": sess["session_id"],
        "trace_id": tracer.trace_id,
        "version_id": tracer.version_id,
        "handoff": handoff,
        "tasks": tasks,
        "intent_scores": intent.scores,
        "llm": llm_meta,
        "language": lang,
        "tts_lang": tts_locale(out_lang),
        "cart": cart_payload,
        "state_preview": {
            k: state.get(k)
            for k in (
                "order_id",
                "offer_sms",
                "pending_action",
                "pending_clarify",
                "pending_return_amount",
                "pending_return_name",
                "last_candidates",
                "language",
                "pending_refund_amount",
            )
            if k in state or state.get(k) is not None
        },
    }


def _recent_history(session_id: str, limit: int = 8) -> list[dict[str, str]]:
    from app.db import get_db, rows_to_list

    with get_db() as conn:
        rows = rows_to_list(
            conn.execute(
                "SELECT role, text FROM messages WHERE session_id=? ORDER BY id DESC LIMIT ?",
                (session_id, limit),
            ).fetchall()
        )
    rows.reverse()
    return [{"role": r["role"], "text": r.get("text") or ""} for r in rows]
