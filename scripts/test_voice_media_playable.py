"""Verify call-handoff voice media is stored/served as playable audio."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.api.routes import _guess_media_mime
from app.config import MEDIA_DIR
from app.main import app


# Minimal EBML/WebM header prefix (not a full audio file, but validates header path).
EBML_HEAD = bytes.fromhex("1A45DFA3934282810142F7810142F2810142F381")


def main() -> int:
    assert _guess_media_mime("x.webm", "audio/webm;codecs=opus") == "audio/webm"
    assert _guess_media_mime("x.ogg", None) == "audio/ogg"
    print("OK mime normalize")

    client = TestClient(app)
    sid = "sess-voice-media-test"
    sess_dir = MEDIA_DIR / sid
    sess_dir.mkdir(parents=True, exist_ok=True)

    # Upload a blob with codecs in content-type (browser MediaRecorder style).
    files = {
        "file": ("ops-voice-test.webm", EBML_HEAD + b"\x00" * 800, "audio/webm;codecs=opus"),
    }
    data = {"session_id": sid, "shop_id": "aura"}
    up = client.post("/api/media/upload", data=data, files=files, headers={"X-Shop-Id": "aura"})
    assert up.status_code == 200, up.text
    body = up.json()
    assert body.get("mime") == "audio/webm", body
    assert body.get("url", "").startswith("/api/media/user/"), body
    print("OK upload strips codecs:", body["mime"])

    get = client.get(body["url"])
    assert get.status_code == 200, get.text
    ct = (get.headers.get("content-type") or "").split(";", 1)[0].strip().lower()
    assert ct == "audio/webm", get.headers.get("content-type")
    assert get.content[:4] == b"\x1a\x45\xdf\xa3"
    print("OK serve playable header + content-type")

    # Cleanup test file
    fname = Path(body["filename"]).name
    path = sess_dir / fname
    if path.exists():
        path.unlink()
    print("SCORE 3/3")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
