"""A/B Arabic Call voices — same Levantine lines, labeled for user pick."""

from __future__ import annotations

import asyncio
from pathlib import Path

import edge_tts

OUT = Path("data/tts_review/pick")
OUT.mkdir(parents=True, exist_ok=True)

# Same natural Lebanese lines for every candidate
GREET = "أهلين. أنا شوببوت. قلّي عن طلبَك، أو عن الإرجاع."
ORDER = (
    "طلبَك رقم اتنين، طالع للتوصيل هلّأ. "
    "بيوصل تقريبا يوم تلاتين من تشرين التاني. بدّك رسالة إس إم إس؟"
)

# Female neural candidates users often prefer for phone CS
VOICES = [
    ("A", "ar-LB-LaylaNeural", "Lebanese Layla (current)"),
    ("B", "ar-SY-AmanyNeural", "Syrian Amany"),
    ("C", "ar-JO-SanaNeural", "Jordanian Sana"),
    ("D", "ar-EG-SalmaNeural", "Egyptian Salma"),
    ("E", "ar-SA-ZariyahNeural", "Saudi Zariyah"),
    ("F", "ar-AE-FatimaNeural", "Emirati Fatima"),
]


async def one(tag: str, voice: str, label: str, text: str, kind: str, rate: str) -> None:
    dest = OUT / f"{tag}_{kind}.mp3"
    await edge_tts.Communicate(text, voice, rate=rate, pitch="+0Hz").save(str(dest))
    (OUT / f"{tag}_label.txt").write_text(f"{tag} = {label} | {voice}", encoding="utf-8")
    print(f"OK {tag} {kind:5} {dest.stat().st_size:6}  {label}")


async def main() -> None:
    for tag, voice, label in VOICES:
        await one(tag, voice, label, GREET, "greet", "-8%")
        await one(tag, voice, label, ORDER, "order", "-8%")
    # Also warmer/slower Layla + Amany in case rate was the issue
    await one("A2", "ar-LB-LaylaNeural", "Lebanese Layla slower", GREET, "greet", "-4%")
    await one("B2", "ar-SY-AmanyNeural", "Syrian Amany slower", GREET, "greet", "-4%")
    print("DONE")


if __name__ == "__main__":
    asyncio.run(main())
