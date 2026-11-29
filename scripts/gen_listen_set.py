"""Regenerate the listen_* MP3 set from the live TTS pipeline."""

from __future__ import annotations

import asyncio
import os
from pathlib import Path

os.environ["SHOPBOT_TTS_LLM"] = "0"

from app.output.arabic_speech import prepare_fluent_arabic
from app.output.spoken import spoken_help, spoken_order, spoken_product, spoken_return_opened
from app.output.tts_audio import TTS_VERSION, synthesize_to_file

OUT = Path("data/tts_review")


async def main() -> None:
    print("TTS", TTS_VERSION)
    samples = {
        "greet": spoken_help("ar"),
        "order": spoken_order(
            {"order_id": "2", "shipping_status": "out_for_delivery", "eta": "2026-11-30"},
            "ar",
        ),
        "return": spoken_return_opened("Aura Runner Sneaker", "1002", 79, "ar"),
        "product": spoken_product(
            "Aura Runner Sneaker",
            "black ($79, stock 12), blue ($79)",
            "ar",
        ),
        "arabizi": "أهلين. وين طلبَك؟ بدّك إرجاع؟",
    }
    for key, text in samples.items():
        spoken = prepare_fluent_arabic(text, use_llm=False, for_neural=True)
        print(f"{key}: {spoken}")
        path = await synthesize_to_file(spoken, lang="ar")
        dest = OUT / f"listen_{key}.mp3"
        dest.write_bytes(path.read_bytes())
        voice_meta = path.with_suffix(".voice.txt")
        voice = voice_meta.read_text(encoding="utf-8") if voice_meta.exists() else "?"
        print(f"  {dest.stat().st_size} bytes  voice={voice}")


if __name__ == "__main__":
    asyncio.run(main())
