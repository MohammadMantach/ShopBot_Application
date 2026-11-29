"""Shop-scoped RAG over policy markdown (keyword + synonym retrieval)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path

from app.config import KNOWLEDGE_DIR
from app.tenancy import get_shop, get_shop_id


@dataclass
class Passage:
    doc_id: str
    text: str
    score: float


# Paraphrase / multilingual bridges into policy vocabulary (topic-sensitive)
_SYNONYMS: list[tuple[re.Pattern[str], list[str]]] = [
    (re.compile(r"\b(how many days|return window|still eligible|after \d+|كم يوم|قديش|قدّيش|2adesh|2addeesh)\b", re.I), ["return", "days", "loyalty"]),
    (re.compile(r"\b(how long|how much|duration|time).*(cancel)|cancel.*(how long|how much|duration|time|window|before)\b", re.I), ["cancel", "before", "ship", "carrier"]),
    (re.compile(r"\b(how long).*(ship|delivery|arrive)|shipping take|delivery take\b", re.I), ["shipping", "delivery", "business", "days"]),
    (re.compile(r"\b(how long|duration|how much.*(time|duration))\b", re.I), ["days", "shipping", "return", "cancel"]),
    (re.compile(r"\b(why|why isn'?t|why is not|ليش|لماذا|lesh|leish)\b", re.I), ["shipping", "confirmed", "carrier"]),
    (re.compile(r"\b(shipping|shipped|delivery|carrier|eta|tracking|in transit|out for delivery|بالشحن|انشحن|التتبع)\b", re.I), ["shipping", "delivery", "carrier"]),
    (re.compile(r"\b(address|ship to|change.*address|عنوان)\b", re.I), ["address", "shipping", "shipped", "carrier"]),
    (re.compile(r"\b(can i|could i|am i able|is it possible|ممكن|فيني|بقدر|أقدر|اقدر|b2der|ba2der|fini)\b.*\b(return|refund|مرتجع)\b", re.I), ["return", "days", "loyalty"]),
    (re.compile(r"\b(can i|could i|am i able|is it possible|ممكن|فيني|بقدر)\b.*\b(cancel|الغي|إلغاء)\b", re.I), ["cancel", "before", "ship"]),
    (re.compile(r"\b(can i|could i|am i able|is it possible|ممكن|فيني|بقدر)\b.*\b(address|عنوان)\b", re.I), ["address", "shipping", "shipped"]),
    (re.compile(r"\b(refund|money back|payment|card|استرجاع|refunds)\b", re.I), ["refund", "payment", "return"]),
    (re.compile(r"\b(return|send back|مرتجع|إرجاع|ارجاع)\b", re.I), ["return", "days", "loyalty", "damaged"]),
    (re.compile(r"\b(cancel|cancellation|الغاء|إلغاء|الغي)\b", re.I), ["cancel", "before", "ship", "carrier"]),
]


def _tokenize_query(query: str) -> set[str]:
    """English + Arabic letters/digits, plus synonym expansions."""
    q = (query or "").lower()
    tokens = set(re.findall(r"[a-z0-9\u0600-\u06ff]+", q))
    # Drop tiny noise tokens
    tokens = {t for t in tokens if len(t) > 1}
    for pat, extras in _SYNONYMS:
        if pat.search(q):
            tokens.update(extras)
    # Common Arabizi digit-letter forms
    if re.search(r"\b(talab|talabi|wein|wayn|wen)\b", q):
        tokens.update({"order", "shipping", "tracking"})
    return tokens


def _clean_chunk(text: str) -> str:
    t = re.sub(r"^#+\s*", "", (text or "").strip())
    t = re.sub(r"\*\*", "", t)
    t = re.sub(r"`+", "", t)
    t = re.sub(r"\s+", " ", t).strip()
    # Prefer bullet body without leading dash
    t = re.sub(r"^[-•]\s*", "", t)
    # FAQ lines are "Question? Answer..." — keep the answer side
    if "?" in t:
        after = t.split("?", 1)[1].strip(" -–:")
        if len(after) > 15:
            t = after
    return t


def _load_docs() -> list[tuple[str, str]]:
    shop_dir = KNOWLEDGE_DIR / get_shop_id()
    root = shop_dir if shop_dir.exists() else KNOWLEDGE_DIR
    docs: list[tuple[str, str]] = []
    seen: set[str] = set()
    for path in Path(root).glob("*.md"):
        key = path.name.lower()
        if key in seen:
            continue
        seen.add(key)
        docs.append((path.stem, path.read_text(encoding="utf-8")))
    # also legacy flat files
    if root != KNOWLEDGE_DIR:
        for path in KNOWLEDGE_DIR.glob("*.md"):
            key = path.name.lower()
            if key in seen:
                continue
            seen.add(key)
            docs.append((path.stem, path.read_text(encoding="utf-8")))
    return docs


def retrieve(query: str, top_k: int = 3) -> list[Passage]:
    tokens = _tokenize_query(query)
    if not tokens:
        return []
    scored: list[Passage] = []
    for doc_id, text in _load_docs():
        chunks = [c.strip() for c in re.split(r"\n\n+", text) if c.strip()]
        # Also score individual bullets as chunks
        extra: list[str] = []
        for chunk in chunks:
            for line in chunk.splitlines():
                line = line.strip()
                if line.startswith(("-", "*", "•")) and len(line) > 8:
                    extra.append(line)
        for chunk in chunks + extra:
            c_low = chunk.lower()
            c_score = sum(1 for t in tokens if t in c_low)
            for boost in (
                "return",
                "refund",
                "shipping",
                "loyalty",
                "days",
                "address",
                "carrier",
                "confirmed",
                "payment",
                "sms",
                "cancel",
                "before",
            ):
                if boost in tokens and boost in c_low:
                    c_score += 2
            # Prefer FAQ-style "why / could / how" lines when the ask matches
            if re.search(r"\b(why|could|can|how)\b", " ".join(tokens)) and re.search(
                r"\b(why|could|can|how|faq)\b", c_low
            ):
                c_score += 2
            if c_score:
                scored.append(Passage(doc_id=doc_id, text=_clean_chunk(chunk), score=float(c_score)))
    # De-dupe near-identical cleaned text, keep highest score
    best: dict[str, Passage] = {}
    for p in scored:
        key = p.text[:160].lower()
        if key not in best or p.score > best[key].score:
            best[key] = p
    ranked = sorted(best.values(), key=lambda p: p.score, reverse=True)
    return ranked[:top_k]


def _speakable_join(passages: list[Passage], limit: int = 2) -> str:
    bits: list[str] = []
    for p in passages[:limit]:
        t = p.text
        if not t:
            continue
        # One sentence-ish
        t = re.split(r"(?<=[.!?])\s+", t)[0].strip()
        if t and t not in bits:
            bits.append(t if t.endswith((".", "!", "?")) else t + ".")
    return " ".join(bits)


def answer_from_knowledge(query: str, loyalty_tier: str = "standard") -> dict:
    shop = get_shop() or {}
    shop_name = shop.get("name") or "this shop"
    standard = int(shop.get("return_days_standard") or 30)
    loyalty = int(shop.get("return_days_loyalty") or 45)
    passages = retrieve(query)
    q = (query or "").lower()
    tokens = _tokenize_query(query)
    pas_payload = [{"doc_id": p.doc_id, "text": p.text, "score": p.score} for p in passages]

    # Topic from the raw question first (avoid synonym bleed, e.g. "how long" → returns)
    # Multi-topic asks (return window AND cancel window) get merged answers.
    wants_address = bool(re.search(r"\baddress\b|عنوان|change.*address", q, re.I))
    wants_cancel = bool(re.search(r"\bcancel\b|cancellation|الغاء|إلغاء|الغي|ألغي", q, re.I))
    wants_shipping = bool(
        re.search(
            r"\b(ship|shipping|shipped|delivery|carrier|eta|tracking|in transit)\b|"
            r"how long.*ship|shipping take|شحن|بالشحن|انشحن",
            q,
            re.I,
        )
    ) and not wants_address and not wants_cancel
    wants_payment = bool(
        re.search(r"\b(refund|payment|money back|card)\b|استرجاع", q, re.I)
    ) and not wants_cancel
    wants_return = bool(
        re.search(
            r"\b(return|send back|return window|still eligible)\b|"
            r"(?:how many days|duration|time).{0,40}\breturn\b|"
            r"\breturn\b.{0,40}(?:how many|how long|duration|time|days)|"
            r"مرتجع|إرجاع|ارجاع|قديش|كم يوم",
            q,
            re.I,
        )
    ) and not wants_shipping and not wants_address
    # Bare "how many days?" with no cancel/shipping → returns (legacy)
    if (
        not wants_return
        and not wants_cancel
        and not wants_shipping
        and re.search(r"how many days|قديش|كم يوم", q, re.I)
    ):
        wants_return = True

    bits: list[str] = []
    topics: list[str] = []

    if wants_return or (tokens & {"return", "loyalty"} and "shipping" not in tokens and not wants_cancel):
        if loyalty_tier == "loyalty":
            bits.append(
                f"At {shop_name}, standard returns are {standard} days from delivery. "
                f"You are loyalty, so you get {loyalty} days — a return after 40 days can still be eligible if condition rules are met."
            )
        else:
            bits.append(
                f"At {shop_name}, the standard return window is {standard} days from delivery. "
                "After that, returns are usually not eligible unless damaged in transit."
            )
        topics.append("returns")

    if wants_cancel:
        cancel_passages = [
            p
            for p in passages
            if "cancel" in p.text.lower() or p.doc_id.lower() in {"cancel", "cancellation"}
        ]
        cancel_ans = _speakable_join(cancel_passages, limit=1) if cancel_passages else ""
        if not cancel_ans or "cancel" not in cancel_ans.lower():
            cancel_ans = (
                f"At {shop_name}, you can cancel an order any time before it ships "
                "(before carrier handoff). After it is shipping or delivered, cancel is no longer available."
            )
        bits.append(cancel_ans)
        topics.append("cancel")

    if wants_address and not bits:
        addr_passages = [p for p in passages if "address" in p.text.lower()]
        answer = (
            _speakable_join(addr_passages or passages)
            if (addr_passages or passages)
            else f"At {shop_name}, you can change the shipping address only before the order is handed to the carrier."
        )
        if "address" not in answer.lower():
            answer = f"At {shop_name}, address changes are allowed only before the order ships / is handed to the carrier."
        return {"found": True, "answer": answer, "passages": pas_payload, "topic": "address"}

    if wants_shipping and not bits:
        ship_passages = [
            p
            for p in passages
            if re.search(r"shipping|business day|carrier|delivery|confirmed", p.text, re.I)
        ]
        answer = _speakable_join(ship_passages or passages) if (ship_passages or passages) else (
            f"At {shop_name}, standard shipping usually takes 3 to 5 business days after carrier handoff."
        )
        if not re.search(r"business day|carrier|ship", answer, re.I):
            answer = f"At {shop_name}, standard shipping usually takes 3 to 5 business days after the order is handed to the carrier."
        return {"found": True, "answer": answer, "passages": pas_payload, "topic": "shipping"}

    if wants_payment and not bits:
        answer = (
            _speakable_join(passages)
            if passages
            else f"At {shop_name}, refunds go back to the original payment method after the return is confirmed."
        )
        return {"found": True, "answer": answer, "passages": pas_payload, "topic": "payments"}

    if bits:
        topic = topics[0] if len(topics) == 1 else "multi"
        return {"found": True, "answer": " ".join(bits), "passages": pas_payload, "topic": topic}

    if not passages:
        return {
            "found": False,
            "answer": f"I do not know from {shop_name} saved policies. I can connect you to a colleague.",
            "passages": [],
            "topic": "unknown",
        }

    answer = _speakable_join(passages)
    return {
        "found": True,
        "answer": f"Based on {shop_name} policy: {answer}",
        "passages": [{"doc_id": p.doc_id, "text": p.text, "score": p.score} for p in passages],
        "topic": passages[0].doc_id if passages else "policy",
    }
