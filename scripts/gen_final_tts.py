"""Generate final pipeline TTS samples for listening verification."""

from __future__ import annotations

import asyncio
import os
from pathlib import Path

# Deterministic first; then optional LLM
os.environ.setdefault("SHOPBOT_TTS_LLM", "0")

from app.output.arabic_speech import prepare_fluent_arabic
from app.output.spoken import spoken_help, spoken_order, spoken_return_opened
from app.output.tts_audio import synthesize_to_file

OUT = Path("data/tts_review")
OUT.mkdir(parents=True, exist_ok=True)


async def one(name: str, text: str, *, use_llm: bool = False) -> None:
    spoken = prepare_fluent_arabic(text, use_llm=use_llm, for_neural=True)
    print(f"{name}: {spoken}")
    path = await synthesize_to_file(spoken, lang="ar")
    dest = OUT / f"final_{name}.mp3"
    dest.write_bytes(path.read_bytes())
    print(f"  -> {dest} ({dest.stat().st_size})")


async def main() -> None:
    greet = spoken_help("ar")
    order = spoken_order(
        {
            "order_id": "2",
            "shipping_status": "out_for_delivery",
            "eta": "2026-11-30",
        },
        "ar",
    )
    ret = spoken_return_opened("Aura Runner Sneaker", "1002", 79.0, "ar")
    arabizi_src = "marhaba, win talabi? biddi return"
    # Call path already converts arabizi → Arabic text before TTS; simulate Levantine
    arabizi_ar = "أهلين. وين طلبَك؟ بدّك إرجاع؟"

    for label, text in [
        ("greet", greet),
        ("order", order),
        ("return", ret),
        ("arabizi", arabizi_ar),
    ]:
        await one(f"{label}_det", text, use_llm=False)

    # Also try LLM-polished greet/order if available
    os.environ["SHOPBOT_TTS_LLM"] = "1"
    await one("greet_llm", greet, use_llm=True)
    await one("order_llm", order, use_llm=True)
    print("DONE")


if __name__ == "__main__":
    asyncio.run(main())
