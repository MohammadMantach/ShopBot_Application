"""Channel formatters — SMS length, WhatsApp media, voice spoken style (deck stage 6)."""

from __future__ import annotations

import re
from typing import Any

from app.output.speech import clean_for_speech
from app.rules.policy import channel_image_budget


def _strip_md(text: str) -> str:
    text = re.sub(r"\*\*(.+?)\*\*", r"\1", text)
    text = re.sub(r"`([^`]+)`", r"\1", text)
    text = re.sub(r"[*`#]", "", text)
    return text


def format_for_channel(
    channel: str,
    text: str,
    images: list[dict[str, Any]] | None = None,
    *,
    language: str = "en",
) -> dict[str, Any]:
    images = images or []
    budget = channel_image_budget(channel)
    images = images[:budget]
    from app.i18n.replies import tts_locale, voice_filler

    if channel == "sms":
        body = _strip_md(text)
        if len(body) > 160:
            body = body[:157].rstrip() + "..."
        if images:
            if language == "ar":
                body += " (الصور على واتساب.)"
            elif language == "arabizi":
                body += " (el suwar 3ala WhatsApp.)"
            else:
                body += " (Photos available on WhatsApp.)"
        return {"text": body, "images": [], "channel": "sms", "tts": None, "language": language}

    if channel == "voice":
        # Arabizi mode on Call still speaks Arabic letters (not Latin English spelling)
        speak_as = "ar" if language in {"ar", "arabizi"} else language
        spoken = clean_for_speech(text, language=speak_as)
        if speak_as == "ar":
            spoken = re.sub(r"https?://\S+", "بقدر ابعتا على واتساب", spoken)
            # Never let English tool copy reach the Arabic neural voice
            if spoken.strip() and not re.search(r"[\u0600-\u06FF]", spoken):
                from app.i18n.replies import localize_reply

                spoken = localize_reply(spoken, "ar")
            if spoken.strip() and not re.search(r"[\u0600-\u06FF]", spoken):
                spoken = "تمام، قلّي أكتر شو بدّك — طلب، إرجاع، أو منتج."
            # Strip leftover Latin product noise so Layla stays fluent
            spoken = re.sub(r"\b(stock|SKU|USD)\b", " ", spoken, flags=re.I)
            spoken = re.sub(r"\$\d+", " ", spoken)
            spoken = re.sub(r"\s{2,}", " ", spoken).strip()
            # Selective Levantine polish (shadda + light vowels) for Layla
            from app.output.arabic_speech import prepare_fluent_arabic

            spoken = prepare_fluent_arabic(spoken, use_llm=False, for_neural=True)
            spoken = re.sub(r"\s{2,}", " ", spoken).strip()
        else:
            spoken = re.sub(r"https?://\S+", "I can send that on WhatsApp", spoken)
        spoken = clean_for_speech(spoken, language=speak_as)
        return {
            "text": spoken,
            "images": [],
            "channel": "voice",
            "tts": spoken,
            "tts_lang": tts_locale(language),  # ar + arabizi → ar-EG (Salma)
            "language": language,
            "filler": voice_filler(language),
        }

    # whatsapp / telegram
    return {
        "text": text,
        "images": images,
        "channel": channel,
        "tts": None,
        "language": language,
        "tts_lang": tts_locale(language),
    }
