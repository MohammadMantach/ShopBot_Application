"""Polish Arabic for natural Levantine (Lebanese) phone speech + selective تشكيل."""

from __future__ import annotations

import re

# Digits spoken naturally (phone-agent style) — selective marks only
_DIGITS = {
    "0": "صفر",
    "1": "واحد",
    "2": "اتنين",
    "3": "تلاتة",
    "4": "أربعة",
    "5": "خمسة",
    "6": "ستّة",
    "7": "سبعة",
    "8": "تمانية",
    "9": "تسعة",
}

# Formal / stiff MSA / Latin → warm Lebanese phone style (SELECTIVE tashkeel)
# Shadda + a few critical vowels only — dense MSA marks make Edge Layla robotic.
_LEVANTINE = [
    (r"\bمرحبا بيك\b", "أهلين"),
    (r"\bمرحبا\b", "أهلين"),
    (r"\bأهلا\b", "أهلين"),
    (r"\bأهلا وسهلا\b", "أهلين"),
    (r"\bSara\b", "سارة"),
    (r"\bOmar\b", "عمر"),
    (r"Aura Shop", "أورا شوب"),
    (r"Aura Runner Sneaker", "كندرة أورا رانر"),
    (r"Aura Soft Tee", "تيشيرت أورا"),
    (r"Aura Night Blazer", "بليزر أورا"),
    (r"Aura Slim Chino", "بنطلون أورا"),
    (r"Aura City Tote", "شنطة أورا"),
    (r"\bRunner Sneaker\b", "رانر"),
    (r"\bAura\b", "أورا"),
    (r"Nordic Home", "نورديك هوم"),
    (r"أنا ShopBot", "أنا شوببوت"),
    (r"أنا شوب بوت", "أنا شوببوت"),
    (r"أنا شوببوت", "أنا شوببوت"),
    (r"\bShopBot\b", "شوببوت"),
    (r"شوب بوت", "شوببوت"),
    (r"\breturn pending\b", "بانتظار الإرجاع"),
    (r"\breturn_pending\b", "بانتظار الإرجاع"),
    (r"\breturn received\b", "وصل الإرجاع"),
    (r"\bout for delivery\b", "طالع للتوصيل"),
    (r"\bout_for_delivery\b", "طالع للتوصيل"),
    (r"\bin transit\b", "بالطريق"),
    (r"\bin_transit\b", "بالطريق"),
    (r"\bالمتجر\b", "المحل"),
    (r"(?<![اأإال])لمتجر\b", "للمحل"),
    (r"أقدر أساعدك", "بقدر ساعدك"),
    (r"بقدر أساعدك", "بقدر ساعدك"),
    (r"أقدر أتحقق", "بقدر أتأكّد"),
    (r"قلي عن طلبك أو الإرجاع", "قلّي عن طلبَك، أو عن الإرجاع"),
    (r"قلي عن", "قلّي عن"),
    (r"قلّي عن", "قلّي عن"),
    (r"طلبك رقم", "طلبَك رقم"),
    (r"\bطلبك\b", "طلبَك"),
    (r"الإرجاع", "الإرجاع"),
    (r"الاسترجاع", "الاسترجاع"),
    (r"بالطلب أو المرتجع أو الاسترجاع", "بطلبَك، أو الإرجاع، أو الاسترجاع"),
    (r"للصور استخدم واتساب", "وللصور كمّل ع واتساب"),
    (r"للصور كمّل على واتساب", "وللصور كمّل ع واتساب"),
    (r"حالته خارج للتوصيل", "طالع للتوصيل هلّأ"),
    (r"خارج للتوصيل", "طالع للتوصيل"),
    (r"في الطريق", "بالطريق"),
    (r"تم التسليم", "تسلّم"),
    (r"تم الشحن", "انشحن"),
    (r"الوصول المتوقع", "بيوصل تقريبا يوم"),
    (r"بدوصل تقريبا", "بيوصل تقريبا"),
    (r"بْيوصل تَقْريبا", "بيوصل تقريبا"),
    (r"بدك رسالة SMS\؟?", "بدّك رسالة إس إم إس؟"),
    (r"بدك رسالة SMS", "بدّك رسالة إس إم إس"),
    (r"بدك رسالة إس إم إس", "بدّك رسالة إس إم إس"),
    (r"\bبدك\b", "بدّك"),
    (r"\bبدي\b", "بدّي"),
    (r"\bSMS\b", "إس إم إس"),
    (r"استرجاعك بمبلغ", "الاسترجاع تبعك بمبلغ"),
    (r"دولار حالته", "دولار، ووضعه"),
    (r"على الطلب", "ع الطلب"),
    (r"المبلغ (.+) فوق الحد التلقائي", r"المبلغ \1 فوق الحد الأوتوماتيك"),
    (r"رح وصلك مع زميل الآن", "رح وصّلك هلّأ مع زميل من الفريق"),
    (r"هل ما زلت معي\؟", "بعدَك معي؟"),
    (r"ما سمعت كويس\. عيد من فضلك\.", "ما سمعت مضبوط. عيد من فضلك."),
    (r"لحظة من فضلك\.", "لحظة من فضلك."),
    (r"لحظة، عم أتحقق لك\.", "لحظة، عم أتأكّد لك."),
    (r"تمام\. رح أحكي بالعربي\.", "تمام. رح أحكي بالعربي."),
    (r"عنا ", "عنّا "),
    (r"الألوان المتوفرة", "الألوان الموجودة"),
    (r"باختصار:", "باختصار،"),
    (r"تم\. سجّلت إرسال تحديث", "تمام، سجّلت تحديث"),
    (r"في شي تاني\؟", "في شي تاني؟"),
    (r"عم وصلك مع زميل الآن", "عم وصّلك هلّأ مع زميل"),
    (r"شاركت معه ملاحظات المحادثة", "وشاركت معه ملاحظات المحادثة"),
    (r"فتحت إرجاع", "فتحت إرجاع"),
    (r"رجّع القطعة", "رجّع القطعة"),
    (r"رجع القطعة", "رجّع القطعة"),
    (r"مع التوصيل", "مع التوصيل"),
    (r"بعد تأكيد المتجر", "وبعد ما يأكّد المتجر"),
    (r"بعد ما يأكد المتجر", "وبعد ما يأكّد المتجر"),
    (r"بعد ما يأكّد المحلّ", "وبعد ما يأكّد المتجر"),
    (r"بفتح الاسترجاع", "بفتح الاسترجاع"),
    (r"المتجر", "المتجر"),
    (r"\bهلأ\b", "هلّأ"),
    (r"\bهلق\b", "هلّأ"),
    (r"\bالآن\b", "هلّأ"),
    (r"\bالان\b", "هلّأ"),
]

