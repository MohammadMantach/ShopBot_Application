"""Preview the ONE Layla voice used for the whole Arabic/Arabizi Call."""

from __future__ import annotations

import asyncio
from pathlib import Path

from app.output.arabic_speech import prepare_fluent_arabic
from app.output.tts_audio import TTS_VERSION, synthesize_to_file

OUT = Path("data/tts_review")
OUT.mkdir(parents=True, exist_ok=True)

LINES = {
    "1_greet": "أهلين. أنا شوببوت. قلّي عن طلبَك، أو عن الإرجاع.",
    "2_filler": "لحظة.",
    "3_order": (
        "طلبَك رقم اتنين، طالع للتوصيل هلّأ. "
        "بيوصل تقريبا يوم تلاتين من تشرين التاني. بدّك رسالة إس إم إس؟"
    ),
    "4_return": (
        "فتحت إرجاع كندرة أورا رانر ع الطلب واحد صفر صفر اتنين، بمبلغ تسعة وسبعين دولار. "
        "رجّع القطعة مع التوصيل. وبعد ما يأكّد المحل، بفتح الاسترجاع."
    ),
}


async def main() -> None:
    print("VOICE", TTS_VERSION, "ar-LB-LaylaNeural only")
    for key, text in LINES.items():
        spoken = prepare_fluent_arabic(text, use_llm=False, for_neural=True)
        path = await synthesize_to_file(spoken, lang="ar")
        dest = OUT / f"preview_{key}.mp3"
        dest.write_bytes(path.read_bytes())
        meta = path.with_suffix(".voice.txt")
        voice = meta.read_text(encoding="utf-8") if meta.exists() else "?"
        print(f"{key}: voice={voice} | {spoken}")
        print(f"  -> {dest} ({dest.stat().st_size})")


if __name__ == "__main__":
    asyncio.run(main())
