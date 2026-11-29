"""HTTP API — multi-shop ShopBot service."""

from __future__ import annotations

import json
import shutil
import uuid
from pathlib import Path
from typing import Any, Iterator

from fastapi import APIRouter, File, Form, Header, HTTPException, UploadFile
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field

from app.agents.orchestrator import ensure_session, handle_turn
from app.config import CATALOG_IMG_DIR, DATA_DIR, MEDIA_DIR, catalog_media_url, get_settings, user_media_url
from app.db import dumps, get_db, loads, rows_to_list
from app.handoff.service import (
    agent_reply_to_session,
    get_handoff,
    get_session_row,
    join_call_handoff,
    list_handoffs,
    list_recent_sessions,
    list_session_messages,
    post_customer_voice,
    post_agent_message,
    report_problem,
    resolve_handoff,
    set_customer_mute,
)
from app.tenancy import get_shop, get_shop_id, list_shops, set_shop_id
from app.tools import shop_api

router = APIRouter()


def _apply_shop(shop_id: str | None, x_shop_id: str | None = None) -> str:
    sid = (shop_id or x_shop_id or "aura").strip() or "aura"
    set_shop_id(sid)
    return sid


class ChatRequest(BaseModel):
    text: str = ""
    channel: str = "whatsapp"
    phone: str | None = "+15551230001"
    session_id: str | None = None
    media_ids: list[str] = Field(default_factory=list)
    shop_id: str = "aura"


class VoiceRequest(BaseModel):
    transcript: str
    phone: str | None = "+15551230001"
    session_id: str | None = None
    stt_confidence: float = 0.9
    shop_id: str = "aura"
    language_pref: str | None = None  # en | ar | arabizi — Call selector


class HandoffResolve(BaseModel):
    note: str = ""


class HandoffAgentReply(BaseModel):
    text: str
    resolve: bool = True
    note: str = ""


class HandoffJoin(BaseModel):
    note: str = ""


class CustomerMuteBody(BaseModel):
    muted: bool = True
    note: str = ""


class AgentMessage(BaseModel):
    text: str = ""
    handoff_id: int | None = None
    shop_id: str = "aura"
    voice_url: str | None = None
    voice_mime: str | None = None


class CustomerVoiceBody(BaseModel):
    voice_url: str
    voice_mime: str | None = None
    transcript: str = ""
    handoff_id: int | None = None
    shop_id: str = "aura"


class ProblemReport(BaseModel):
    text: str = "Something went wrong in this chat"
    channel: str = "whatsapp"
    phone: str | None = None
    shop_id: str = "aura"


class ShippingReturnReceived(BaseModel):
    """Carrier/shipping webhook — confirms a return parcel was received."""

    order_id: str | None = None
    tracking: str | None = None
    return_id: int | None = None
    shop_id: str = "aura"


class OpsReturnConfirm(BaseModel):
    note: str = ""


@router.get("/health")
def health(x_shop_id: str | None = Header(default=None)) -> dict[str, Any]:
    from app.llm.client import llm_status

    sid = _apply_shop(None, x_shop_id)
    shop = get_shop(sid) or {}
    return {
        "ok": True,
        "version": get_settings().shopbot_version,
        "shop_id": sid,
        "shop": shop.get("name") or get_settings().shop_name,
        "llm": llm_status(),
        "service": "multi-shop",
    }


class LLMKeys(BaseModel):
    gemini_api_key: str | None = None
    groq_api_key: str | None = None


@router.get("/llm/status")
def get_llm_status() -> dict[str, Any]:
    from app.llm.client import llm_status

    return llm_status()


