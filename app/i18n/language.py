"""English · Arabic · Arabizi detection and routing gloss."""

from __future__ import annotations

import re

# Phrase / token → English (routing + NLU). Longer phrases matched first.
ARABIZI_GLOSS: dict[str, str] = {
    # greetings / small talk
    "kifak": "hello",
    "keefak": "hello",
    "kifik": "hello",
    "keefik": "hello",
    "shlonak": "hello",
    "shlonik": "hello",
    "shu akhbarak": "hello",
    "shu akhbarik": "hello",
    "marhaba": "hello",
    "ahla": "hello",
    "ahlan": "hello",
    "salam": "hello",
    "salaam": "hello",
    "hi": "hello",
    "hello": "hello",
    # orders / shipping
    "wein talabi": "where is my order",
    "wen talabi": "where is my order",
    "wein talabe": "where is my order",
    "wen talabe": "where is my order",
    "wayn talabi": "where is my order",
    "wayn talabe": "where is my order",
    "wein el talab": "where is my order",
    "wen el talab": "where is my order",
    "wein el order": "where is my order",
    "wayn order": "where is my order",
    "wein orderi": "where is my order",
    "wayn orderi": "where is my order",
    "shu sar 3ala talabi": "where is my order",
    "ma wasal": "my order did not arrive",
    "ma wsal": "my order did not arrive",
    "ma wassel": "my order did not arrive",
    "lissa ma wasal": "my order still did not arrive",
    "talabi": "my order",
    "talabe": "my order",
    "talabak": "your order",
    "orderi": "my order",
    "el talab": "the order",
    "el order": "the order",
    # returns (spoken Levantine / Arabizi)
    "fini arja3o": "can i return it",
    "fini arje3o": "can i return it",
    "fiyi arja3o": "can i return it",
    "baddi arja3o": "i want to return it",
    "badi arja3o": "i want to return it",
    "baddi arje3": "i want to return it",
    "arja3o": "return it",
    "arje3o": "return it",
    "raj3o": "return it",
    "baddi return": "i want to return it",
    "fino return": "can i return it",
    "fini return": "can i return it",
    "iza fini arja3": "can i return it",
    "tracking": "tracking",
    "sh7n": "shipping",
    "shahn": "shipping",
    "tawsil": "delivery",
    "tawseel": "delivery",
    # have / want / show (Levantine spellings)
    "3ndak": "do you have",
    "3ndk": "do you have",
    "andak": "do you have",
    "andk": "do you have",
    "3indak": "do you have",
    "indak": "do you have",
    "3andak": "do you have",
    "3ndek": "do you have",
    "andek": "do you have",
    "3endak": "do you have",
    "3endk": "do you have",
    "fi 3ndak": "do you have",
    "fi 3ndk": "do you have",
    "fi 3ndkon": "do you have",
    "fi 3endkon": "do you have",
    "fikom": "do you have",
    "3ndkon": "do you have",
    "3endkon": "do you have",
    "btbee3o": "do you sell",
    "btbi3o": "do you sell",
    "badi": "I want",
    "beddi": "I want",
    "biddi": "I want",
    "bghit": "I want",
    "3ayez": "I want",
    "3ayza": "I want",
    "3awz": "I want",
    "a3tini": "give me",
    "atini": "give me",
    "warjini": "show me",
    "warjeeni": "show me",
    "fargini": "show me",
    "farjini": "show me",
    "farjeeni": "show me",
    "suwar": "photos",
    "sowar": "photos",
    "sora": "photo",
    "soura": "photo",
    # products — Levantine shoes = صباط / جزم / جزمة / كندرة
    "sobbat": "shoes",
    "sabbat": "shoes",
    "sababit": "shoes",
    "sbabit": "shoes",
    "sbat": "shoes",
    "sbatt": "shoes",
    "sobat": "shoes",
    "shooz": "shoes",
    "shoes": "shoes",
    "jazma": "shoes",
    "jazme": "shoes",
    "jazmen": "shoes",
    "jazmin": "shoes",
    "jzme": "shoes",
    "jizme": "shoes",
    "jizmen": "shoes",
    "jezm": "shoes",
    "jezme": "shoes",
    "jezmen": "shoes",
    # جزدان = wallet / small bag (NOT shoes — shoes are جزمة)
    "jzden": "wallet bag tote",
    "jzdan": "wallet bag tote",
    "jazden": "wallet bag tote",
    "jazdan": "wallet bag tote",
    "jizden": "wallet bag tote",
    "jizdan": "wallet bag tote",
    "jezdan": "wallet bag tote",
    "jezden": "wallet bag tote",
    "wallet": "wallet bag tote",
    "portefeuille": "wallet bag tote",
    "heza": "shoes",
    "hezaa": "shoes",
    "7eza": "shoes",
    "7ezaa": "shoes",
    "kundaara": "shoes",
    "kundara": "shoes",
    "kondara": "shoes",
    "kondora": "shoes",
    "kindara": "shoes",
    "kabbout": "coat jacket blazer",
    "kabboot": "coat jacket blazer",
    "kabot": "coat jacket blazer",
    "kabboutt": "coat jacket blazer",
    "kaboute": "coat jacket blazer",
    "coat": "coat jacket blazer",
    "jacket": "jacket blazer",
    "jaket": "jacket blazer",
    "jakit": "jacket blazer",
    "sneaker": "sneaker",
    "sneakers": "sneakers",
    "sniker": "sneaker",
    "snikers": "sneakers",
    "runner": "runner",
    "tee": "tee",
    "tshirt": "tee",
    "t-shirt": "tee",
    "blazer": "blazer",
    "chino": "chino",
    "tote": "tote",
    "jogger": "jogger",
    "pulse": "pulse",
    # colors
    "lawn": "color",
    "loon": "color",
    "alwan": "colors",
    "colors": "colors",
    "loon tani": "another color",
    "lawn tani": "another color",
    "lawn akhar": "another color",
    "ahmar": "red",
    "aswad": "black",
    "abyad": "white",
    "azra2": "blue",
    "azrak": "blue",
    "akhdar": "green",
    "beige": "beige",
    # returns / refund
    "refund": "refund",
    "istirja3": "refund",
    "istirjaa": "refund",
    "raj3": "return",
    "rjaa3": "return",
    "return": "return",
    "cancel": "cancel order",
    "cancel order": "cancel order",
    "alghi": "cancel order",
    "elghi": "cancel order",
    "baddi alghi": "cancel order",
    "rajja3to": "i returned it",
    "rajato": "i returned it",
    "flousi": "my money",
    "floosi": "my money",
    # help / human
    "musa3ada": "help",
    "musaada": "help",
    "help": "help",
    "insan": "human agent",
    "wa7ed": "human agent",
    "baddi wa7ed": "i want a human",
    "badi wa7ed": "i want a human",
    "baddi hada": "i want a human",
    "badi hada": "i want a human",
    "baddi insan": "i want a human",
    "7aki ma3 7ada": "speak to a person",
    "kelemi ma3 hada": "speak to a person",
    "kelemi agent": "speak to a person",
    # affirm / sms
    "eh": "yes",
    "ah": "yes",
    "aywa": "yes",
    "aiwa": "yes",
    "yalla": "yes",
    "sms": "sms",
    "message": "sms",
    "shu": "what",
    "shou": "what",
}

