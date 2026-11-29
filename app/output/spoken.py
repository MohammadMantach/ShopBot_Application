"""Short spoken replies for the Call channel — natural Levantine Arabic for TTS."""

from __future__ import annotations

import re
from typing import Any

from app.output.speech import clean_for_speech


def speech_lang(lang: str) -> str:
    if lang in {"ar", "arabizi"}:
        return "ar"
    return "en"


def _first_name(customer: dict[str, Any] | None) -> str:
    if not customer:
        return ""
    return (customer.get("name") or "").split()[0]


_NAME_AR = {
    "sara": "سارة",
    "omar": "عُمَر",
    "ahmad": "أحْمَد",
    "ahmed": "أحْمَد",
    "layla": "لَيْلى",
    "nour": "نور",
}


def spoken_help(lang: str, customer: dict[str, Any] | None = None, shop: str = "the shop") -> str:
    """Short Call greeting — keep brief for fast Arabic TTS."""
    name = _first_name(customer)
    if speech_lang(lang) == "ar":
        name_ar = _NAME_AR.get(name.lower(), "") if name else ""
        # Avoid bare Latin names in Arabic TTS (breaks Edge voice fluency)
        if name and not re.search(r"[\u0600-\u06FF]", name) and name.lower() not in _NAME_AR:
            name_ar = ""
        # Warm Lebanese + selective shadda (Layla-friendly)
        greet = f"أهلين {name_ar}. " if name_ar else "أهلين. "
        return greet + "أنا شوببوت. قلّي عن طلبَك، أو عن الإرجاع."
    greet = f"Hi {name}. " if name else "Hi. "
    return greet + "I'm ShopBot. Tell me about your order or return."


def _product_spoken_ar(name: str) -> str:
    n = (name or "القطعة").lower()
    if "sneaker" in n or "runner" in n:
        return "كندرة أورا رانر"
    if "tee" in n or "t-shirt" in n or "tshirt" in n:
        return "تيشيرت أورا"
    if "blazer" in n:
        return "بليزر أورا"
    if "chino" in n:
        return "بنطلون أورا"
    if "tote" in n:
        return "شنطة أورا"
    # Strip Latin leftovers for TTS
    cleaned = re.sub(r"[A-Za-z]+", " ", name or "القطعة")
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned or "القطعة"


def spoken_return_opened(name: str, order_id: str, amount: float, lang: str) -> str:
    if speech_lang(lang) == "ar":
        pname = _product_spoken_ar(name)
        from app.output.arabic_speech import _speak_digits

        oid = re.sub(r"\D", "", str(order_id or "")) or str(order_id or "")
        from app.output.arabic_speech import speak_amount

        oid_say = _speak_digits(oid) if oid.isdigit() else str(order_id)
        amt = speak_amount(int(amount))
        return (
            f"فتحت إرجاع {pname} ع الطلب {oid_say}، بمبلغ {amt} دولار. "
            "رجّع القطعة مع التوصيل. "
            "وبعد ما يأكّد المحل، بفتح الاسترجاع."
        )
    return (
        f"I opened a return for {name} on order {order_id} for ${amount:.0f}. "
        "Hand it to delivery — refund after shop or shipping confirms receipt."
    )


_SHIP_AR = {
    "out for delivery": "طالع للتوصيل هلّأ",
    "out_for_delivery": "طالع للتوصيل هلّأ",
    "in transit": "بالطريق",
    "in_transit": "بالطريق",
    "delivered": "تسلّم",
    "shipped": "انشحن",
    "confirmed": "مؤكّد",
    "processing": "عم يتحضّر",
    "pending": "لسا منتظر",
    "return pending": "بانتظار إرجاع القطعة",
    "return_pending": "بانتظار إرجاع القطعة",
    "return received": "وصل الإرجاع للمتجر",
    "return_received": "وصل الإرجاع للمتجر",
    "cancelled": "ملغي",
    "canceled": "ملغي",
    "packed": "مغلف وجاهز",
}

_SHIP_EN = {
    "out_for_delivery": "out for delivery",
    "in_transit": "in transit",
    "return_pending": "waiting on your return handoff",
    "return_received": "return received by the shop",
}


