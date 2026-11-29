import asyncio
from pathlib import Path

import edge_tts

OUT = Path("data/tts_review")
TEXT = "أهلين. أنا شوب بوت. قلّي عن طلبَك، أو عن الإرجاع."
ORDER = (
    "طلبَك رقم اتنين، طالع للتوصيل هلّأ. "
    "بيوصل تقريبا يوم تلاتين من تشرين التاني. "
    "بدّك رسالة إس إم إس؟"
)


async def main() -> None:
    for rate in ("-6%", "-8%", "-10%", "-12%"):
        tag = rate.replace("%", "").replace("+", "p").replace("-", "m")
        for name, text in (("g", TEXT), ("o", ORDER)):
            dest = OUT / f"rate_{name}_{tag}.mp3"
            await edge_tts.Communicate(
                text, "ar-LB-LaylaNeural", rate=rate, pitch="+0Hz"
            ).save(str(dest))
            print(dest.name, dest.stat().st_size)


if __name__ == "__main__":
    asyncio.run(main())