@router.post("/llm/keys")
def set_llm_keys(body: LLMKeys) -> dict[str, Any]:
    from app.config import ROOT
    from app.llm.client import llm_status, reload_llm

    env_path = ROOT / ".env"
    lines = env_path.read_text(encoding="utf-8").splitlines() if env_path.exists() else []
    kv = {}
    for line in lines:
        if "=" in line and not line.strip().startswith("#"):
            k, _, v = line.partition("=")
            kv[k.strip()] = v.strip()
    if body.gemini_api_key is not None:
        kv["GEMINI_API_KEY"] = body.gemini_api_key.strip()
    if body.groq_api_key is not None:
        kv["GROQ_API_KEY"] = body.groq_api_key.strip()
    kv.setdefault("SHOPBOT_VERSION", get_settings().shopbot_version)
    env_path.write_text("\n".join(f"{k}={v}" for k, v in kv.items()) + "\n", encoding="utf-8")
    reload_llm()
    return {"ok": True, **llm_status()}


@router.get("/shops")
def shops() -> dict[str, Any]:
    return {"shops": list_shops()}


@router.post("/session")
def create_session(
    channel: str = "whatsapp",
    phone: str | None = "+15551230001",
    shop_id: str = "aura",
    x_shop_id: str | None = Header(default=None),
) -> dict[str, Any]:
    sid = _apply_shop(shop_id, x_shop_id)
    sess = ensure_session(channel, phone=phone)
    shop = get_shop(sid) or {}
    return {
        "session_id": sess["session_id"],
        "channel": channel,
        "phone": phone,
        "version_id": sess["version_id"],
        "shop_id": sid,
        "shop_name": shop.get("name"),
    }


@router.post("/chat")
def chat(req: ChatRequest, x_shop_id: str | None = Header(default=None)) -> dict[str, Any]:
    sid = _apply_shop(req.shop_id, x_shop_id)
    sess = ensure_session(req.channel, phone=req.phone, session_id=req.session_id)
    out = handle_turn(
        session_id=sess["session_id"],
        text=req.text,
        channel=req.channel,
        phone=req.phone,
        media_ids=req.media_ids,
    )
    out["shop_id"] = sid
    return out


@router.get("/cart")
def get_cart(
    session_id: str,
    shop_id: str | None = None,
    x_shop_id: str | None = Header(default=None),
) -> dict[str, Any]:
    sid = _apply_shop(shop_id, x_shop_id)
    cart = shop_api.cart_snapshot(session_id)
    cart["shop_id"] = sid
    cart["session_id"] = session_id
    return cart


def _sse(payload: dict[str, Any]) -> str:
    return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"


