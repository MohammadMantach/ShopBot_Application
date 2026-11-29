"""A/B quality set for Lebanese Call TTS — listen and pick winners."""

from __future__ import annotations

import asyncio
from pathlib import Path

import edge_tts

from app.llm.client import get_llm
from app.output.arabic_speech import prepare_fluent_arabic, strip_tashkeel

OUT = Path("data/tts_review")
OUT.mkdir(parents=True, exist_ok=True)

CASES = {
    "greet": "مرحبا. أنا شوب بوت. قلي عن طلبك أو الإرجاع.",
    "order": "طلبك رقم 2 طالع للتوصيل هلأ. بيوصل تقريبا يوم 30 من تشرين التاني. بدك رسالة SMS؟",
    "return": "فتحت إرجاع. رجّع القطعة مع التوصيل، وبعد تأكيد المتجر بفتح الاسترجاع.",
}

CURATED = {
    "greet": "أهلين، أنا شوب بوت. قلّي عن طلبَك، أو عن الإرجاع.",
    "order": (
        "طلبَك رقم اتنين، طالع للتوصيل هلّأ. "
        "بيوصل تقريبا يوم تلاتين من تشرين التاني. "
        "بدّك رسالة إس إم إس؟"
    ),
    "return": (
        "فتحت إرجاع. رجّع القطعة مع التوصيل، "
        "وبعد ما يأكّد المتجر، بفتح الاسترجاع."
    ),
}


def gemini_polish(text: str) -> str:
    llm = get_llm()
    if not llm.available:
        return ""
    prompt = (
        "Rewrite for Lebanese Beirut PHONE TTS (Microsoft Edge Layla neural voice).\n"
        "Natural spoken Lebanese dialect, NOT MSA/news Arabic.\n"
        "Rules:\n"
        "1) Short spoken sentences. Use Arabic comma ، for natural pauses.\n"
        "2) SELECTIVE tashkeel only on ambiguous words (shadda, sukun, critical short vowels). "
        "Do NOT put a haraka on every letter — dense marks sound robotic.\n"
        "3) Lebanese: أهلين، بدّك، هلّأ، عنّا، بيوصل، طالع، قلّي، تمام، لحظة — "
        "avoid أستطيع/الآن/هل يمكنك.\n"
        "4) Numbers and money as Levantine Arabic words.\n"
        "5) Brands as Arabic sounds: شوب بوت، أورا. No English sentences.\n"
        "6) Sound warm and human on the phone.\n"
        "Output ONLY the spoken Arabic line.\n"
        f"SOURCE: {text}"
    )
    out = llm.chat(
        prompt,
        system="Lebanese dialect coach for natural neural TTS with light selective tashkeel.",
        temperature=0.2,
    )
    return (out or "").strip().strip('"').strip()


async def synth(
    name: str,
    text: str,
    *,
    voice: str = "ar-LB-LaylaNeural",
    rate: str = "-10%",
    pitch: str = "+2Hz",
) -> None:
    dest = OUT / f"q_{name}.mp3"
    try:
        communicate = edge_tts.Communicate(text, voice, rate=rate, pitch=pitch)
        await communicate.save(str(dest))
        size = dest.stat().st_size if dest.exists() else 0
        print(f"OK {name:28} {size:6} | {text}")
    except Exception as e:  # noqa: BLE001
        print("FAIL", name, e)


async def main() -> None:
    for key, src in CASES.items():
        cur = prepare_fluent_arabic(src, use_llm=False, for_neural=True)
        await synth(f"{key}_current", cur, rate="-6%", pitch="+0Hz")
        await synth(f"{key}_curated", CURATED[key])

        g = gemini_polish(src)
        print(f"GEMINI {key}: {g}")
        (OUT / f"q_{key}_gemini.txt").write_text(g, encoding="utf-8")
        if g:
            await synth(f"{key}_gemini", g)
            await synth(f"{key}_gemini_bare", strip_tashkeel(g))

        await synth(f"{key}_amany", CURATED[key], voice="ar-SY-AmanyNeural")
        await synth(f"{key}_sana", CURATED[key], voice="ar-JO-SanaNeural")
        await synth(f"{key}_slow", CURATED[key], rate="-14%", pitch="+2Hz")

    print("DONE")


if __name__ == "__main__":
    asyncio.run(main())
