"""SQLite access layer — multi-shop service schema."""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from typing import Any, Iterator

from app.config import DB_PATH


def connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(DB_PATH), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


@contextmanager
def get_db() -> Iterator[sqlite3.Connection]:
    conn = connect()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def row_to_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
    if row is None:
        return None
    return dict(row)


def rows_to_list(rows: list[sqlite3.Row]) -> list[dict[str, Any]]:
    return [dict(r) for r in rows]


def init_schema(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS shops (
            shop_id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            brand_voice TEXT DEFAULT 'friendly professional',
            currency TEXT DEFAULT 'USD',
            refund_limit REAL DEFAULT 100,
            return_days_standard INTEGER DEFAULT 30,
            return_days_loyalty INTEGER DEFAULT 45,
            support_phone TEXT,
            support_email TEXT,
            channels_json TEXT DEFAULT '["whatsapp","sms","voice"]',
            active INTEGER DEFAULT 1,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS customers (
            id INTEGER PRIMARY KEY,
            shop_id TEXT NOT NULL REFERENCES shops(shop_id),
            phone_e164 TEXT NOT NULL,
            name TEXT NOT NULL,
            language_pref TEXT DEFAULT 'en',
            loyalty_tier TEXT DEFAULT 'standard',
            email TEXT,
            style_profile_json TEXT DEFAULT '{}',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(shop_id, phone_e164)
        );

        CREATE TABLE IF NOT EXISTS addresses (
            id INTEGER PRIMARY KEY,
            shop_id TEXT NOT NULL REFERENCES shops(shop_id),
            customer_id INTEGER NOT NULL REFERENCES customers(id),
            line1 TEXT NOT NULL,
            city TEXT NOT NULL,
            country TEXT NOT NULL,
            is_default INTEGER DEFAULT 0
        );

        CREATE TABLE IF NOT EXISTS products (
            product_id TEXT PRIMARY KEY,
            shop_id TEXT NOT NULL REFERENCES shops(shop_id),
            name TEXT NOT NULL,
            brand TEXT,
            category TEXT NOT NULL,
            description TEXT,
            occasion_tags TEXT DEFAULT 'casual',
            department TEXT DEFAULT 'unisex',
            materials TEXT,
            care_notes TEXT,
            active INTEGER DEFAULT 1
        );

        CREATE TABLE IF NOT EXISTS variants (
            variant_id TEXT PRIMARY KEY,
            shop_id TEXT NOT NULL REFERENCES shops(shop_id),
            product_id TEXT NOT NULL REFERENCES products(product_id),
            sku TEXT NOT NULL,
            color TEXT,
            size TEXT,
            material TEXT,
            price REAL NOT NULL,
            currency TEXT DEFAULT 'USD',
            stock_qty INTEGER DEFAULT 0,
            barcode TEXT,
            UNIQUE(shop_id, sku)
        );

        CREATE TABLE IF NOT EXISTS product_images (
            image_id TEXT PRIMARY KEY,
            shop_id TEXT NOT NULL REFERENCES shops(shop_id),
            product_id TEXT NOT NULL REFERENCES products(product_id),
            variant_id TEXT REFERENCES variants(variant_id),
            angle TEXT DEFAULT 'front',
            path TEXT NOT NULL,
            is_primary INTEGER DEFAULT 0,
            color_hint TEXT,
            tags TEXT DEFAULT '',
            source_url TEXT
        );

        CREATE TABLE IF NOT EXISTS lookbooks (
            lookbook_id TEXT PRIMARY KEY,
            shop_id TEXT NOT NULL REFERENCES shops(shop_id),
            title TEXT NOT NULL,
            occasion TEXT,
            description TEXT,
            variant_ids_json TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS orders (
            order_id TEXT PRIMARY KEY,
            shop_id TEXT NOT NULL REFERENCES shops(shop_id),
            customer_id INTEGER NOT NULL REFERENCES customers(id),
            status TEXT NOT NULL,
            placed_at TEXT NOT NULL,
            total REAL NOT NULL,
            currency TEXT DEFAULT 'USD',
            shipping_address_id INTEGER REFERENCES addresses(id)
        );

        CREATE TABLE IF NOT EXISTS order_lines (
            id INTEGER PRIMARY KEY,
            shop_id TEXT NOT NULL REFERENCES shops(shop_id),
            order_id TEXT NOT NULL REFERENCES orders(order_id),
            variant_id TEXT NOT NULL REFERENCES variants(variant_id),
            qty INTEGER NOT NULL,
            unit_price REAL NOT NULL
        );

        CREATE TABLE IF NOT EXISTS shipments (
            id INTEGER PRIMARY KEY,
            shop_id TEXT NOT NULL REFERENCES shops(shop_id),
            order_id TEXT NOT NULL REFERENCES orders(order_id),
            carrier TEXT,
            tracking TEXT,
            status TEXT,
            eta TEXT,
            last_event_at TEXT,
            last_event_text TEXT
        );

        CREATE TABLE IF NOT EXISTS refunds (
            id INTEGER PRIMARY KEY,
            shop_id TEXT NOT NULL REFERENCES shops(shop_id),
            order_id TEXT NOT NULL REFERENCES orders(order_id),
            amount REAL NOT NULL,
            status TEXT NOT NULL,
            reason TEXT,
            requested_at TEXT,
            approved_by TEXT,
            idempotency_key TEXT UNIQUE
        );

        CREATE TABLE IF NOT EXISTS return_requests (
            id INTEGER PRIMARY KEY,
            shop_id TEXT NOT NULL REFERENCES shops(shop_id),
            order_id TEXT NOT NULL REFERENCES orders(order_id),
            line_ids_json TEXT,
            reason TEXT,
            photo_media_ids_json TEXT DEFAULT '[]',
            status TEXT NOT NULL,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS sessions (
            session_id TEXT PRIMARY KEY,
            shop_id TEXT NOT NULL REFERENCES shops(shop_id),
            customer_id INTEGER REFERENCES customers(id),
            phone_e164 TEXT,
            channel TEXT NOT NULL,
            version_id TEXT NOT NULL,
            state_json TEXT DEFAULT '{}',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP,
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS messages (
            id INTEGER PRIMARY KEY,
            shop_id TEXT NOT NULL REFERENCES shops(shop_id),
            session_id TEXT NOT NULL REFERENCES sessions(session_id),
            role TEXT NOT NULL,
            text TEXT,
            media_ids_json TEXT DEFAULT '[]',
            channel_meta_json TEXT DEFAULT '{}',
            trace_id TEXT,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS media (
            media_id TEXT PRIMARY KEY,
            shop_id TEXT,
            session_id TEXT,
            kind TEXT NOT NULL,
            path TEXT NOT NULL,
            mime TEXT,
            exif_stripped INTEGER DEFAULT 1,
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS carts (
            cart_id TEXT PRIMARY KEY,
            shop_id TEXT NOT NULL REFERENCES shops(shop_id),
            customer_id INTEGER REFERENCES customers(id),
            session_id TEXT,
            items_json TEXT DEFAULT '[]',
            updated_at TEXT DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS handoffs (
            id INTEGER PRIMARY KEY,
            shop_id TEXT NOT NULL REFERENCES shops(shop_id),
            session_id TEXT NOT NULL,
            reason TEXT NOT NULL,
            summary TEXT,
            payload_json TEXT,
            status TEXT DEFAULT 'open',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS sms_outbox (
            id INTEGER PRIMARY KEY,
            shop_id TEXT NOT NULL REFERENCES shops(shop_id),
            session_id TEXT,
            order_id TEXT,
            to_phone TEXT NOT NULL,
            from_phone TEXT,
            body TEXT NOT NULL,
            status TEXT DEFAULT 'queued',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS audit_logs (
            id INTEGER PRIMARY KEY,
            shop_id TEXT,
            trace_id TEXT NOT NULL,
            session_id TEXT,
            event_type TEXT NOT NULL,
            payload_redacted TEXT,
            version_id TEXT,
            ts TEXT DEFAULT CURRENT_TIMESTAMP
        );

        CREATE TABLE IF NOT EXISTS agent_versions (
            version_id TEXT PRIMARY KEY,
            bundle_json TEXT NOT NULL,
            status TEXT DEFAULT 'live',
            created_at TEXT DEFAULT CURRENT_TIMESTAMP
        );
        """
    )


def dumps(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False)


def loads(s: str | None, default: Any = None) -> Any:
    if not s:
        return default if default is not None else {}
    return json.loads(s)