@router.post("/chat/stream")
def chat_stream(req: ChatRequest, x_shop_id: str | None = Header(default=None)) -> StreamingResponse:
    """SSE chat: typing → text deltas → final payload (images/meta). Feels instant while tools run."""
    sid = _apply_shop(req.shop_id, x_shop_id)
    sess = ensure_session(req.channel, phone=req.phone, session_id=req.session_id)

    def generate() -> Iterator[str]:
        yield _sse({"type": "typing", "session_id": sess["session_id"]})
        try:
            out = handle_turn(
                session_id=sess["session_id"],
                text=req.text,
                channel=req.channel,
                phone=req.phone,
                media_ids=req.media_ids,
            )
            out["shop_id"] = sid
            text = out.get("text") or ""
            # Stream in small chunks so the bubble fills progressively
            step = 28 if req.channel == "sms" else 42
            buf = ""
            for i in range(0, len(text), step):
                buf += text[i : i + step]
                yield _sse({"type": "delta", "text": buf})
            yield _sse({"type": "done", "result": out})
        except Exception as e:
            yield _sse({"type": "error", "message": str(e)[:240]})

    return StreamingResponse(
        generate(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.post("/voice/utterance")
def voice_utterance(req: VoiceRequest, x_shop_id: str | None = Header(default=None)) -> dict[str, Any]:
    sid = _apply_shop(req.shop_id, x_shop_id)
    from app.i18n.language import detect_language
    import re

    pref = (req.language_pref or "en").lower()
    spoken = detect_language(req.transcript or "")
    # Customer spoke Arabic / Arabizi → agent must answer in Arabic (voice + letters)
    if spoken in {"ar", "arabizi"}:
        lang = spoken
    elif pref in {"ar", "arabizi", "en"}:
        lang = pref
    else:
        lang = "en"

    sess = ensure_session("voice", phone=req.phone, session_id=req.session_id)
    # Ops may temporarily mute customer mic during human handoff
    if bool((sess.get("state") or {}).get("customer_muted")):
        return {
            "text": "",
            "images": [],
            "channel": "voice",
            "tts": "",
            "tts_lang": "ar-EG" if lang in {"ar", "arabizi"} else "en-US",
            "language": lang if lang in {"en", "ar", "arabizi"} else "en",
            "skip_tts": True,
            "customer_muted": True,
            "filler": "",
            "session_id": sess["session_id"],
            "version_id": get_settings().shopbot_version,
            "shop_id": sid,
        }
    if req.stt_confidence < 0.45:
        if lang in {"ar", "arabizi"}:
            miss = "ما سمعت كويس. عيد من فضلك، أو كمّل على واتساب."
            filler = "لحظة."
            tts_lang = "ar-EG"
        else:
            miss = "Sorry, I did not catch that. Please say it again, or continue on WhatsApp."
            filler = "One moment."
            tts_lang = "en-US"
        return {
            "text": miss,
            "images": [],
            "channel": "voice",
            "tts": miss,
            "tts_lang": tts_lang,
            "language": lang if lang in {"en", "ar", "arabizi"} else "en",
            "filler": filler,
            "session_id": sess["session_id"],
            "version_id": get_settings().shopbot_version,
            "shop_id": sid,
        }
    out = handle_turn(
        session_id=sess["session_id"],
        text=req.transcript,
        channel="voice",
        phone=req.phone,
        media_ids=[],
        language_pref=lang,
    )
    # Voice lock: Call language_pref decides the voice (EN never Arabic, AR Lebanese)
    reply_txt = out.get("tts") or out.get("text") or ""
    if lang in {"ar", "arabizi"}:
        out["tts_lang"] = "ar-EG"
        out["language"] = lang
        out["tts_audio"] = True
        if not out.get("filler"):
            out["filler"] = "لحظة."
    else:
        out["tts_lang"] = "en-US"
        out["language"] = "en"
        out["tts_audio"] = True
        if not out.get("filler"):
            out["filler"] = "One moment."
    out["shop_id"] = sid
    return out


class TtsRequest(BaseModel):
    text: str
    lang: str = "ar"


@router.post("/voice/tts")
async def voice_tts(req: TtsRequest) -> FileResponse:
    """Synthesize speech — Arabic neural voice for ar/arabizi."""
    from app.output.tts_audio import synthesize_to_file, voice_for

    try:
        path = await synthesize_to_file(req.text, lang=req.lang or "ar")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"tts_error: {e}") from e
    return FileResponse(
        path,
        media_type="audio/mpeg",
        filename="shopbot-tts.mp3",
        headers={"Cache-Control": "public, max-age=3600", "X-TTS-Voice": voice_for(req.lang or "ar")},
    )


@router.get("/voice/tts")
async def voice_tts_get(text: str, lang: str = "ar") -> FileResponse:
    from app.output.tts_audio import synthesize_to_file, voice_for

    try:
        path = await synthesize_to_file(text, lang=lang or "ar")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"tts_error: {e}") from e
    return FileResponse(
        path,
        media_type="audio/mpeg",
        filename="shopbot-tts.mp3",
        headers={"Cache-Control": "public, max-age=3600", "X-TTS-Voice": voice_for(lang or "ar")},
    )