def _ship_label(ship: str, lang: str) -> str:
    raw = str(ship or "unknown").strip()
    key = raw.replace("_", " ").lower()
    key_us = raw.replace(" ", "_").lower()
    if speech_lang(lang) == "ar":
        return _SHIP_AR.get(key) or _SHIP_AR.get(key_us) or _SHIP_AR.get(raw.lower()) or "بالشحن"
    return _SHIP_EN.get(key_us) or key


def _eta_spoken_ar(eta: str) -> str:
    """Speak dates in Levantine words — never leave ISO dates for TTS."""
    from app.output.arabic_speech import _humanize_date, _speak_digits

    raw = str(eta or "").strip()
    m = re.match(r"(\d{4})-(\d{2})-(\d{2})", raw)
    if m:
        return _humanize_date(m.group(1), m.group(2), m.group(3))
    if raw.isdigit():
        return _speak_digits(raw)
    return raw


def _order_items_spoken(fused: dict[str, Any], lang: str, *, limit: int = 4) -> str:
    lines = fused.get("lines") or []
    bits: list[str] = []
    for ln in lines[:limit]:
        name = ln.get("product_name") or "item"
        price = float(ln.get("unit_price") or 0)
        color = (ln.get("color") or "").strip()
        if speech_lang(lang) == "ar":
            from app.output.arabic_speech import speak_amount

            pname = _product_spoken_ar(name) if re.search(r"[A-Za-z]", name) else name
            bit = pname
            if color:
                bit += f" {_COLOR_AR.get(color.lower(), color)}"
            if price:
                bit += f" بـ {speak_amount(int(price))} دولار"
            bits.append(bit)
        else:
            bit = name
            if color:
                bit += f" ({color})"
            if price:
                bit += f" ${price:.0f}"
            bits.append(bit)
    if speech_lang(lang) == "ar":
        return "، ".join(bits)
    return ", ".join(bits)


def spoken_order(
    fused: dict[str, Any],
    lang: str,
    *,
    focus: str | None = None,
) -> str:
    """
    Speak order facts. focus:
      - "price" / "total" → total (+ short items)
      - "contents" / "items" → items (+ total)
      - "status" / None → shipping/status (+ optional SMS)
      - "full" → status + total + items
    """
    oid = fused.get("order_id")
    order_status = str(fused.get("status") or "").lower()
    ship_status = fused.get("shipping_status")
    if ship_status and str(ship_status).lower().startswith("return"):
        ship_status = None
    eta = fused.get("eta")
    total = fused.get("total")
    pre_ship = not ship_status and order_status in {
        "confirmed",
        "processing",
        "pending",
        "placed",
        "packed",
    }
    focus_l = (focus or "").lower()
    want_price = focus_l in {"price", "total", "cost", "paid", "full"} or focus_l == "contents"
    want_items = focus_l in {"contents", "items", "full", "price", "total"}
    want_status = focus_l in {"status", "shipping", "full", ""} or focus is None

    if speech_lang(lang) == "ar":
        oid_ar = re.sub(r"\D", "", str(oid or "")) or str(oid or "")
        from app.output.arabic_speech import _speak_digits, speak_amount

        oid_say = _speak_digits(oid_ar) if oid_ar.isdigit() else str(oid)
        parts: list[str] = []
        if want_price and total is not None and focus_l in {"price", "total", "cost", "paid", "contents", "items", "full"}:
            parts.append(f"طلبَك رقم {oid_say} مجموعه {speak_amount(int(float(total)))} دولار.")
            items = _order_items_spoken(fused, lang)
            if items and want_items:
                parts.append(f"فيه: {items}.")
            return " ".join(parts)
        if want_status:
            if pre_ship:
                parts.append(
                    f"طلبَك رقم {oid_say} لسا بالمتجر — {_ship_label(order_status or 'confirmed', lang)}، "
                    "بس لسا ما انسلم لشركة الشحن، فما في تتبع شحن بعد."
                )
            else:
                ship_l = _ship_label(ship_status or order_status or "unknown", lang)
                msg = f"طلبَك رقم {oid_say}، {ship_l}."
                if eta:
                    msg += f" بيوصل تقريبا {_eta_spoken_ar(str(eta))}."
                parts.append(msg)
            if focus_l in {"full"} and total is not None:
                parts.append(f"المجموع {speak_amount(int(float(total)))} دولار.")
            if focus is None or focus_l in {"status", "shipping", ""}:
                parts.append("بدّك رسالة إس إم إس؟")
            return " ".join(parts)
        if total is not None:
            return f"طلبَك رقم {oid_say} مجموعه {speak_amount(int(float(total)))} دولار."
        return f"طلبَك رقم {oid_say}."

    parts_en: list[str] = []
    if want_price and total is not None and focus_l in {"price", "total", "cost", "paid", "contents", "items", "full"}:
        parts_en.append(f"Order {oid} total is ${float(total):.0f}.")
        items = _order_items_spoken(fused, lang)
        if items and want_items:
            parts_en.append(f"Items: {items}.")
        return " ".join(parts_en)
    if want_status:
        if pre_ship:
            parts_en.append(
                f"Order {oid} is confirmed at the shop — it is not with the carrier yet, "
                "so there is no live shipping scan."
            )
        else:
            ship_l = _ship_label(ship_status or order_status or "unknown", lang)
            msg = f"Order {oid} is {ship_l}."
            if eta:
                msg += f" ETA {eta}."
            parts_en.append(msg)
        if focus_l == "full" and total is not None:
            parts_en.append(f"Total ${float(total):.0f}.")
        if focus is None or focus_l in {"status", "shipping", ""}:
            parts_en.append("Want an SMS update?")
        return " ".join(parts_en)
    if total is not None:
        return f"Order {oid} total is ${float(total):.0f}."
    return f"Order {oid}."


