"""Localize ShopBot replies for English · Arabic · Arabizi."""

from __future__ import annotations

import re

# Phrase-level replacements applied after English facts are built (offline fallback).
# Longer keys first when applying.


def _pairs(lang: str) -> list[tuple[str, str]]:
    if lang == "ar":
        return [
            ("Want an SMS update?", "تبغى وصلك تحديث SMS؟"),
            ("Want an SMS", "تبغى SMS"),
            ("Connecting you now with a colleague", "رح وصلك الآن مع زميل من الفريق"),
            ("I shared your conversation notes", "شاركت معه ملاحظات المحادثة"),
            ("I can check your order. Share the account phone or your order number.", "أقدر أتحقق من طلبك. أرسل رقم الهاتف أو رقم الطلب."),
            (
                "Select your phone in the app so I can see your orders, or tell me your order number.",
                "اختَر رقم الهاتف بالتطبيق حتى أشوف طلباتك، أو قِلّي رقم الطلب.",
            ),
            (
                "Tell me the order number, say last order, or what's inside it (e.g. the sneakers).",
                "قِلّي رقم الطلب، أو الأخير، أو شو فيه (مثلاً الكندرة).",
            ),
            (
                "You have more than one order:",
                "عندك أكثر من طلب:",
            ),
            (
                "I don't see any orders on your account yet. Want to ask about a product or a return?",
                "ما في طلبات على حسابك حالياً. بتحب تسأل عن منتج أو إرجاع؟",
            ),
            ("I could not find order", "ما قدرت ألاقي الطلب"),
            ("For privacy, I can only share orders linked to this phone number.", "للخصوصية، أقدر أشارك الطلبات المرتبطة بهذا الرقم فقط."),
            ("not handed to carrier yet", "لسا ما انشحن مع شركة التوصيل"),
            ("order system:", "نظام الطلبات:"),
            ("shipping system:", "نظام الشحن:"),
            ("via", "عبر"),
            ("tracking", "تتبع"),
            ("Items:", "المنتجات:"),
            ("Total", "المجموع"),
            ("ETA", "الوصول المتوقع"),
            ("Here are photos for", "هاي الصور لـ"),
            ("Yes — we have", "نعم — عنا"),
            ("Yes, we have", "نعم — عنا"),
            ("Colors in stock:", "الألوان المتوفرة:"),
            ("Colors:", "الألوان:"),
            ("I can send photos on WhatsApp.", "بقدر ابعت الصور على واتساب."),
            ("I can send photos on WhatsApp", "بقدر ابعت الصور على واتساب"),
            ("This model comes in:", "هذا الموديل متوفر بالألوان:"),
            ("Showing available colors.", "عم بعرض الألوان المتوفرة."),
            ("Which product should I show?", "أي منتج تريدني أعرضه؟"),
            ("Try a name like", "جرّب اسم مثل"),
            ("In stock", "متوفر"),
            ("Out of stock", "غير متوفر"),
            ("stock", "مخزون"),
            ("Yes — this looks like", "نعم — شكله"),
            ("We have this model", "عنا هذا الموديل"),
            ("Available colors:", "الألوان المتوفرة:"),
            ("Which color do you want?", "أي لون تريد؟"),
            ("Aura Runner Sneaker", "كندرة أورا رانر"),
            ("Pulse Court Sneaker", "كندرة بولس"),
            ("Aura Soft Tee", "تيشيرت أورا"),
            ("Aura Slim Chino", "بنطلون أورا"),
            ("Aura Night Blazer", "بليزر أورا"),
            ("Aura City Tote", "شنطة أورا"),
            ("You're welcome!", "عفواً!"),
            ("You're welcome", "عفواً"),
            ("I received your photo.", "وصلتني صورتك."),
            ("Do you want me to identify it, check if we sell it, show other colors, or help with a return?", "تبغى أعرفه، أتأكد إذا بنبيعه، أعرض ألوان ثانية، أو أساعدك بمرتجع؟"),
            ("Send a photo, ask for a product, or say where your order is.", "أرسل صورة، اسأل عن منتج، أو قل وين طلبك."),
            ("Done — I queued an SMS update.", "تم — سجّلت إرسال تحديث SMS."),
            ("Done. I queued an SMS update. Anything else?", "تم. سجّلت SMS. في شي ثاني؟"),
            ("Got it. What would you like me to do next?", "تمام. شو بتحب أعمل بعدين؟"),
            ("One moment, checking that for you.", "لحظة، عم أتحقق لك."),
            ("I'm listening — go ahead.", "عم اسمعك — تفضل."),
            ("Call connected", "الاتصال متصل"),
            ("Call ended", "انتهى الاتصال"),
            ("shipped", "تم الشحن"),
            ("out_for_delivery", "خرج للتوصيل"),
            ("in_transit", "في الطريق"),
            ("delivered", "تم التوصيل"),
            ("confirmed", "مؤكد"),
            ("processed", "تمت المعالجة"),
            ("black", "أسود"),
            ("red", "أحمر"),
            ("blue", "أزرق"),
            ("green", "أخضر"),
            ("navy", "كحلي"),
            ("white", "أبيض"),
        ]
    if lang == "arabizi":
        return [
            ("Want an SMS update?", "baddak SMS update?"),
            ("Want an SMS", "baddak SMS"),
            ("Connecting you now with a colleague", "rah wasselak hala2 ma3 zamil men el team"),
            ("I shared your conversation notes", "shareet ma3o notes el conversation"),
            ("I can check your order. Share the account phone or your order number.", "ba2der check talabak. eb3at ra2m el telephone aw ra2m el order."),
            ("I could not find order", "ma2dert la2i el order"),
            ("For privacy, I can only share orders linked to this phone number.", "lel privacy, bas ba2der share el orders linked la hayda el ra2m."),
            ("not handed to carrier yet", "lissa ma nshahan ma3 el carrier"),
            ("order system:", "order system:"),
            ("shipping system:", "shipping system:"),
            ("Items:", "items:"),
            ("Total", "total"),
            ("ETA", "ETA"),
            ("Here are photos for", "hayde el suwar la"),
            ("Yes — we have", "eh — 3anna"),
            ("Colors in stock:", "el alwan el mawjoode:"),
            ("This model comes in:", "hayda el model available bel alwan:"),
            ("Showing available colors.", "3am 3ard el alwan el available."),
            ("Which product should I show?", "ayya product baddak warjika?"),
            ("Try a name like", "jarreb esm metel"),
            ("In stock", "mawjoode"),
            ("Out of stock", "khalset"),
            ("stock", "stock"),
            ("Yes — this looks like", "eh — shaklo"),
            ("We have this model", "3anna hayda el model"),
            ("Available colors:", "el alwan el available:"),
            ("Which color do you want?", "ayya lawn baddak?"),
            ("I received your photo.", "wasetni sourtak."),
            ("Do you want me to identify it, check if we sell it, show other colors, or help with a return?", "baddak 3arfo, check eza menbee3o, warjik alwan tanye, aw return?"),
            ("Send a photo, ask for a product, or say where your order is.", "eb3at soura, es2al 3an product, aw 2olli wein talabak."),
            ("Done — I queued an SMS update.", "tmam — sajjalt SMS update."),
            ("Done. I queued an SMS update. Anything else?", "tmam. sajjalt SMS. fi shi tani?"),
            ("Got it. What would you like me to do next?", "tmam. shu baddak ba3den?"),
            ("One moment, checking that for you.", "lahza, 3am check."),
            ("I'm listening — go ahead.", "3am esma3ak — tfaddal."),
            ("shipped", "shipped"),
            ("out_for_delivery", "out for delivery"),
            ("in_transit", "in transit"),
            ("delivered", "delivered"),
            ("confirmed", "confirmed"),
        ]
    return []