ARABIC_GLOSS: dict[str, str] = {
    "كيفك": "hello",
    "كيف حالك": "hello",
    "شلونك": "hello",
    "مرحبا": "hello",
    "أهلا": "hello",
    "السلام عليكم": "hello",
    "وين طلبي": "where is my order",
    "أين طلبي": "where is my order",
    "فين طلبي": "where is my order",
    "وين الأوردر": "where is my order",
    "طلبي": "my order",
    "الطلب": "the order",
    "ما وصل": "my order did not arrive",
    "لسا ما وصل": "my order still did not arrive",
    "تتبع": "tracking",
    "الشحن": "shipping",
    "توصيل": "delivery",
    "عندك": "do you have",
    "عندكم": "do you have",
    "في عندكم": "do you have",
    "بتبيعوا": "do you sell",
    "بدي": "I want",
    "أبي": "I want",
    "عايز": "I want",
    "عاوزة": "I want",
    "أعطيني": "give me",
    "ورجيني": "show me",
    "فرجيني": "show me",
    "صور": "photos",
    "صورة": "photo",
    "صباط": "shoes",
    "صبابيط": "shoes",
    "أحذية": "shoes",
    "احذية": "shoes",
    "جزمة": "shoes",
    "جزم": "shoes",
    "جزمين": "shoes",
    "جزدان": "wallet bag tote",
    "محفظة": "wallet bag tote",
    "حذاء": "shoes",
    "كندرة": "shoes",
    "سنيكرز": "sneakers",
    "كبوت": "coat jacket blazer",
    "كابا": "coat jacket blazer",
    "معطف": "coat jacket blazer",
    "جاكيت": "jacket blazer",
    "بليزر": "blazer",
    "لون": "color",
    "ألوان": "colors",
    "لون ثاني": "another color",
    "لون آخر": "another color",
    "أحمر": "red",
    "أسود": "black",
    "أبيض": "white",
    "أزرق": "blue",
    "أخضر": "green",
    "استرجاع": "refund",
    "استرداد": "refund",
    "مرتجع": "return",
    "إرجاع": "return",
    "ارجاع": "return",
    "ارجع": "return",
    "أرجعه": "return it",
    "ارجعه": "return it",
    "فيني ارجعه": "can i return it",
    "فيني أرجعه": "can i return it",
    "فيني ارجع": "can i return it",
    "بدي ارجعه": "i want to return it",
    "بدي أرجعه": "i want to return it",
    "بدي ارجع": "i want to return it",
    "ممكن ارجعه": "can i return it",
    "ممكن أرجعه": "can i return it",
    "فلوس": "money",
    "مساعدة": "help",
    "موظف": "human agent",
    "شخص": "human agent",
    "شخص حقيقي": "real person",
    "بدي موظف": "i want a human",
    "بدي حدا": "i want a human",
    "بدي احكي مع حدا": "speak to a person",
    "بدي أحكي مع حدا": "speak to a person",
    "احكي مع موظف": "speak to a person",
    "أريد التحدث مع موظف": "speak to a person",
    "إلغاء الطلب": "cancel order",
    "الغي الطلب": "cancel order",
    "بدي الغي الطلب": "cancel order",
    "رجّعته": "i returned it",
    "رجعته": "i returned it",
    "نعم": "yes",
    "أيوه": "yes",
    "أيوا": "yes",
    "شكرا": "thank you",
    "شكراً": "thank you",
}