# Selective تَشْكيل — shadda + critical vowels only (neural-friendly)
_TASHKEEL_WORDS: dict[str, str] = {
    "أهلا": "أهلين",
    "اهلا": "أهلين",
    "مرحبا": "أهلين",
    "قلي": "قلّي",
    "قللي": "قلّي",
    "طلبك": "طلبَك",
    "طلبي": "طلَبي",
    "بدك": "بدّك",
    "بدي": "بدّي",
    "هلأ": "هلّأ",
    "هلق": "هلّأ",
    "عنا": "عنّا",
    "ستّة": "ستّة",
    "سته": "ستّة",
    "رجّع": "رجّع",
    "رجع": "رجّع",
    "سجّلت": "سجّلت",
    "سجلت": "سجّلت",
    "تسلّم": "تسلّم",
    "تسلم": "تسلّم",
    "أتأكّد": "أتأكّد",
    "اتاكد": "أتأكّد",
    "يأكّد": "يأكّد",
    "ياكد": "يأكّد",
    "يأكد": "يأكّد",
    "يتأكّد": "يتأكّد",
    "يتاكد": "يتأكّد",
    "يتأكد": "يتأكّد",
    "بعد ما يأكد": "بعد ما يأكّد",
    "بعد ما يأكّد": "بعد ما يأكّد",
    "وصّلك": "وصّلك",
    "وصلك": "وصّلك",
    "كمّل": "كمّل",
    "كمل": "كمّل",
    "محّل": "محلّ",
    "محل": "محلّ",
    "لمحل": "لمحلّ",
    "شكرا": "شكرا",
    "تمام": "تمام",
    "لحظة": "لحظة",
    "شوب": "شوب",
    "بوت": "بوت",
}


