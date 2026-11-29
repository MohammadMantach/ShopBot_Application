"""Regression: Arabic / Arabizi Call replies + Salma neural TTS."""

from __future__ import annotations

import asyncio
import re
import sys

from app.api.routes import VoiceRequest, voice_utterance
from app.output.tts_audio import synthesize_to_file
from app.tenancy import set_shop_id


def main() -> int:
    set_shop_id("aura")
    cases = [
        ("ar", "وين طلبي", "ar"),
        ("ar", "عندك أحذية", "ar"),
        ("ar", "شكرا", "ar"),
        ("arabizi", "wein talabi", "arabizi"),
        ("arabizi", "3ndak sobbat", "arabizi"),
        ("arabizi", "ok thanks", "arabizi"),
        ("en", "where is my order", "en"),
    ]
    ok = 0
    total = 0
    for pref, transcript, expect_lang in cases:
        total += 1
        phone = "+15551230001" if pref != "arabizi" else "+15551230002"
        out = voice_utterance(
            VoiceRequest(
                transcript=transcript,
                phone=phone,
                session_id=None,
                stt_confidence=0.95,
                shop_id="aura",
                language_pref=pref,
            ),
            x_shop_id="aura",
        )
        text = out.get("tts") or out.get("text") or ""
        tts_lang = out.get("tts_lang")
        if expect_lang in {"ar", "arabizi"}:
            good = (
                bool(re.search(r"[\u0600-\u06FF]", text))
                and not re.search(r"\b(Yes|Colors|Available|We have)\b", text)
                and tts_lang == "ar-EG"
            )
        else:
            good = tts_lang == "en-US" and not re.search(r"[\u0600-\u06FF]", text)
        print(("OK" if good else "FAIL"), pref, repr(transcript), "->", text[:110], "|", out.get("language"), tts_lang)
        if good:
            ok += 1

    async def audios() -> tuple[int, int]:
        a_ok = a_total = 0
        for pref, transcript, expect_lang in cases:
            a_total += 1
            out = voice_utterance(
                VoiceRequest(
                    transcript=transcript,
                    phone="+15551231111",
                    session_id=None,
                    stt_confidence=0.95,
                    shop_id="aura",
                    language_pref=pref,
                ),
                x_shop_id="aura",
            )
            text = out.get("tts") or out.get("text") or ""
            p = await synthesize_to_file(text, lang="ar" if expect_lang != "en" else "en")
            vfile = p.with_suffix(".voice.txt")
            v = vfile.read_text(encoding="utf-8") if vfile.exists() else "?"
            want = "ar-EG" if expect_lang != "en" else "en-US"
            good = want in v and p.stat().st_size > 1500
            print(("OK" if good else "FAIL"), "audio", pref, transcript, v, p.stat().st_size)
            if good:
                a_ok += 1
        return a_ok, a_total

    a_ok, a_total = asyncio.run(audios())
    ok += a_ok
    total += a_total
    print(f"SCORE {ok}/{total}")
    return 0 if ok == total else 1


if __name__ == "__main__":
    sys.exit(main())
