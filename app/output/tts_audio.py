"""Neural phone TTS — Arabic Call (Salma EG, user-approved) + US English (Jenny)."""

from __future__ import annotations

import hashlib
import os
import re
from pathlib import Path

from app.config import DATA_DIR
from app.output.arabic_speech import prepare_fluent_arabic

TTS_DIR = DATA_DIR / "tts_cache"
TTS_DIR.mkdir(parents=True, exist_ok=True)

# User-approved Call voice: Egyptian Salma (option D) — never swap mid-call
AR_VOICE = "ar-EG-SalmaNeural"
AR_VOICE_FALLBACKS = ("ar-EG-SalmaNeural",)
EN_VOICE = "en-US-JennyNeural"
# Same English persona only — never swap to Aria mid-call
EN_VOICE_FALLBACK = "en-US-JennyNeural"

# Phone cadence — mild slowdown; -10/-12% starts to sound careful/robotic
AR_RATE = "-8%"
AR_PITCH = "+0Hz"
EN_RATE = "+0%"
EN_PITCH = "+0Hz"

# Bump when speech polish / voice changes so old robotic cache is ignored
TTS_VERSION = "v14-salma-approved"


def voice_for(lang: str) -> str:
    if lang and (str(lang).startswith("ar") or lang in {"arabizi", "ar-SA", "ar-EG", "ar-LB"}):
        return "ar"
    return "en"


def detect_tts_lang(text: str, lang_hint: str | None = None) -> str:
    """
    Decide ar vs en for synthesis.
    Explicit English hint wins even if a stray Arabic glyph slipped in.
    """
    hint = (lang_hint or "").lower().strip()
    if hint in {"en", "en-us", "en-gb", "english"}:
        return "en"
    if hint.startswith("ar") or hint in {"arabizi"}:
        return "ar"
    raw = text or ""
    ar_chars = len(re.findall(r"[\u0600-\u06FF]", raw))
    latin = len(re.findall(r"[A-Za-z]", raw))
    if ar_chars >= 3 and ar_chars >= latin:
        return "ar"
    return "en"


def prepare_text(text: str) -> str:
    clean = re.sub(r"\s+", " ", (text or "").strip())
    if len(clean) > 380:
        clean = clean[:377].rstrip() + "…"
    return clean


def _cache_path(text: str, engine: str, lang_key: str) -> Path:
    h = hashlib.sha1(f"{TTS_VERSION}|{engine}|{lang_key}|{text}".encode("utf-8")).hexdigest()[:20]
    return TTS_DIR / f"{h}.mp3"


async def _edge_tts(text: str, lang_key: str, out: Path) -> str:
    """Synthesize with Edge neural voice. Returns the voice ShortName used."""
    import edge_tts

    if lang_key == "ar":
        # Retry Salma only — never a different Arabic persona mid-call
        voices = [AR_VOICE, AR_VOICE, AR_VOICE]
        rate, pitch = AR_RATE, AR_PITCH
    else:
        # Retry Jenny only — never a different English persona mid-call
        voices = [EN_VOICE, EN_VOICE, EN_VOICE]
        rate, pitch = EN_RATE, EN_PITCH

    last_err: Exception | None = None
    for voice in voices:
        try:
            communicate = edge_tts.Communicate(text, voice, rate=rate, pitch=pitch)
            await communicate.save(str(out))
            if out.exists() and out.stat().st_size > 400:
                return voice
        except Exception as e:
            last_err = e
            if out.exists():
                try:
                    out.unlink()
                except OSError:
                    pass
    if last_err:
        raise last_err
    raise RuntimeError("edge_tts_empty")


def _gtts(text: str, lang_key: str, out: Path) -> None:
    from gtts import gTTS

    tts = gTTS(text=text, lang="ar" if lang_key == "ar" else "en", slow=False)
    tts.save(str(out))


def _use_llm_polish() -> bool:
    # Default OFF — deterministic Levantine + selective shadda is more reliable than LLM
    # (Gemini often densifies tashkeel or drops letters, e.g. طلبَك → طبك).
    raw = os.environ.get("SHOPBOT_TTS_LLM", "0").strip().lower()
    return raw in {"1", "true", "yes", "on"}


async def synthesize_to_file(text: str, *, lang: str = "ar") -> Path:
    """
    Generate fluent MP3.
    - Arabic/Arabizi → Levantine wording + selective tashkeel + ar-EG-SalmaNeural
    - English → JennyNeural (never an Arabic voice)
    """
    raw = prepare_text(text)
    if not raw:
        raise ValueError("empty_tts_text")

    lang_key = detect_tts_lang(raw, lang)
    used_voice = EN_VOICE
    if lang_key == "ar":
        spoken = prepare_fluent_arabic(raw, use_llm=_use_llm_polish(), for_neural=True)
        spoken = prepare_text(spoken)
        if not re.search(r"[\u0600-\u06FF]", spoken):
            spoken = prepare_text(prepare_fluent_arabic(raw, use_llm=False, for_neural=True))
    else:
        spoken = re.sub(r"[\u0600-\u06FF]+", " ", raw)
        spoken = prepare_text(spoken) or raw

    # Prefer Edge cache only for Arabic — never serve robotic gTTS on Call
    edge_cached = _cache_path(spoken, "edge", lang_key)
    if edge_cached.exists() and edge_cached.stat().st_size > 400:
        return edge_cached

    edge_out = _cache_path(spoken, "edge", lang_key)
    try:
        used_voice = await _edge_tts(spoken, lang_key, edge_out)
        meta = edge_out.with_suffix(".voice.txt")
        try:
            meta.write_text(used_voice, encoding="utf-8")
        except OSError:
            pass
        if edge_out.exists() and edge_out.stat().st_size > 400:
            return edge_out
    except Exception:
        # Retry the same persona only — never switch to gTTS/Aria (different voice)
        try:
            used_voice = await _edge_tts(spoken, lang_key, edge_out)
            if edge_out.exists() and edge_out.stat().st_size > 400:
                return edge_out
        except Exception as e:
            if lang_key == "ar":
                raise RuntimeError(f"arabic_tts_salma_failed: {e}") from e
            raise RuntimeError(f"english_tts_jenny_failed: {e}") from e
        raise RuntimeError("arabic_tts_salma_failed" if lang_key == "ar" else "english_tts_jenny_failed")

    raise RuntimeError("tts_failed")