# Fuzzy Arabizi product spellings → canonical English
ARABIZI_FUZZY_PRODUCTS: dict[str, str] = {
    "sobbat": "shoes",
    "sabbat": "shoes",
    "sababit": "shoes",
    "sbabit": "shoes",
    "sbat": "shoes",
    "sbatt": "shoes",
    "sobat": "shoes",
    "sbbat": "shoes",
    "sabate": "shoes",
    "jazma": "shoes",
    "jazme": "shoes",
    "jazmen": "shoes",
    "jazmin": "shoes",
    "jzme": "shoes",
    "jizme": "shoes",
    "jizmen": "shoes",
    "jezm": "shoes",
    "jezme": "shoes",
    "jezmen": "shoes",
    "jzden": "tote",
    "jzdan": "tote",
    "jazden": "tote",
    "jazdan": "tote",
    "jizden": "tote",
    "jizdan": "tote",
    "jezdan": "tote",
    "jezden": "tote",
    "wallet": "tote",
    "heza": "shoes",
    "hezaa": "shoes",
    "7eza": "shoes",
    "7ezaa": "shoes",
    "kundara": "shoes",
    "kundaara": "shoes",
    "kondara": "shoes",
    "kondora": "shoes",
    "kindara": "shoes",
    "shooz": "shoes",
    "sniker": "sneaker",
    "snikers": "sneakers",
    "sneeker": "sneaker",
    "kabbout": "blazer",
    "kabboot": "blazer",
    "kabot": "blazer",
    "kabboutt": "blazer",
    "kaboute": "blazer",
    "jaket": "blazer",
    "jakit": "blazer",
    "jacket": "blazer",
    "coat": "blazer",
}

