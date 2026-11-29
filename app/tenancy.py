"""Multi-shop tenancy — ShopBot is a service; every request is scoped to a shop."""

from __future__ import annotations

from contextvars import ContextVar
from typing import Any

from app.db import get_db, row_to_dict, rows_to_list

_current_shop_id: ContextVar[str] = ContextVar("shop_id", default="aura")


def set_shop_id(shop_id: str) -> None:
    _current_shop_id.set(shop_id or "aura")


def get_shop_id() -> str:
    return _current_shop_id.get() or "aura"


def list_shops() -> list[dict[str, Any]]:
    with get_db() as conn:
        return rows_to_list(conn.execute("SELECT * FROM shops WHERE active=1 ORDER BY name").fetchall())


def get_shop(shop_id: str | None = None) -> dict[str, Any] | None:
    sid = shop_id or get_shop_id()
    with get_db() as conn:
        return row_to_dict(conn.execute("SELECT * FROM shops WHERE shop_id=?", (sid,)).fetchone())