def localize_reply(text: str, lang: str) -> str:
    """Best-effort phrase localization when LLM is offline / skipped."""
    if not text or lang in {"en", None, ""}:
        return text
    # Arabizi mode → Arabic-script agent replies
    if lang == "arabizi":
        lang = "ar"
    out = text
    for src, dst in sorted(_pairs(lang), key=lambda x: len(x[0]), reverse=True):
        out = out.replace(src, dst)
    # Soft help blurb for greetings
    if lang == "ar" and "I'm ShopBot" in out:
        out = re.sub(
            r"Hi ([^.—]+)[.—]\s*I'm ShopBot for ([^.]+)\..*",
            r"مرحبا \1. أنا ShopBot لمتجر \2. بقدر أساعدك بالطلبات، المرتجعات، الصور، والألوان.",
            out,
        )
    return out


def voice_filler(lang: str) -> str:
    # Short + prewarmed — same Layla voice as replies; long fillers cause late dual-voice
    if lang in {"ar", "arabizi"}:
        return "لحظة."
    return "One moment."


def voice_listening_hint(lang: str) -> str:
    if lang in {"ar", "arabizi"}:
        return "عم اسمعك، تفضل."
    return "I'm listening. Go ahead."


def tts_locale(lang: str) -> str:
    # Egyptian Salma (user-approved) for Arabic + Arabizi Call; US English otherwise
    if lang in {"ar", "arabizi"}:
        return "ar-EG"
    return "en-US"