@router.post("/media/upload")
async def upload_media(
    session_id: str = Form(...),
    file: UploadFile = File(...),
    shop_id: str = Form("aura"),
) -> dict[str, Any]:
    sid = _apply_shop(shop_id)
    MEDIA_DIR.mkdir(parents=True, exist_ok=True)
    sess_dir = MEDIA_DIR / session_id
    sess_dir.mkdir(parents=True, exist_ok=True)
    ext = Path(file.filename or "upload.jpg").suffix or ".jpg"
    media_id = f"med-{uuid.uuid4().hex[:12]}"
    dest = sess_dir / f"{media_id}{ext}"
    with dest.open("wb") as f:
        shutil.copyfileobj(file.file, f)
    rel = str(dest.relative_to(DATA_DIR)).replace("\\", "/")
    raw_mime = (file.content_type or "").strip() or "image/jpeg"
    # Browsers often send "audio/webm;codecs=opus" — keep base type only for reliable <audio> playback.
    mime = raw_mime.split(";", 1)[0].strip().lower() or "image/jpeg"
    if mime.startswith("audio"):
        kind = "audio"
    elif mime.startswith("video"):
        kind = "video"
    else:
        kind = "image"
    with get_db() as conn:
        conn.execute(
            "INSERT INTO media (media_id, shop_id, session_id, kind, path, mime, exif_stripped) VALUES (?,?,?,?,?,?,1)",
            (media_id, sid, session_id, kind, rel, mime),
        )
    return {
        "media_id": media_id,
        "url": user_media_url(session_id, dest.name),
        "kind": kind,
        "mime": mime,
        "shop_id": sid,
        "filename": dest.name,
    }


@router.get("/media/catalog/{filename}")
def catalog_media(filename: str) -> FileResponse:
    safe = Path(filename).name
    path = CATALOG_IMG_DIR / safe
    if not path.exists():
        raise HTTPException(status_code=404, detail="catalog image not found")
    return FileResponse(
        path,
        headers={
            "Cache-Control": "no-cache, must-revalidate",
            "Pragma": "no-cache",
        },
    )


def _guess_media_mime(filename: str, stored: str | None = None) -> str | None:
    mime = ((stored or "").split(";", 1)[0].strip().lower() or None)
    if mime:
        return mime
    lower = filename.lower()
    if lower.endswith(".webm"):
        return "audio/webm"
    if lower.endswith(".ogg") or lower.endswith(".oga"):
        return "audio/ogg"
    if lower.endswith(".mp3"):
        return "audio/mpeg"
    if lower.endswith(".wav"):
        return "audio/wav"
    if lower.endswith((".jpg", ".jpeg")):
        return "image/jpeg"
    if lower.endswith(".png"):
        return "image/png"
    return None


@router.get("/media/user/{session_id}/{filename}")
def user_media(session_id: str, filename: str) -> FileResponse:
    safe_sess = Path(session_id).name
    safe = Path(filename).name
    path = MEDIA_DIR / safe_sess / safe
    if not path.exists():
        raise HTTPException(status_code=404, detail="user image not found")
    stored = None
    with get_db() as conn:
        row = conn.execute(
            "SELECT mime FROM media WHERE session_id=? AND path LIKE ? ORDER BY created_at DESC LIMIT 1",
            (safe_sess, f"%/{safe}"),
        ).fetchone()
        if row:
            stored = row["mime"]
    mime = _guess_media_mime(safe, stored)
    return FileResponse(
        path,
        media_type=mime,
        headers={
            "Accept-Ranges": "bytes",
            "Cache-Control": "private, max-age=60",
        },
    )


@router.get("/ops/handoffs")
def ops_handoffs(status: str = "open", shop_id: str = "aura", x_shop_id: str | None = Header(default=None)) -> dict[str, Any]:
    _apply_shop(shop_id, x_shop_id)
    return {"handoffs": list_handoffs(status), "shop_id": get_shop_id()}


@router.get("/ops/handoffs/{handoff_id}")
def ops_handoff_one(handoff_id: int, shop_id: str = "aura", x_shop_id: str | None = Header(default=None)) -> dict[str, Any]:
    _apply_shop(shop_id, x_shop_id)
    h = get_handoff(handoff_id)
    if not h:
        raise HTTPException(status_code=404, detail="handoff not found")
    return h