def _speak_digits(num: str) -> str:
    """Spell IDs digit-by-digit (spaces only — Arabic commas make status sound like more digits)."""
    parts = [_DIGITS.get(ch, ch) for ch in num if ch.isdigit()]
    return " ".join(parts) if parts else str(num)


_ONES = {
    0: "",
    1: "واحد",
    2: "اتنين",
    3: "تلاتة",
    4: "أربعة",
    5: "خمسة",
    6: "ستّة",
    7: "سبعة",
    8: "تمانية",
    9: "تسعة",
}
_TEENS = {
    10: "عشرة",
    11: "حداعش",
    12: "طناعش",
    13: "تلتعش",
    14: "أربعتعش",
    15: "خمستعش",
    16: "ستعش",
    17: "سبعتعش",
    18: "تمنتعش",
    19: "تسعتعش",
}
_TENS = {
    20: "عشرين",
    30: "تلاتين",
    40: "أربعين",
    50: "خمسين",
    60: "ستين",
    70: "سبعين",
    80: "تمانين",
    90: "تسعين",
}


def speak_amount(num: int | str) -> str:
    """Natural Levantine amount words (money / small counts) — not digit-by-digit."""
    try:
        n = int(str(num).strip())
    except ValueError:
        return _speak_digits(str(num))
    if n < 0:
        return speak_amount(-n)
    if n < 10:
        return _ONES.get(n, _speak_digits(str(n))) or "صفر"
    if n < 20:
        return _TEENS[n]
    if n < 100:
        tens = (n // 10) * 10
        ones = n % 10
        if ones == 0:
            return _TENS[tens]
        # Lebanese: تسعة وسبعين
        return f"{_ONES[ones]} و{_TENS[tens]}"
    if n < 1000:
        hundreds = n // 100
        rest = n % 100
        if hundreds == 1:
            head = "مية"
        elif hundreds == 2:
            head = "ميتين"
        else:
            head = f"{_ONES[hundreds]} مية"
        if rest == 0:
            return head
        return f"{head} و{speak_amount(rest)}"
    # Large: fall back to digit groups
    return _speak_digits(str(n))


_MONTHS_AR = {
    "01": "كانون التاني",
    "02": "شباط",
    "03": "آذار",
    "04": "نيسان",
    "05": "أيّار",
    "06": "حزيران",
    "07": "تمّوز",
    "08": "آب",
    "09": "أيلول",
    "10": "تشرين الأوّل",
    "11": "تشرين التاني",
    "12": "كانون الأوّل",
}

_DAY_WORDS = {
    "01": "واحد",
    "02": "اتنين",
    "03": "تلاتة",
    "04": "أربعة",
    "05": "خمسة",
    "06": "ستّة",
    "07": "سبعة",
    "08": "تمانية",
    "09": "تسعة",
    "10": "عشرة",
    "11": "حداعش",
    "12": "طناعش",
    "13": "تلتعش",
    "14": "أربعتعش",
    "15": "خمستعش",
    "16": "ستعش",
    "17": "سبعتعش",
    "18": "تمنتعش",
    "19": "تسعتعش",
    "20": "عشرين",
    "21": "واحد وعشرين",
    "22": "اتنين وعشرين",
    "23": "تلاتة وعشرين",
    "24": "أربعة وعشرين",
    "25": "خمسة وعشرين",
    "26": "ستّة وعشرين",
    "27": "سبعة وعشرين",
    "28": "تمانية وعشرين",
    "29": "تسعة وعشرين",
    "30": "تلاتين",
    "31": "واحد وتلاتين",
}


def _humanize_date(y: str, m: str, d: str) -> str:
    day = _DAY_WORDS.get(d, _speak_digits(d))
    month = _MONTHS_AR.get(m, m)
    return f"يوم {day} من {month}"


def _day_word(num: str) -> str:
    key = num.zfill(2) if len(num) <= 2 else num
    if len(num) <= 2:
        return _DAY_WORDS.get(key, _speak_digits(num))
    return _speak_digits(num)


def _humanize_numbers(text: str) -> str:
    """Order IDs, dates, days, and money spoken naturally for Levantine TTS."""

    def order_id(m: re.Match[str]) -> str:
        return f"رقم {_speak_digits(m.group(1))}"

    def money(m: re.Match[str]) -> str:
        return f"{speak_amount(m.group(1))} دولار"

    text = re.sub(
        r"(\d{4})-(\d{2})-(\d{2})",
        lambda m: _humanize_date(m.group(1), m.group(2), m.group(3)),
        text,
    )
    # يوم 30 / يوم ٣٠ → يوم تلاتين
    text = re.sub(
        r"يوم\s+(\d{1,2})\b",
        lambda m: f"يوم {_day_word(m.group(1))}",
        text,
    )
    text = re.sub(r"رقم\s+(\d+)", order_id, text)
    text = re.sub(r"رَقْم\s+(\d+)", lambda m: f"رقم {_speak_digits(m.group(1))}", text)
    text = re.sub(r"\$(\d+)", money, text)
    text = re.sub(r"(\d+)\s*دولار", money, text)
    text = re.sub(r"بمبلغ\s+(\d+)", lambda m: f"بمبلغ {speak_amount(m.group(1))}", text)
    text = re.sub(r"بِمَبْلَغ\s+(\d+)", lambda m: f"بمبلغ {speak_amount(m.group(1))}", text)
    # Small standalone counts (stock/qty) as words; long IDs digit-wise
    text = re.sub(
        r"\b(\d{1,3})\b",
        lambda m: speak_amount(m.group(1)) if int(m.group(1)) <= 999 else _speak_digits(m.group(1)),
        text,
    )
    text = re.sub(r"\b(\d{4,})\b", lambda m: _speak_digits(m.group(1)), text)
    return text


def _strip_tashkeel(word: str) -> str:
    return re.sub(r"[\u064B-\u065F\u0670]", "", word)


def strip_tashkeel(text: str) -> str:
    """Remove all harakat."""
    return re.sub(r"[\u064B-\u065F\u0670]", "", text or "")


def apply_word_tashkeel(text: str) -> str:
    """Apply selective تَشْكيل on common Levantine words (shadda-first)."""

    def repl(m: re.Match[str]) -> str:
        w = m.group(0)
        bare = _strip_tashkeel(w)
        mapped = _TASHKEEL_WORDS.get(bare)
        if mapped:
            return mapped
        # Keep existing shadda / critical marks; drop dense leftover MSA if unknown
        if re.search(r"[\u064B-\u065F]", w):
            # Keep shadda always; keep at most one short vowel per word for neural
            if "\u0651" in w:  # shadda
                # strip tanween / redundant marks but keep shadda + its vowel
                return w
            # unknown dense marks → bare (safer for Layla)
            if len(re.findall(r"[\u064B-\u0650\u0652]", w)) >= 3:
                return bare
            return w
        return w

    return re.sub(r"[\u0600-\u06FF]+", repl, text)


def lighten_tashkeel(text: str) -> str:
    """
    Keep shadda + light selective vowels; strip dense MSA-style diacritics.
    Neural Layla sounds human with shadda (بدّك، هلّأ) but robotic with full tashkeel.
    """
    if not text:
        return text

    def repl(m: re.Match[str]) -> str:
        w = m.group(0)
        bare = _strip_tashkeel(w)
        mapped = _TASHKEEL_WORDS.get(bare)
        if mapped:
            return mapped
        marks = re.findall(r"[\u064B-\u065F\u0670]", w)
        if not marks:
            return w
        # Always preserve shadda (+ following vowel if present)
        if "\u0651" in w:
            # Rebuild: letters + shadda clusters only
            out = []
            i = 0
            chars = list(w)
            while i < len(chars):
                ch = chars[i]
                if "\u064B" <= ch <= "\u065F" or ch == "\u0670":
                    # skip non-shadda marks unless immediately after shadda handling
                    i += 1
                    continue
                out.append(ch)
                if i + 1 < len(chars) and chars[i + 1] == "\u0651":
                    out.append("\u0651")
                    i += 2
                    # keep one vowel after shadda if present
                    if i < len(chars) and "\u064B" <= chars[i] <= "\u0650":
                        out.append(chars[i])
                        i += 1
                    continue
                i += 1
            return "".join(out) or bare
        # Few marks OK (e.g. طلبَك); dense → strip
        if len(marks) >= 3:
            return bare
        return w

    return re.sub(r"[\u0600-\u06FF]+", repl, text)


def strip_latin_for_arabic_tts(text: str) -> str:
    """Remove leftover Latin (except allowed brand tokens already rewritten)."""
    out = re.sub(r"\b[A-Za-z]{2,}\b", " ", text)
    out = re.sub(r"\s{2,}", " ", out)
    return out.strip()


def _phone_pauses(text: str) -> str:
    """Insert natural Levantine pause commas for phone cadence."""
    out = text
    # Latin comma/dash → Arabic pause marks (Edge respects Arabic punctuation better)
    out = out.replace(",", "،")
    out = re.sub(r"\s*[—–·|]\s*", "، ", out)
    # Soft pause before choice "أو"
    out = re.sub(r"(?<!،)\s+أو\s+", "، أو ", out)
    out = re.sub(r"،\s*،+", "،", out)
    out = re.sub(r"\s{2,}", " ", out)
    return out.strip()


def to_levantine_phone(text: str) -> str:
    """Rewrite stiff Arabic into warm Lebanese phone speech + selective تشكيل."""
    if not text or not re.search(r"[\u0600-\u06FF]", text):
        return text
    # Start clean so old dense marks don't fight Levantine map
    out = strip_tashkeel(text)
    for pat, repl in _LEVANTINE:
        out = re.sub(pat, repl, out)
    out = _humanize_numbers(out)
    out = apply_word_tashkeel(out)
    out = lighten_tashkeel(out)
    out = strip_latin_for_arabic_tts(out)
    out = _phone_pauses(out)
    if out and out[-1] not in ".!?؟":
        out += "."
    return out


def polish_with_llm(text: str) -> str | None:
    """Ask Gemini for light Lebanese polish + selective tashkeel (no invented facts)."""
    try:
        from app.llm.client import get_llm

        llm = get_llm()
        if not llm.available:
            return None
        prompt = (
            "You fix Arabic for Microsoft Edge ar-LB-LaylaNeural phone TTS.\n"
            "Rewrite the SOURCE into natural Beirut Lebanese (not MSA).\n"
            "HARD RULES:\n"
            "1) Keep the SAME meaning and facts. Do NOT add greetings, apologies, or extra offers.\n"
            "2) Short phone sentences. Use ، for pauses.\n"
            "3) SELECTIVE tashkeel ONLY: shadda on بدّك هلّأ قلّي رجّع عنّا، and at most one short vowel "
            "on ambiguous words like طلبَك. NEVER dense-vowel every letter.\n"
            "4) Keep Levantine number words already present (اتنين، تلاتين). Never turn اتنين into طنين.\n"
            "5) Brands: شوببوت، أورا. Arabic script only.\n"
            "6) Output ONLY the spoken line.\n"
            f"SOURCE:\n{text}\n"
        )
        out = llm.chat(
            prompt,
            system="Lebanese phone-TTS editor. Preserve meaning. Light selective tashkeel only.",
            temperature=0.15,
        )
        if not out:
            return None
        out = out.strip().strip('"').strip()
        if not re.search(r"[\u0600-\u06FF]", out):
            return None
        # Reject if LLM invented long extra content (>1.6x source length in letters)
        src_letters = len(re.findall(r"[\u0600-\u06FF]", text))
        out_letters = len(re.findall(r"[\u0600-\u06FF]", out))
        if src_letters and out_letters > int(src_letters * 1.65) + 8:
            return None
        parts = re.split(r"(?<=[.!?؟])\s+", out)
        return lighten_tashkeel(" ".join(parts[:3]).strip())
    except Exception:
        return None


def prepare_fluent_arabic(text: str, *, use_llm: bool = False, for_neural: bool = True) -> str:
    """
    Full pipeline before TTS.
    for_neural=True: Levantine + selective shadda/vowels (human on Layla).
    for_neural=False: same base (legacy flag kept for callers).
    """
    base = to_levantine_phone(text)
    if use_llm:
        polished = polish_with_llm(base)
        if polished:
            base = to_levantine_phone(polished)
    # Always lighten — never feed dense MSA tashkeel to neural
    out = lighten_tashkeel(base) if for_neural else base
    out = apply_word_tashkeel(out)
    out = _phone_pauses(re.sub(r"\s{2,}", " ", out).strip())
    parts = re.split(r"(?<=[.!?؟])\s+", out)
    out = " ".join(p for p in parts[:3] if p.strip()).strip()
    if out and out[-1] not in ".!?؟":
        out += "."
    return out
