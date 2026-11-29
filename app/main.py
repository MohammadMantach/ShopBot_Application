"""ShopBot Professional Complete — FastAPI entrypoint."""

from __future__ import annotations

from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app.api.routes import router
from app.config import DATA_DIR, MEDIA_DIR, ROOT, get_settings
from app.seed import seed

WEB_DIR = ROOT / "web"

app = FastAPI(title="ShopBot Professional Complete", version="1.0.0")
app.include_router(router, prefix="/api")


@app.on_event("startup")
def on_startup() -> None:
    from app.db import get_db, init_schema

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    MEDIA_DIR.mkdir(parents=True, exist_ok=True)
    with get_db() as conn:
        init_schema(conn)
    seed(force=False)

    # Warm Arabic Call greeting TTS cache so first «مرحبا» isn't cold-slow
    def _warm_tts() -> None:
        try:
            import asyncio

            from app.output.tts_audio import synthesize_to_file

            phrases = [
                ("أهلين. أنا شوببوت. قلّي عن طلبَك، أو عن الإرجاع.", "ar"),
                ("Hi. I'm ShopBot. Tell me about your order or return.", "en"),
                ("لحظة.", "ar"),
                ("One moment.", "en"),
                ("طلبَك رقم اتنين، طالع للتوصيل هلّأ. بدّك رسالة إس إم إس؟", "ar"),
                ("عنّا كندرة أورا رانر. الألوان الموجودة: أسود، أزرق. فيني ابعتلك الصور ع واتساب.", "ar"),
                ("بعدَك معي؟", "ar"),
            ]
            for p, lang in phrases:
                asyncio.run(synthesize_to_file(p, lang=lang))
        except Exception:
            pass

    import threading

    threading.Thread(target=_warm_tts, daemon=True).start()


@app.get("/")
def index() -> FileResponse:
    return FileResponse(WEB_DIR / "index.html")


@app.get("/ops")
def ops_page() -> FileResponse:
    return FileResponse(WEB_DIR / "ops.html")


if WEB_DIR.exists():
    app.mount("/static", StaticFiles(directory=str(WEB_DIR / "static")), name="static")


def run() -> None:
    import uvicorn

    s = get_settings()
    uvicorn.run("app.main:app", host=s.shopbot_host, port=s.shopbot_port, reload=False)


if __name__ == "__main__":
    run()