@router.post("/ops/handoffs/{handoff_id}/resolve")
def ops_resolve(
    handoff_id: int,
    body: HandoffResolve,
    shop_id: str = "aura",
    x_shop_id: str | None = Header(default=None),
) -> dict[str, Any]:
    _apply_shop(shop_id, x_shop_id)
    return resolve_handoff(handoff_id, body.note)


@router.post("/ops/handoffs/{handoff_id}/reply")
def ops_handoff_reply(
    handoff_id: int,
    body: HandoffAgentReply,
    shop_id: str = "aura",
    x_shop_id: str | None = Header(default=None),
) -> dict[str, Any]:
    """Human agent message into WhatsApp/SMS/Call session — keeps prior chat history."""
    _apply_shop(shop_id, x_shop_id)
    out = agent_reply_to_session(handoff_id, body.text, resolve=body.resolve, note=body.note)
    if not out.get("ok"):
        raise HTTPException(status_code=400, detail=out.get("error") or "reply_failed")
    return out


@router.post("/ops/handoffs/{handoff_id}/join")
def ops_handoff_join(
    handoff_id: int,
    body: HandoffJoin | None = None,
    shop_id: str = "aura",
    x_shop_id: str | None = Header(default=None),
) -> dict[str, Any]:
    """Join a Call-channel handoff; returns console URL. Session messages are preserved."""
    _apply_shop(shop_id, x_shop_id)
    out = join_call_handoff(handoff_id, note=(body.note if body else "") or "")
    if not out.get("ok"):
        raise HTTPException(status_code=400, detail=out.get("error") or "join_failed")
    return out


@router.post("/ops/handoffs/{handoff_id}/customer-mute")
def ops_handoff_customer_mute(
    handoff_id: int,
    body: CustomerMuteBody,
    shop_id: str = "aura",
    x_shop_id: str | None = Header(default=None),
) -> dict[str, Any]:
    """Mute/unmute customer speech for a Call handoff while human handles the call."""
    _apply_shop(shop_id, x_shop_id)
    out = set_customer_mute(handoff_id, muted=bool(body.muted), note=body.note or "")
    if not out.get("ok"):
        raise HTTPException(status_code=400, detail=out.get("error") or "customer_mute_failed")
    return out


@router.get("/sessions")
def list_sessions(limit: int = 40, shop_id: str = "aura", x_shop_id: str | None = Header(default=None)) -> dict[str, Any]:
    _apply_shop(shop_id, x_shop_id)
    return {"sessions": list_recent_sessions(limit=limit), "shop_id": get_shop_id()}


@router.get("/sessions/{session_id}")
def get_session(session_id: str, shop_id: str = "aura", x_shop_id: str | None = Header(default=None)) -> dict[str, Any]:
    """Resume an existing session without creating a new one or wiping history."""
    _apply_shop(shop_id, x_shop_id)
    row = get_session_row(session_id)
    if not row:
        raise HTTPException(status_code=404, detail="session not found")
    return row


@router.get("/sessions/{session_id}/messages")
def get_session_messages(
    session_id: str,
    limit: int = 200,
    redact: bool = False,
    shop_id: str = "aura",
    x_shop_id: str | None = Header(default=None),
) -> dict[str, Any]:
    _apply_shop(shop_id, x_shop_id)
    row = get_session_row(session_id)
    if not row:
        raise HTTPException(status_code=404, detail="session not found")
    return {
        "session_id": session_id,
        "channel": row.get("channel"),
        "phone": row.get("phone_e164") if not redact else None,
        "messages": list_session_messages(session_id, limit=limit, redact=redact),
        "redacted": redact,
        "history_preserved": True,
        "ai_muted": bool((row.get("state") or {}).get("ai_muted")),
        "human_mode": bool((row.get("state") or {}).get("human_active") or (row.get("state") or {}).get("ai_muted")),
        "handoff_id": (row.get("state") or {}).get("human_handoff_id"),
        "customer_muted": bool((row.get("state") or {}).get("customer_muted")),
    }


