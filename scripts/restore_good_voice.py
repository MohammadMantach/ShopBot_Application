"""Restore and lock the human Layla Call voice; A/B + write golden samples."""

from __future__ import annotations

import asyncio
import base64
from pathlib import Path

import edge_tts

from app.api.routes import GreetingRequest, VoiceRequest, voice_greeting, voice_utterance
from app.output.arabic_speech import prepare_fluent_arabic, strip_tashkeel
from app.output.tts_audio import AR_RATE, AR_VOICE, TTS_VERSION, synthesize_to_file
from app.tenancy import set_shop_id

OUT = Path("data/tts_review")
OUT.mkdir(parents=True, exist_ok=True)

RETURN_LINE = (
    "فتحت إرجاع بليزر أورا ع الطلب خمسة خمسة واحد صفر واحد، "
    "بمبلغ مية وتسعة وأربعين دولار. رجّع القطعة مع التوصيل. "
    "وبعد ما يأكّد المحل، بفتح الاسترجاع."
)
GREET_LINE = "أهلين. أنا شوببوت. قلّي عن طلبَك، أو عن الإرجاع."


async def synth_raw(name: str, text: str, *, voice: str, rate: str, pitch: str = "+0Hz") -> Path:
    dest = OUT / f"restore_{name}.mp3"
    await edge_tts.Communicate(text, voice, rate=rate, pitch=pitch).save(str(dest))
    print(f"RAW {name:28} {dest.stat().st_size:6} {voice} {rate} | {text[:60]}")
    return dest


async def main() -> None:
    set_shop_id("aura")
    print("PIPELINE", TTS_VERSION, AR_VOICE, AR_RATE)

    # A/B styles on the exact return line the user liked
    bare = strip_tashkeel(RETURN_LINE)
    polished = prepare_fluent_arabic(RETURN_LINE, use_llm=False, for_neural=True)
    greet_polished = prepare_fluent_arabic(GREET_LINE, use_llm=False, for_neural=True)
    print("polished return:", polished)
    print("polished greet:", greet_polished)

    await synth_raw("return_bare_m6", bare, voice="ar-LB-LaylaNeural", rate="-6%")
    await synth_raw("return_bare_m0", bare, voice="ar-LB-LaylaNeural", rate="+0%")
    await synth_raw("return_sel_m6", polished, voice="ar-LB-LaylaNeural", rate="-6%")
    await synth_raw("return_sel_m8", polished, voice="ar-LB-LaylaNeural", rate="-8%")
    await synth_raw("greet_bare_m6", strip_tashkeel(GREET_LINE), voice="ar-LB-LaylaNeural", rate="-6%")
    await synth_raw("greet_sel_m6", greet_polished, voice="ar-LB-LaylaNeural", rate="-6%")
    await synth_raw("return_amany_bare", bare, voice="ar-SY-AmanyNeural", rate="-6%")
    await synth_raw("return_sana_bare", bare, voice="ar-JO-SanaNeural", rate="-6%")

    # Live API paths (must match)
    g = await voice_greeting(
        GreetingRequest(language_pref="arabizi", phone="+15551230002", shop_id="aura"),
        x_shop_id="aura",
    )
    u = await voice_utterance(
        VoiceRequest(
            transcript="hal fiyye rajj3o?",
            phone="+15551230002",
            session_id=None,
            stt_confidence=0.95,
            shop_id="aura",
            language_pref="arabizi",
        ),
        x_shop_id="aura",
    )
    for name, payload in (("api_greet", g), ("api_return", u)):
        b64 = payload.get("tts_audio_b64") or ""
        assert b64, f"missing audio for {name}"
        path = OUT / f"restore_{name}.mp3"
        path.write_bytes(base64.b64decode(b64))
        # Verify voice file from synthesize
        p = await synthesize_to_file(payload["tts"], lang="ar")
        voice = p.with_suffix(".voice.txt").read_text(encoding="utf-8")
        print(f"API {name}: voice={voice} bytes={path.stat().st_size} text={payload.get('tts')[:80]}")
        assert "Layla" in voice, f"{name} not Layla: {voice}"

    print("DONE")


if __name__ == "__main__":
    asyncio.run(main())
