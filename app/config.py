from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "data"
MEDIA_DIR = DATA_DIR / "media"
CATALOG_IMG_DIR = DATA_DIR / "catalog" / "images"
KNOWLEDGE_DIR = DATA_DIR / "knowledge" / "policies"
DB_PATH = DATA_DIR / "shop_mock.db"


def catalog_media_url(filename: str) -> str:
    """Public URL for a catalog image (routes live under /api). Bust browser cache on file change."""
    name = Path(filename).name
    path = CATALOG_IMG_DIR / name
    ver = ""
    try:
        if path.exists():
            ver = f"?v={int(path.stat().st_mtime)}"
    except OSError:
        ver = ""
    return f"/api/media/catalog/{name}{ver}"


def user_media_url(session_id: str, filename: str) -> str:
    name = Path(filename).name
    return f"/api/media/user/{session_id}/{name}"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    gemini_api_key: str = ""
    groq_api_key: str = ""
    shopbot_version: str = "agent-v3"
    shopbot_refund_limit: float = 100.0
    shopbot_style_max_suggestions: int = 4
    shopbot_whatsapp_max_images: int = 4
    shopbot_host: str = "127.0.0.1"
    shopbot_port: int = 8000
    shop_name: str = "Aura Shop"


@lru_cache
def get_settings() -> Settings:
    return Settings()
