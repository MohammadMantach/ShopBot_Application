"""Inputs & fusion — normalize messy text, identity, entities (deck stage 1)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from app.i18n.language import detect_language, gloss_for_routing, normalize_multilingual
from app.tools import shop_api


@dataclass
class NormalizedInput:
    raw_text: str
    clean_text: str
    language: str = "en"
    phone: str | None = None
    customer: dict[str, Any] | None = None
    order_ids: list[str] = field(default_factory=list)
    amount: float | None = None
    color_mentions: list[str] = field(default_factory=list)
    wants_sms_update: bool = False
    media_ids: list[str] = field(default_factory=list)
    channel: str = "whatsapp"


# Back-compat aliases used by older imports/tests
def transliterate_arabizi(text: str) -> str:
    return gloss_for_routing(text, "arabizi")


def extract_order_ids(text: str) -> list[str]:
    return re.findall(r"\b\d{4,6}\b", text)


def extract_amount(text: str) -> float | None:
    m = re.search(r"\$?\s*(\d+(?:\.\d{1,2})?)\s*(dollars|usd)?", text.lower())
    if m:
        return float(m.group(1))
    words = {"two hundred fifty": 250, "hundred": 100, "forty": 40}
    low = text.lower()
    for w, val in words.items():
        if w in low:
            return float(val)
    return None


COLORS = ["black", "red", "green", "blue", "white", "navy", "beige", "gray", "grey"]

# Common customer typos / voice-ASR mishears → catalog vocabulary
TYPO_MAP = {
    "choes": "shoes",
    "choese": "shoes",
    "chose": "shoes",  # short ASR slip for shoes
    "shose": "shoes",
    "shoess": "shoes",
    "sheos": "shoes",
    "shues": "shoes",
    "shoos": "shoes",
    "shooz": "shoes",
    "shoez": "shoes",
    "shews": "shoes",
    "sneeker": "sneaker",
    "sneakeres": "sneakers",
    "runer": "runner",
    "runnr": "runner",
    "tshirt": "tee",
    "t-shirt": "tee",
    "blazer": "blazer",
    "chinno": "chino",
    "chinon": "chino",
    "totebag": "tote",
    "refundd": "refund",
    "oder": "order",
    "ordr": "order",
    "talabe": "talabi",
    "talabee": "talabi",
    "wen": "wein",
    "wayn": "wein",
}


def _edit_distance(a: str, b: str) -> int:
    if a == b:
        return 0
    if not a:
        return len(b)
    if not b:
        return len(a)
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


_STOPWORDS = {
    "the",
    "a",
    "an",
    "of",
    "to",
    "for",
    "and",
    "or",
    "my",
    "me",
    "is",
    "are",
    "was",
    "in",
    "on",
    "at",
    "it",
    "this",
    "that",
    "with",
    "from",
    "you",
    "do",
    "have",
    "has",
    "can",
    "please",
    "send",
    "photos",
    "photo",
    "show",
    "what",
    "where",
    "how",
    "much",
    "oak",
    "lounge",
    "chair",
    "lamp",
    "vase",
    "candle",
}


def correct_typos(text: str) -> str:
    """Fix common product/order typos so intent + vision see clean tokens."""
    out: list[str] = []
    vocab = (
        "shoes",
        "shoe",
        "sneaker",
        "sneakers",
        "runner",
        "tee",
        "chino",
        "blazer",
        "tote",
        "order",
        "refund",
        "return",
        "returned",
        "cancel",
        "cancelled",
        "canceled",
        "lookbook",
        "pulse",
        "jogger",
    )
    # Past/progressive forms must not fuzzy-collapse into stems (returned→return breaks NLU)
    _protected = {
        "returned",
        "returning",
        "cancelled",
        "canceled",
        "cancelling",
        "canceling",
        "shipping",
        "shipped",
        "delivered",
        "refunded",
        "refunding",
    }
    # Contextual ASR: "do you have choose/cheese?" → shoes (not every "choose")
    contextual = text.lower()
    shoe_ask = bool(re.search(r"\b(have|sell|any|got|want|need)\b", contextual))
    for tok in re.findall(r"\w+|\W+", text):
        low = tok.lower()
        if low in _STOPWORDS:
            out.append(tok)
            continue
        if low in _protected:
            out.append(tok)
            continue
        if shoe_ask and low in {"choose", "cheese", "choese", "choes"}:
            out.append("shoes")
            continue
        if low in TYPO_MAP:
            fixed = TYPO_MAP[low]
            out.append(fixed if tok.islower() else fixed.capitalize() if tok[0].isupper() else fixed)
            continue
        if tok.isalpha() and 4 <= len(tok) <= 12:
            best = None
            best_d = 99
            for v in vocab:
                d = _edit_distance(low, v)
                if d < best_d:
                    best_d = d
                    best = v
            # allow 1 edit for short words, 2 for longer — never rewrite stopwords
            limit = 1 if len(low) <= 5 else 2
            if best and 0 < best_d <= limit:
                out.append(best)
                continue
        out.append(tok)
    return "".join(out)


def extract_colors(text: str) -> list[str]:
    low = text.lower().replace("grey", "gray")
    return [c for c in COLORS if c in low and c != "grey"]


def normalize(
    text: str,
    *,
    phone: str | None = None,
    channel: str = "whatsapp",
    media_ids: list[str] | None = None,
    sticky_language: str | None = None,
    force_language: str | None = None,
) -> NormalizedInput:
    raw = text or ""
    customer = shop_api.lookup_customer_by_phone(phone) if phone else None
    preferred = (customer or {}).get("language_pref") if customer else None
    lang, _display, glossed = normalize_multilingual(
        raw, preferred=preferred, sticky=sticky_language, force_lang=force_language
    )
    # Typo-fix the English gloss side so "choes" still works inside mixed messages
    clean = correct_typos(glossed if lang in {"ar", "arabizi"} else raw.strip())
    if lang in {"ar", "arabizi"} and glossed != raw.strip():
        # Keep gloss annotations for routers
        clean = correct_typos(glossed)
    low = clean.lower()
    wants_sms = bool(re.search(r"\b(sms|text me|notify|message)\b", low)) or low.strip() in {
        "yes",
        "yes please",
        "yeah",
        "eh",
        "ah",
        "aywa",
        "aiwa",
        "yalla",
        "نعم",
        "أيوه",
        "أيوا",
    }
    return NormalizedInput(
        raw_text=raw,
        clean_text=clean,
        language=lang,
        phone=phone,
        customer=customer,
        order_ids=extract_order_ids(clean) or extract_order_ids(raw),
        amount=extract_amount(clean) or extract_amount(raw),
        color_mentions=extract_colors(clean) or extract_colors(raw),
        wants_sms_update=wants_sms,
        media_ids=media_ids or [],
        channel=channel,
    )