@router.post("/sessions/{session_id}/agent-message")
def session_agent_message(
    session_id: str,
    body: AgentMessage,
    shop_id: str = "aura",
    x_shop_id: str | None = Header(default=None),
) -> dict[str, Any]:
    """Human worker message → customer thread (AI stays muted)."""
    _apply_shop(body.shop_id or shop_id, x_shop_id)
    out = post_agent_message(
        session_id,
        body.text,
        handoff_id=body.handoff_id,
        voice_url=body.voice_url,
        voice_mime=body.voice_mime,
    )
    if not out.get("ok"):
        raise HTTPException(status_code=400, detail=out.get("error") or "failed")
    return out


@router.post("/sessions/{session_id}/customer-voice")
def session_customer_voice(
    session_id: str,
    body: CustomerVoiceBody,
    shop_id: str = "aura",
    x_shop_id: str | None = Header(default=None),
) -> dict[str, Any]:
    """Customer live voice clip during human handoff (Ops can hear real voice)."""
    _apply_shop(body.shop_id or shop_id, x_shop_id)
    out = post_customer_voice(
        session_id,
        voice_url=body.voice_url,
        voice_mime=body.voice_mime,
        transcript=body.transcript,
        handoff_id=body.handoff_id,
    )
    if not out.get("ok"):
        raise HTTPException(status_code=400, detail=out.get("error") or "failed")
    return out


@router.post("/sessions/{session_id}/report")
def session_report_problem(
    session_id: str,
    body: ProblemReport,
    shop_id: str = "aura",
    x_shop_id: str | None = Header(default=None),
) -> dict[str, Any]:
    """Customer reports a problem — opens handoff and mutes AI."""
    _apply_shop(body.shop_id or shop_id, x_shop_id)
    out = report_problem(
        session_id=session_id,
        text=body.text,
        channel=body.channel,
        phone=body.phone,
    )
    if not out.get("ok"):
        raise HTTPException(status_code=400, detail=out.get("error") or "failed")
    return out


@router.get("/ops/sms")
def ops_sms(limit: int = 40, shop_id: str = "aura", x_shop_id: str | None = Header(default=None)) -> dict[str, Any]:
    """Recent outbound SMS queued by the agent."""
    _apply_shop(shop_id, x_shop_id)
    return {"sms": shop_api.list_sms(limit=limit), "shop_id": get_shop_id()}


@router.get("/ops/returns")
def ops_returns(
    status: str = "awaiting_return",
    shop_id: str = "aura",
    x_shop_id: str | None = Header(default=None),
) -> dict[str, Any]:
    """List return requests for shop Ops (awaiting_return | returned | all)."""
    _apply_shop(shop_id, x_shop_id)
    st = None if status in {"", "all", "*"} else status
    return {"returns": shop_api.list_returns(st), "shop_id": get_shop_id()}


@router.post("/ops/returns/{return_id}/confirm")
def ops_confirm_return(
    return_id: int,
    body: OpsReturnConfirm | None = None,
    shop_id: str = "aura",
    x_shop_id: str | None = Header(default=None),
) -> dict[str, Any]:
    """Shop Ops confirms the return parcel was received — unlocks refund."""
    _apply_shop(shop_id, x_shop_id)
    res = shop_api.confirm_return_received(return_id=return_id, source="shop_ops")
    if not res.get("ok"):
        raise HTTPException(status_code=400, detail=res.get("error") or "confirm_failed")
    return res


@router.post("/shipping/return-received")
def shipping_return_received(body: ShippingReturnReceived, x_shop_id: str | None = Header(default=None)) -> dict[str, Any]:
    """Shipping/carrier system marks a return as received (source of truth)."""
    _apply_shop(body.shop_id, x_shop_id)
    if not body.order_id and not body.tracking and body.return_id is None:
        raise HTTPException(status_code=400, detail="order_id, tracking, or return_id required")
    res = shop_api.confirm_return_received(
        body.order_id,
        return_id=body.return_id,
        tracking=body.tracking,
        source="shipping",
    )
    if not res.get("ok"):
        raise HTTPException(status_code=400, detail=res.get("error") or "confirm_failed")
    return res