def _detect_order_focus(blob: str) -> str | None:
    low = (blob or "").lower()
    if re.search(r"\b(refund|money back|استرجاع)\b", low):
        return None
    if re.search(
        r"how much|price|total|cost|paid|pay|amount|bill|قديش|كم دفعت|مجموع",
        low,
    ):
        if re.search(r"what (did|do) i (order|buy)|what('?s| is) in|items?|contents?|شو طلب|شو في", low):
            return "full"
        return "price"
    if re.search(
        r"what (did|do) i (order|buy)|what('?s| is) in|items?|contents?|order details|"
        r"tell me (about )?(my |the )?order|شو طلب|شو في",
        low,
    ):
        return "full" if re.search(r"tell me|details", low) else "contents"
    return None


def spoken_refund_status(amount: float, status: str, lang: str, order_id: str | None = None) -> str:
    status_l = str(status).replace("_", " ")
    status_map = {
        "processed": "صار معمول",
        "pending": "لسا منتظر",
        "approved": "مقبول",
        "rejected": "مرفوض",
    }
    status_ar = status_map.get(status_l.lower(), status_l)
    if speech_lang(lang) == "ar":
        from app.output.arabic_speech import _speak_digits, speak_amount

        amt = speak_amount(int(amount))
        base = f"الاسترجاع تبعك بمبلغ {amt} دولار، {status_ar}."
        if order_id:
            oid = re.sub(r"\D", "", str(order_id)) or str(order_id)
            oid_say = _speak_digits(oid) if oid.isdigit() else str(order_id)
            base += f" ع الطلب {oid_say}."
        return base
    base = f"Your ${amount:.0f} refund is {status_l}."
    if order_id:
        base += f" On order {order_id}."
    return base


def spoken_refund_pending(amount: float, lang: str, order_id: str | None = None) -> str:
    if speech_lang(lang) == "ar":
        from app.output.arabic_speech import _speak_digits, speak_amount

        amt = speak_amount(int(amount))
        base = f"طلب الاسترجاع بمبلغ {amt} دولار عند زميل للموافقة"
        if order_id:
            oid = re.sub(r"\D", "", str(order_id)) or str(order_id)
            oid_say = _speak_digits(oid) if oid.isdigit() else str(order_id)
            return base + f" ع الطلب {oid_say}."
        return base + "."
    return f"Your ${amount:.0f} refund request is with a colleague for approval" + (
        f" on order {order_id}." if order_id else "."
    )


def spoken_refund_handoff(amount: float, lang: str) -> str:
    if speech_lang(lang) == "ar":
        from app.output.arabic_speech import speak_amount

        amt = speak_amount(int(amount))
        return f"المبلغ {amt} دولار فوق الحد الأوتوماتيك. رح وصّلك هلّأ مع زميل من الفريق."
    return f"${amount:.0f} is over the auto limit. Connecting you with a colleague now."