SHOP_SIGNAL = (
    "order",
    "shoes",
    "shoe",
    "sneaker",
    "blazer",
    "jacket",
    "coat",
    "tee",
    "chino",
    "tote",
    "photo",
    "color",
    "refund",
    "return",
    "do you have",
    "show me",
    "where is",
    "cart",
    "hello",
)

# Markers for Arabizi detection — exclude plain English words shared with EN chat
_ENGLISH_FALSE_FRIENDS = {
    "hi",
    "hello",
    "help",
    "refund",
    "return",
    "cancel",
    "cancelled",
    "canceled",
    "cancel order",
    "sms",
    "message",
    "tracking",
    "colors",
    "color",
    "shoes",
    "shoe",
    "sneaker",
    "sneakers",
    "runner",
    "tee",
    "tshirt",
    "t-shirt",
    "blazer",
    "chino",
    "tote",
    "jogger",
    "pulse",
    "coat",
    "jacket",
    "order",
    "photo",
    "photos",
}
ARABIZI_MARKERS = tuple(
    sorted(
        (
            {
                *ARABIZI_GLOSS.keys(),
                "3ndak",
                "3indak",
                "andak",
                "kifak",
                "keefak",
                "shlonak",
                "sobbat",
                "sababit",
                "sbat",
                "jazma",
                "kundara",
                "kabbout",
                "kabboot",
                "wein",
                "wayn",
                "talabi",
                "badi",
                "beddi",
                "3ayez",
                "marhaba",
                "ahla",
                "aywa",
                "suwar",
                "lawn",
                "flousi",
                "warjini",
                "farjini",
            }
            - _ENGLISH_FALSE_FRIENDS
        ),
        key=len,
        reverse=True,
    )
)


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


def _fuzzy_product_token(tok: str) -> str | None:
    low = tok.lower()
    if low in ARABIZI_FUZZY_PRODUCTS:
        return ARABIZI_FUZZY_PRODUCTS[low]
    # جزدان / jzden = wallet (never shoes). جزمة / jazme = shoes.
    if re.search(r"(jz|jaz|jiz|jez).*(den|dan)$", low) and len(low) >= 5:
        return "tote"
    if re.fullmatch(r"(jaz|jiz|jez|jz)m[aeiou]?n?", low) or re.fullmatch(r"jazm[aeiou]?", low):
        return "shoes"
    if re.fullmatch(r"(7?ezaa?|hezaa?|kund?a?ra|konda?ra)", low):
        return "shoes"
    best = None
    best_d = 99
    for k, v in ARABIZI_FUZZY_PRODUCTS.items():
        d = _edit_distance(low, k)
        limit = 1 if len(low) <= 5 else 2
        if d < best_d and d <= limit:
            best_d = d
            best = v
    return best


def detect_language(text: str, *, preferred: str | None = None, sticky: str | None = None) -> str:
    """Return en | ar | arabizi."""
    raw = text or ""
    if re.search(r"[\u0600-\u06FF]", raw):
        return "ar"
    low = raw.lower().strip()
    # digit-letter Arabizi (3=ع, 7=ح, 2=ء, 5=خ, 6=ط, 8=ق, 9=ص)
    if re.search(r"(?:^|[^0-9])[a-z]*[2356789][a-z]+|[a-z]+[2356789][a-z]*(?:$|[^0-9])", low):
        return "arabizi"
    tokens = re.findall(r"[a-z0-9]+", low)
    if any(t in ARABIZI_MARKERS or t in ARABIZI_FUZZY_PRODUCTS for t in tokens):
        return "arabizi"
    for m in ARABIZI_MARKERS:
        if len(m) >= 4 and m in low:
            return "arabizi"
    for k in ARABIZI_GLOSS:
        if k in _ENGLISH_FALSE_FRIENDS:
            continue
        if len(k) >= 4 and k in low:
            return "arabizi"
    # Short affirmations / greetings keep sticky language
    if sticky in {"ar", "arabizi", "en"} and low in {
        "yes",
        "yeah",
        "yep",
        "ok",
        "okay",
        "eh",
        "ah",
        "aywa",
        "aiwa",
        "yalla",
        "kifak",
        "keefak",
        "نعم",
        "أيوه",
        "أيوا",
    }:
        return sticky
    if preferred in {"ar", "arabizi", "en"} and not raw.strip():
        return preferred
    return "en"