@router.get("/ops/traces")
def ops_traces(limit: int = 50, shop_id: str = "aura", x_shop_id: str | None = Header(default=None)) -> dict[str, Any]:
    sid = _apply_shop(shop_id, x_shop_id)
    with get_db() as conn:
        rows = rows_to_list(
            conn.execute(
                "SELECT * FROM audit_logs WHERE shop_id=? OR shop_id IS NULL ORDER BY id DESC LIMIT ?",
                (sid, limit),
            ).fetchall()
        )
    return {"traces": rows}


@router.get("/ops/metrics")
def ops_metrics(shop_id: str = "aura", x_shop_id: str | None = Header(default=None)) -> dict[str, Any]:
    sid = _apply_shop(shop_id, x_shop_id)
    with get_db() as conn:
        messages = conn.execute("SELECT COUNT(*) AS c FROM messages WHERE shop_id=?", (sid,)).fetchone()["c"]
        handoffs = conn.execute(
            "SELECT COUNT(*) AS c FROM handoffs WHERE shop_id=? AND status='open'", (sid,)
        ).fetchone()["c"]
        sessions = conn.execute("SELECT COUNT(*) AS c FROM sessions WHERE shop_id=?", (sid,)).fetchone()["c"]
        products = conn.execute("SELECT COUNT(*) AS c FROM products WHERE shop_id=?", (sid,)).fetchone()["c"]
    shop = get_shop(sid) or {}
    return {
        "shop_id": sid,
        "shop_name": shop.get("name"),
        "sessions": sessions,
        "messages": messages,
        "open_handoffs": handoffs,
        "products": products,
        "version": get_settings().shopbot_version,
    }


@router.get("/ops/versions")
def ops_versions() -> dict[str, Any]:
    with get_db() as conn:
        rows = rows_to_list(conn.execute("SELECT * FROM agent_versions ORDER BY created_at DESC").fetchall())
        for r in rows:
            r["bundle"] = loads(r.pop("bundle_json"), {})
    return {"versions": rows, "live": get_settings().shopbot_version}


@router.get("/catalog/search")
def catalog_search(
    q: str = "",
    color: str | None = None,
    shop_id: str = "aura",
    x_shop_id: str | None = Header(default=None),
) -> dict[str, Any]:
    _apply_shop(shop_id, x_shop_id)
    items = shop_api.search_catalog(query=q or None, color=color)
    for it in items:
        if it.get("image") and it["image"].get("path"):
            it["image"]["url"] = catalog_media_url(it["image"]["path"])
    return {"shop_id": get_shop_id(), "items": items}


@router.get("/demo/phones")
def demo_phones(shop_id: str = "aura", x_shop_id: str | None = Header(default=None)) -> dict[str, Any]:
    sid = _apply_shop(shop_id, x_shop_id)
    from app.db import get_db, rows_to_list

    with get_db() as conn:
        customers = rows_to_list(
            conn.execute(
                "SELECT id, phone_e164, name, loyalty_tier FROM customers WHERE shop_id=? ORDER BY id",
                (sid,),
            ).fetchall()
        )
        phones = []
        for c in customers:
            orders = [
                r["order_id"]
                for r in rows_to_list(
                    conn.execute(
                        "SELECT order_id FROM orders WHERE shop_id=? AND customer_id=? ORDER BY placed_at DESC",
                        (sid, c["id"]),
                    ).fetchall()
                )
            ]
            phones.append(
                {
                    "phone": c["phone_e164"],
                    "name": c["name"],
                    "loyalty": c.get("loyalty_tier") or "standard",
                    "orders": orders,
                }
            )
    return {"shop_id": sid, "phones": phones}


from app.tenancy import get_shop_id  # noqa: E402 — used by ops handlers