_COLOR_AR = {
    "black": "أسود",
    "red": "أحمر",
    "blue": "أزرق",
    "green": "أخضر",
    "navy": "كحلي",
    "white": "أبيض",
    "beige": "بيج",
    "brown": "بني",
    "gray": "رمادي",
    "grey": "رمادي",
}


def _colors_spoken_ar(colors: str) -> str:
    """Turn 'black ($79, stock 12), blue ($79…)' into short Levantine color list."""
    bits: list[str] = []
    skip = {"stock", "مخزون", "المخزون", "in", "of"}
    for part in re.split(r"[,;]", colors or ""):
        p = part.strip()
        if not p:
            continue
        low = p.lower()
        # Skip pure stock fragments like "stock 12" / "مخزون 12"
        if re.match(r"^(stock|مخزون)\b", low) or re.match(r"^\d+\)$", low):
            continue
        label = None
        for en, ar in _COLOR_AR.items():
            if re.search(rf"\b{en}\b", low) or ar in p:
                label = ar
                break
        if not label:
            # already Arabic color word — first token if not junk
            tok = re.split(r"[\s(/$]", p)[0]
            if tok and tok.lower() not in skip and not tok.isdigit():
                label = tok
        if not label:
            continue
        price = re.search(r"\$(\d+)|بـ?\s*(\d+)\s*دولار", p)
        if price:
            amt = price.group(1) or price.group(2)
            from app.output.arabic_speech import speak_amount

            bits.append(f"{label} بـ {speak_amount(amt)} دولار")
        else:
            bits.append(label)
        if len(bits) >= 3:
            break
    return "، ".join(bits) if bits else "ألوان متعددة"


def spoken_product(name: str, colors: str, lang: str) -> str:
    if speech_lang(lang) == "ar":
        pname = _product_spoken_ar(name) if re.search(r"[A-Za-z]", name or "") else (name or "القطعة")
        cols = _colors_spoken_ar(colors)
        return f"عنّا {pname}. الألوان الموجودة: {cols}. فيني ابعتلك الصور ع واتساب."
    return f"We have {name}. Available colors: {colors}. I can send photos on WhatsApp."


def spoken_still_there(lang: str) -> str:
    if speech_lang(lang) == "ar":
        return "بعدَك معي؟"
    return "Are you still there?"


def spoken_repeat(lang: str) -> str:
    if speech_lang(lang) == "ar":
        return "ما سمعت مضبوط. عيد من فضلك بشويش."
    return "Sorry, I did not catch that. Please say it again."


def spoken_filler(lang: str) -> str:
    if speech_lang(lang) == "ar":
        return "لحظة."
    return "One moment."


def spoken_lang_switch(lang: str) -> str:
    if speech_lang(lang) == "ar":
        return "تمام. رح أحكي بالعربي."
    return "Okay. I'll speak English now."