def _static_gloss_parts(text: str, lang: str) -> list[str]:
    raw = (text or "").strip()
    if not raw or lang not in {"ar", "arabizi"}:
        return []
    low = raw.lower()
    glosses: list[str] = []
    table = ARABIC_GLOSS if lang == "ar" else ARABIZI_GLOSS
    for key in sorted(table.keys(), key=len, reverse=True):
        if lang == "ar":
            if key in raw:
                glosses.append(table[key])
        elif key in low:
            glosses.append(table[key])
    if lang == "arabizi":
        for tok in re.findall(r"[a-z0-9]+", low):
            fuzzy = _fuzzy_product_token(tok)
            if fuzzy:
                glosses.append(fuzzy)
            if tok in {"3ndak", "andak", "3indak", "indak", "3andak", "3ndek", "andek"}:
                glosses.append("do you have")
    uniq: list[str] = []
    for g in glosses:
        for piece in str(g).split():
            if piece and piece not in uniq:
                uniq.append(piece)
        if " " in str(g) and g not in uniq:
            uniq.append(g)
    return uniq


def _has_shop_signal(parts: list[str]) -> bool:
    blob = " ".join(parts).lower()
    return any(s in blob for s in SHOP_SIGNAL)


def gloss_for_routing(text: str, lang: str, *, use_llm: bool = True) -> str:
    """
    Build English-augmented text for intent/vision routers.
    Static dictionary first; if weak, Gemini expands to full Arabizi/Arabic understanding.
    Reply language (arabizi) can differ from input script (Arabic speech on Call).
    """
    raw = (text or "").strip()
    if not raw:
        return raw
    # Gloss by input script first (spoken Arabic → Arabic table even if reply mode is Arabizi)
    input_lang = "ar" if re.search(r"[\u0600-\u06FF]", raw) else lang
    if input_lang not in {"ar", "arabizi"} and lang not in {"ar", "arabizi"}:
        return raw

    parts = _static_gloss_parts(raw, input_lang if input_lang in {"ar", "arabizi"} else lang)
    if lang == "arabizi" and input_lang == "ar":
        # already used Arabic table
        pass
    elif lang in {"ar", "arabizi"} and input_lang != lang:
        for p in _static_gloss_parts(raw, lang):
            if p not in parts:
                parts.append(p)

    if use_llm and not _has_shop_signal(parts):
        try:
            from app.llm.client import get_llm

            hit = get_llm().gloss_customer_message(raw, lang_hint=input_lang or lang)
            if hit:
                eng = hit.get("english") or ""
                words = hit.get("product_words") or []
                for e in [eng, *words]:
                    for piece in str(e).split():
                        if piece and piece not in parts:
                            parts.append(piece)
                    if e and str(e) not in parts:
                        parts.append(str(e))
        except Exception:
            pass

    if not parts and use_llm:
        try:
            from app.llm.client import get_llm

            hit = get_llm().gloss_customer_message(raw, lang_hint=input_lang or lang)
            if hit and hit.get("english"):
                words = " ".join(hit.get("product_words") or [])
                return f"{raw} ({hit['english']} {words})".strip()
        except Exception:
            pass
    if not parts:
        return raw
    return f"{raw} ({' '.join(parts)})"


def normalize_multilingual(
    text: str,
    *,
    preferred: str | None = None,
    sticky: str | None = None,
    force_lang: str | None = None,
) -> tuple[str, str, str]:
    """
    Returns (language, clean_display, glossed_for_nlu).
    """
    if force_lang in {"en", "ar", "arabizi"}:
        lang = force_lang
    else:
        lang = detect_language(text, preferred=preferred, sticky=sticky)
    clean = (text or "").strip()
    glossed = gloss_for_routing(clean, lang) if lang in {"ar", "arabizi"} else clean
    return lang, clean, glossed