def facts_to_spoken(
    facts: list[str],
    *,
    language: str,
    tasks: list[str] | None = None,
    customer: dict[str, Any] | None = None,
    fused_order: dict[str, Any] | None = None,
    shop_name: str = "the shop",
    user_text: str | None = None,
) -> str:
    lang = language if language in {"en", "ar", "arabizi"} else "en"
    speak = speech_lang(lang)
    tasks = tasks or []
    blob = " ".join(facts).lower()
    substantive = [t for t in tasks if t in {"orders", "returns", "address", "vision", "knowledge", "cart", "human"}]

    # Focus MUST come from what the user asked — not from "Total $…" inside tool facts
    order_focus = _detect_order_focus(user_text or "")

    # Multi-ask turns: speak every fact block (don't drop return after order, etc.)
    if len(substantive) > 1 and facts:
        chunks: list[str] = []
        if fused_order and "orders" in substantive:
            # One short order sentence — leave room for the other topic(s)
            order_line = spoken_order(fused_order, lang, focus=order_focus or "status")
            order_bits = re.split(r"(?<=[.!?؟])\s+", order_line)
            chunks.append(" ".join(order_bits[:2]).strip())
        for fact in facts:
            f = (fact or "").strip()
            if not f:
                continue
            # Skip duplicate order prose already covered by spoken_order
            if fused_order and "orders" in substantive and re.search(
                r"order\s+\d+|طَلَبَك|الطلب\s*\*?\*?\d+|total \$|مجموع", f, re.I
            ):
                continue
            # Skip leftover SMS upsell on multi-ask — answer the asked topics first
            if re.search(r"sms|إسْ?\s*إم\s*إس|رسالة", f, re.I) and "returns" in substantive:
                continue
            chunks.append(f)
        raw = clean_for_speech(" ".join(chunks), speak)
        parts = [p for p in re.split(r"(?<=[.!?؟])\s+", raw) if p.strip()]
        # Allow enough sentences for 2+ topics (was [:4] and dropped the return)
        return clean_for_speech(" ".join(parts[:6]).strip(), speak)

    if fused_order and ("orders" in tasks or "order" in blob or "talab" in blob or "طلب" in blob):
        return clean_for_speech(spoken_order(fused_order, lang, focus=order_focus), speak)

    # Return opened / eligibility — MUST beat refund heuristics (copy often says "refund unlocks")
    return_opened = bool(
        re.search(
            r"opened a return|فَتَحْت|فتحت طَلَب إرْجاع|فتحت إرْجاع|hand the item|رَجِّع القطعة|"
            r"return noted|سَجَّلْت الإرْجاع|awaiting.?return|which item are you returning|"
            r"أَيّ قِطْعة|shop or shipping",
            blob,
            re.I,
        )
    )
    if return_opened or (
        "returns" in tasks
        and re.search(r"return for|return policy|loyalty|مرتجع|إرْجاع|ارجع|can still be eligible", blob, re.I)
        and not re.search(r"refund of \$\d+|marked \*\*processed\*\*|already has a \$\d+ refund", blob, re.I)
    ):
        raw = clean_for_speech(" ".join(facts), speak)
        parts = [p for p in re.split(r"(?<=[.!?؟])\s+", raw) if p.strip()]
        # Prefer open-return lines (include the delivery instruction that follows)
        for i, p in enumerate(parts):
            if re.search(r"opened a return|فَتَحْت|فتحت|return noted|سَجَّلْت", p, re.I):
                chunk = " ".join(parts[i : i + 2]).strip()
                return clean_for_speech(chunk, speak)
        return clean_for_speech(" ".join(parts[:3]).strip(), speak)

    if re.search(r"refund of \$\d+|marked \*\*(processed|pending|approved)\*\*|already has a \$\d+ refund|الاسترجاع تَبَعك", blob, re.I) or (
        ("refund" in blob or "استرجاع" in blob)
        and re.search(r"\*\*(processed|pending|approved)\*\*|colleague|handoff", blob, re.I)
    ):
        if "colleague" in blob or "handoff" in blob or "زمیل" in blob or "زamil" in blob or "فوق" in blob:
            amt = None
            am = re.search(r"\$(\d+)", " ".join(facts))
            if am:
                amt = float(am.group(1))
            if amt is None:
                am = re.search(r"(\d+)\s*دولار", " ".join(facts))
                if am:
                    amt = float(am.group(1))
            if amt is not None:
                return clean_for_speech(spoken_refund_handoff(amt, lang), speak)
        am = re.search(r"\$(\d+)", " ".join(facts))
        st = re.search(r"\*\*([a-z_]+)\*\*", " ".join(facts), re.I) or re.search(
            r"status\s+\*\*?([a-z_]+)", blob
        )
        if am:
            status = (st.group(1) if st else "pending").replace("_", " ")
            return clean_for_speech(spoken_refund_status(float(am.group(1)), status, lang), speak)

    # Catalog / vision: never speak English "Yes — we have Aura Runner…" on Arabic Call
    if "vision" in tasks or re.search(
        r"yes\s*[—\-–]?\s*we have|colors?\s*(in stock|:)|i can send photos|عَنّا|عنا \*\*|don't carry",
        blob,
        re.I,
    ):
        joined = " ".join(facts)
        name_m = re.search(r"\*\*([^*]+)\*\*", joined) or re.search(
            r"we have\s+([A-Za-z][A-Za-z0-9 \-]+?)(?:\.|,|colors)", joined, re.I
        )
        colors_m = re.search(
            r"(?:colors?(?:\s+in\s+stock)?|الألوان[^:]*):\s*([^\n]+)", joined, re.I
        )
        name = (name_m.group(1).strip() if name_m else "") or "القطعة"
        colors = (colors_m.group(1).strip() if colors_m else "") or ""
        if speech_lang(lang) == "ar":
            return clean_for_speech(spoken_product(name, colors, lang), speak)
        return clean_for_speech(spoken_product(name, colors, lang), speak)

    # Cart
    if "cart" in tasks or re.search(r"\badded\b|\bremoved\b|\bcart:\b", blob):
        raw = clean_for_speech(" ".join(facts), speak)
        if speak == "ar" and not re.search(r"[\u0600-\u06FF]", raw):
            if re.search(r"\badded\b", blob):
                nm = re.search(r"added\s+\*?\*?([^*\n(]+)", " ".join(facts), re.I)
                return clean_for_speech(
                    f"ضفت {_product_spoken_ar(nm.group(1) if nm else 'القطعة')} عالسلة.",
                    speak,
                )
            if re.search(r"\bremoved\b", blob):
                return clean_for_speech("شلت القطعة من السلة.", speak)
            return clean_for_speech("هاي سلتك.", speak)
        return raw

    # Policy / open Q&A — speak the grounded answer, don't rewrite into greeting.
    if "knowledge" in tasks and facts:
        raw = clean_for_speech(" ".join(facts), speak)
        parts = [p for p in re.split(r"(?<=[.!?؟])\s+", raw) if p.strip()]
        short = " ".join(parts[:3]).strip()
        if speak == "ar" and short and not re.search(r"[\u0600-\u06FF]", short):
            from app.i18n.replies import localize_reply

            localized = localize_reply(short, "ar")
            if re.search(r"[\u0600-\u06FF]", localized):
                return clean_for_speech(localized, speak)
        return clean_for_speech(short, speak)

    # Order/status turns without a fused record still have real facts
    # ("I can check your order…"). Never rewrite those into the greeting.
    if "orders" in tasks and facts:
        raw = clean_for_speech(" ".join(facts), speak)
        parts = [p for p in re.split(r"(?<=[.!?؟])\s+", raw) if p.strip()]
        return clean_for_speech(" ".join(parts[:3]).strip(), speak)

    # Never re-speak the full «مرحبا Sara» intro mid-call. Only polish a true first greeting.
    # Mid-call help falls back to a short prompt ("تفضل…") — speak that, don't replace it.
    joined_facts = " ".join(facts).strip()
    plain = re.sub(r"[\u064B-\u065F]", "", joined_facts)
    # Identity intro only — do NOT match "I can check", "بقدر أساعدك", etc.
    looks_like_intro = bool(
        re.search(
            r"\bi'?m\s+shopbot\b|\bi\s+am\s+shopbot\b|أنا\s*شوب\s*بوت|انا\s*شوب\s*بوت|أنا\s*شوببوت|اهلين\.?\s*أنا\s*شوب",
            plain,
            re.I,
        )
    )
    # Specialist / continue turns must keep their facts (never collapse to greeting).
    if substantive or "continue" in tasks or "thanks" in tasks:
        raw = clean_for_speech(joined_facts or " ".join(facts), speak)
        parts = [p for p in re.split(r"(?<=[.!?؟])\s+", raw) if p.strip()]
        short = " ".join(parts[:3]).strip()
        if speak == "ar" and short and not re.search(r"[\u0600-\u06FF]", short):
            from app.i18n.replies import localize_reply

            localized = localize_reply(short, "ar")
            if re.search(r"[\u0600-\u06FF]", localized):
                return clean_for_speech(localized, speak)
        return clean_for_speech(short, speak)

    if "greeting" in tasks or "help" in tasks:
        if joined_facts and not looks_like_intro:
            return clean_for_speech(joined_facts, speak)
        return clean_for_speech(spoken_help(lang, customer, shop_name), speak)
    if len(facts) == 1 and looks_like_intro:
        return clean_for_speech(spoken_help(lang, customer, shop_name), speak)

    raw = clean_for_speech(" ".join(facts), speak)
    parts = re.split(r"(?<=[.!?؟])\s+", raw)
    short = " ".join(parts[:2]).strip()
    if speak == "ar" and not re.search(r"[\u0600-\u06FF]", short):
        # Force Arabic spoken line — never read English aloud on AR/Arabizi Call
        from app.i18n.replies import localize_reply

        localized = localize_reply(short, "ar")
        if re.search(r"[\u0600-\u06FF]", localized):
            return clean_for_speech(localized, speak)
        return clean_for_speech("تمام، قلي أكتر شو بدك — طلب، إرجاع، أو منتج.", speak)
    return clean_for_speech(short, speak)
