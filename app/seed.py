"""Seed multi-shop realistic data + download free real product photos."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
from PIL import Image, ImageDraw

from app.config import CATALOG_IMG_DIR, DATA_DIR, DB_PATH, KNOWLEDGE_DIR, get_settings
from app.db import dumps, get_db, init_schema

# Free Unsplash CDN images — keys must match the real product color in the photo
IMAGE_SOURCES = {
    # Black Nike Zoom (white midsole) — verified black upper
    "sneaker-black": "https://images.unsplash.com/photo-1605348532760-6753d2c43329?auto=format&fit=crop&w=800&q=80",
    # Red Nike Free / red upper
    "sneaker-red": "https://images.unsplash.com/photo-1542291026-7eec264c27ff?auto=format&fit=crop&w=800&q=80",
    # Blue Nike Air Max
    "sneaker-blue": "https://images.unsplash.com/photo-1515955656352-a1fa3ffcd111?auto=format&fit=crop&w=800&q=80",
    # Neon/volt green Nike SuperRep
    "sneaker-green": "https://images.unsplash.com/photo-1606107557195-0e29a4b5b4aa?auto=format&fit=crop&w=800&q=80",
    # Black AF1 side angle (black variants only)
    "sneaker-side": "https://images.unsplash.com/photo-1543508282-6319a3e2621f?auto=format&fit=crop&w=800&q=80",
    "tee-white": "https://images.unsplash.com/photo-1521572163474-6864f9cf17ab?auto=format&fit=crop&w=800&q=80",
    "tee-black": "https://images.unsplash.com/photo-1583743814966-8936f5b7be1a?auto=format&fit=crop&w=800&q=80",
    "tee-navy": "https://images.unsplash.com/photo-1618354691373-d851c5c3a990?auto=format&fit=crop&w=800&q=80",
    "chino-beige": "https://images.unsplash.com/photo-1473966968600-fa801b869a1a?auto=format&fit=crop&w=800&q=80",
    "chino-navy": "https://images.unsplash.com/photo-1624378439575-d8705ad7ae80?auto=format&fit=crop&w=800&q=80",
    "blazer-navy": "https://images.unsplash.com/photo-1594938298603-c8148c4dae35?auto=format&fit=crop&w=800&q=80",
    "blazer-black": "https://images.unsplash.com/photo-1507679799987-c73779587ccf?auto=format&fit=crop&w=800&q=80",
    # Simple canvas tote (not luxury quilted GG bags — those confuse "like this?" demos)
    "tote-beige": "https://images.unsplash.com/photo-1544816155-12df9643f363?auto=format&fit=crop&w=800&q=80",
    # Generated card preferred for black (Unsplash often serves designer bags for "tote")
    "tote-black": "https://images.unsplash.com/photo-1544816155-12df9643f363?auto=format&fit=crop&w=800&q=80",
    # Brown suede court sneaker (Pulse) — distinct from Aura Runner colors
    "lookalike": "https://images.unsplash.com/photo-1549298916-b41d501d3772?auto=format&fit=crop&w=800&q=80",
    # second shop (home)
    "lamp": "https://images.unsplash.com/photo-1507473885765-e6ed057f782c?auto=format&fit=crop&w=800&q=80",
    "vase": "https://images.unsplash.com/photo-1578500494198-246f612d3b3d?auto=format&fit=crop&w=800&q=80",
    "chair": "https://images.unsplash.com/photo-1567538096630-e0c55bd6374c?auto=format&fit=crop&w=800&q=80",
    "candle": "https://images.unsplash.com/photo-1603006905003-be475563bc59?auto=format&fit=crop&w=800&q=80",
}


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _fallback_image(path: Path, label: str, color: tuple[int, int, int]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    img = Image.new("RGB", (800, 800), color)
    draw = ImageDraw.Draw(img)
    draw.rectangle([40, 40, 760, 760], outline=(255, 255, 255), width=6)
    draw.text((70, 380), label[:40], fill=(255, 255, 255))
    img.save(path, format="JPEG", quality=88)


def _tote_card_image(path: Path, *, color_name: str, fill: tuple[int, int, int], bg: tuple[int, int, int]) -> None:
    """Catalog tote that cannot be confused with a customer luxury-bag upload."""
    path.parent.mkdir(parents=True, exist_ok=True)
    img = Image.new("RGB", (800, 800), bg)
    draw = ImageDraw.Draw(img)
    # bag body
    draw.rounded_rectangle([220, 260, 580, 640], radius=28, fill=fill, outline=(255, 255, 255), width=4)
    # handles
    draw.arc([260, 160, 400, 320], start=200, end=340, fill=(255, 255, 255), width=14)
    draw.arc([400, 160, 540, 320], start=200, end=340, fill=(255, 255, 255), width=14)
    draw.text((250, 680), f"Aura City Tote · {color_name}", fill=(255, 255, 255))
    img.save(path, format="JPEG", quality=90)


# Bump when swapping Unsplash URLs so stale mismatched files are replaced
IMAGE_CACHE_TAG = "color-correct-v6-pulse-brown"


def download_images(*, force_keys: set[str] | None = None) -> dict[str, Path]:
    out_dir = CATALOG_IMG_DIR
    out_dir.mkdir(parents=True, exist_ok=True)
    mapping: dict[str, Path] = {}
    colors = {
        "sneaker-black": (30, 30, 30),
        "sneaker-red": (170, 40, 40),
        "sneaker-blue": (40, 80, 160),
        "sneaker-green": (40, 120, 60),
        "sneaker-side": (20, 20, 20),
        "tee-white": (230, 230, 230),
        "tee-black": (20, 20, 20),
        "tee-navy": (20, 40, 80),
        "chino-beige": (200, 180, 140),
        "chino-navy": (30, 45, 90),
        "blazer-navy": (25, 35, 70),
        "blazer-black": (15, 15, 15),
        "tote-beige": (210, 190, 150),
        "tote-black": (25, 25, 25),
        "lookalike": (140, 90, 40),
        "lamp": (220, 200, 160),
        "vase": (180, 160, 150),
        "chair": (140, 100, 70),
        "candle": (240, 230, 210),
    }
    tag_file = out_dir / f".image_cache_{IMAGE_CACHE_TAG}"
    force: set[str] = set(force_keys or ())
    if not tag_file.exists():
        force |= {
            "sneaker-black",
            "sneaker-red",
            "sneaker-blue",
            "sneaker-green",
            "sneaker-side",
            "lookalike",
            "tote-black",
            "tote-beige",
        }
        # Orphan *-front/*-side copies poisoned byte-hash matching (same bytes, wrong names)
        for orphan in out_dir.glob("*.jpg"):
            stem = orphan.stem
            if stem in IMAGE_SOURCES or stem.startswith("v-"):
                continue
            if stem.endswith("-front") or stem.endswith("-side") or stem.startswith("pulse-"):
                try:
                    orphan.unlink()
                except OSError:
                    pass
    # Always ship branded tote cards (never Unsplash luxury bags that look like customer uploads)
    for tote_key, color_name, fill, bg in (
        ("tote-black", "Black", (28, 28, 28), (48, 48, 52)),
        ("tote-beige", "Beige", (210, 190, 150), (120, 110, 95)),
    ):
        dest = out_dir / f"{tote_key}.jpg"
        mapping[tote_key] = dest
        if tote_key in force or not dest.exists() or dest.stat().st_size < 5_000 or not tag_file.exists():
            _tote_card_image(dest, color_name=color_name, fill=fill, bg=bg)
            print("tote-card", tote_key)

    with httpx.Client(timeout=30.0, follow_redirects=True) as client:
        for key, url in IMAGE_SOURCES.items():
            if key.startswith("tote-"):
                continue  # handled above
            dest = out_dir / f"{key}.jpg"
            mapping[key] = dest
            if key in force and dest.exists():
                try:
                    dest.unlink()
                except OSError:
                    pass
            if dest.exists() and dest.stat().st_size > 10_000 and key not in force:
                continue
            try:
                r = client.get(url, headers={"User-Agent": "ShopBotSeed/1.0"})
                ok_img = (
                    r.status_code == 200
                    and len(r.content) > 12_000
                    and r.content[:3] == b"\xff\xd8\xff"
                )
                if ok_img:
                    dest.write_bytes(r.content)
                    Image.open(dest).verify()
                    print("downloaded", key, dest.stat().st_size)
                else:
                    _fallback_image(dest, key.replace("-", " ").title(), colors.get(key, (80, 80, 80)))
                    print("fallback", key, "status", r.status_code, "len", len(r.content))
            except Exception as e:
                _fallback_image(dest, key.replace("-", " ").title(), colors.get(key, (80, 80, 80)))
                print("fallback", key, e)
    try:
        tag_file.write_text(IMAGE_CACHE_TAG, encoding="utf-8")
    except OSError:
        pass
    return mapping


def _clear(conn) -> None:
    tables = [
        "audit_logs",
        "sms_outbox",
        "handoffs",
        "carts",
        "messages",
        "media",
        "sessions",
        "return_requests",
        "refunds",
        "shipments",
        "order_lines",
        "orders",
        "lookbooks",
        "product_images",
        "variants",
        "products",
        "addresses",
        "customers",
        "agent_versions",
        "shops",
    ]
    for t in tables:
        conn.execute(f"DELETE FROM {t}")


def _rel(path: Path) -> str:
    return str(path.relative_to(DATA_DIR)).replace("\\", "/")


def seed(force: bool = False) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    CATALOG_IMG_DIR.mkdir(parents=True, exist_ok=True)
    KNOWLEDGE_DIR.mkdir(parents=True, exist_ok=True)
    settings = get_settings()

    # If old schema without shops, rebuild
    need_rebuild = force
    if DB_PATH.exists() and not force:
        with get_db() as conn:
            cols = {r[1] for r in conn.execute("PRAGMA table_info(customers)").fetchall()}
            if "shop_id" not in cols:
                need_rebuild = True
            else:
                n = conn.execute("SELECT COUNT(*) AS c FROM shops").fetchone()["c"]
                if n:
                    # still refresh images if missing
                    download_images()
                    return

    if need_rebuild and DB_PATH.exists():
        DB_PATH.unlink()

    imgs = download_images()

    with get_db() as conn:
        init_schema(conn)
        if need_rebuild:
            _clear(conn)

        # -------- Shop 1: Aura apparel --------
        conn.execute(
            """INSERT INTO shops (shop_id, name, brand_voice, currency, refund_limit, return_days_standard,
               return_days_loyalty, support_phone, support_email, channels_json)
               VALUES (?,?,?,?,?,?,?,?,?,?)""",
            (
                "aura",
                "Aura Shop",
                "warm, concise, fashion-aware",
                "USD",
                100,
                30,
                45,
                "+15550001111",
                "help@aurashop.example",
                dumps(["whatsapp", "sms", "voice"]),
            ),
        )

        # -------- Shop 2: Nordic Home --------
        conn.execute(
            """INSERT INTO shops (shop_id, name, brand_voice, currency, refund_limit, return_days_standard,
               return_days_loyalty, support_phone, support_email, channels_json)
               VALUES (?,?,?,?,?,?,?,?,?,?)""",
            (
                "nordic",
                "Nordic Home",
                "calm, design-focused, precise",
                "USD",
                150,
                14,
                30,
                "+15550002222",
                "care@nordichome.example",
                dumps(["whatsapp", "sms", "voice"]),
            ),
        )

        # Aura customers
        conn.execute(
            "INSERT INTO customers (id, shop_id, phone_e164, name, language_pref, loyalty_tier, email, style_profile_json) VALUES (?,?,?,?,?,?,?,?)",
            (1, "aura", "+15551230001", "Sara Haddad", "en", "loyalty", "sara@example.com", dumps({"sizes": {"shoes": "38", "top": "M"}, "favorite_colors": ["black", "navy"], "budget_max": 120})),
        )
        conn.execute(
            "INSERT INTO customers (id, shop_id, phone_e164, name, language_pref, loyalty_tier, email, style_profile_json) VALUES (?,?,?,?,?,?,?,?)",
            (2, "aura", "+15551230002", "Omar Khalil", "en", "standard", "omar@example.com", dumps({"sizes": {"shoes": "42"}, "favorite_colors": ["blue"], "budget_max": 80})),
        )
        conn.execute("INSERT INTO addresses (id, shop_id, customer_id, line1, city, country, is_default) VALUES (1,'aura',1,'12 Cedar St','Beirut','LB',1)")
        conn.execute("INSERT INTO addresses (id, shop_id, customer_id, line1, city, country, is_default) VALUES (2,'aura',2,'88 Palm Ave','Dubai','AE',1)")

        # Nordic customer
        conn.execute(
            "INSERT INTO customers (id, shop_id, phone_e164, name, language_pref, loyalty_tier, email, style_profile_json) VALUES (?,?,?,?,?,?,?,?)",
            (3, "nordic", "+15551230003", "Lina Bergman", "en", "loyalty", "lina@example.com", dumps({"favorite_colors": ["beige", "white"], "budget_max": 400})),
        )
        conn.execute("INSERT INTO addresses (id, shop_id, customer_id, line1, city, country, is_default) VALUES (3,'nordic',3,'4 Fjord Road','Stockholm','SE',1)")

        aura_products = [
            ("aura-p-sneaker", "aura", "Aura Runner Sneaker", "Aura", "shoes",
             "Lightweight mesh runner with cushioned sole. Everyday comfort for city walks and light training.",
             "casual,sport", "unisex", "mesh, rubber", "Wipe clean; air dry."),
            ("aura-p-tee", "aura", "Aura Soft Tee", "Aura", "tops",
             "Midweight cotton crew neck. Soft hand-feel, pre-shrunk.",
             "casual,work", "unisex", "100% cotton", "Machine wash cold."),
            ("aura-p-chino", "aura", "Aura Slim Chino", "Aura", "bottoms",
             "Stretch cotton chino with tapered leg and clean front.",
             "casual,work", "unisex", "cotton-stretch", "Machine wash; low iron."),
            ("aura-p-blazer", "aura", "Aura Night Blazer", "Aura", "outerwear",
             "Tailored soft-structure blazer for evening and office.",
             "formal,work", "unisex", "wool-blend", "Dry clean recommended."),
            ("aura-p-tote", "aura", "Aura City Tote", "Aura", "bags",
             "Structured canvas tote with interior pocket; daily carry.",
             "casual,work", "unisex", "canvas", "Spot clean."),
            ("aura-p-pulse", "aura", "Pulse Court Sneaker", "Pulse", "shoes",
             "Brown suede-style court sneaker from Pulse — casual everyday silhouette.",
             "casual,sport", "unisex", "suede-mesh", "Wipe clean; brush suede dry."),
        ]
        for p in aura_products:
            conn.execute(
                "INSERT INTO products (product_id, shop_id, name, brand, category, description, occasion_tags, department, materials, care_notes) VALUES (?,?,?,?,?,?,?,?,?,?)",
                p,
            )

        aura_variants = [
            ("aura-v-snk-blk-38", "aura", "aura-p-sneaker", "AURA-SNK-BLK-38", "black", "38", "mesh", 79.0, 12, "890100100138", "sneaker-black"),
            ("aura-v-snk-blk-42", "aura", "aura-p-sneaker", "AURA-SNK-BLK-42", "black", "42", "mesh", 79.0, 8, "890100100142", "sneaker-black"),
            ("aura-v-snk-red-38", "aura", "aura-p-sneaker", "AURA-SNK-RED-38", "red", "38", "mesh", 79.0, 5, "890100100238", "sneaker-red"),
            ("aura-v-snk-grn-42", "aura", "aura-p-sneaker", "AURA-SNK-GRN-42", "green", "42", "mesh", 79.0, 0, "890100100342", "sneaker-green"),
            ("aura-v-snk-blu-42", "aura", "aura-p-sneaker", "AURA-SNK-BLU-42", "blue", "42", "mesh", 79.0, 10, "890100100442", "sneaker-blue"),
            ("aura-v-tee-wht-m", "aura", "aura-p-tee", "AURA-TEE-WHT-M", "white", "M", "cotton", 29.0, 20, "890200200101", "tee-white"),
            ("aura-v-tee-blk-m", "aura", "aura-p-tee", "AURA-TEE-BLK-M", "black", "M", "cotton", 29.0, 15, "890200200201", "tee-black"),
            ("aura-v-tee-nav-l", "aura", "aura-p-tee", "AURA-TEE-NAV-L", "navy", "L", "cotton", 29.0, 9, "890200200301", "tee-navy"),
            ("aura-v-chn-bei-32", "aura", "aura-p-chino", "AURA-CHN-BEI-32", "beige", "32", "cotton-stretch", 59.0, 7, "890300300101", "chino-beige"),
            ("aura-v-chn-nav-32", "aura", "aura-p-chino", "AURA-CHN-NAV-32", "navy", "32", "cotton-stretch", 59.0, 11, "890300300201", "chino-navy"),
            ("aura-v-blz-nav-m", "aura", "aura-p-blazer", "AURA-BLZ-NAV-M", "navy", "M", "wool-blend", 149.0, 3, "890400400101", "blazer-navy"),
            ("aura-v-blz-blk-m", "aura", "aura-p-blazer", "AURA-BLZ-BLK-M", "black", "M", "wool-blend", 149.0, 2, "890400400201", "blazer-black"),
            ("aura-v-tot-bei", "aura", "aura-p-tote", "AURA-TOT-BEI", "beige", "OS", "canvas", 49.0, 14, "890500500101", "tote-beige"),
            ("aura-v-tot-blk", "aura", "aura-p-tote", "AURA-TOT-BLK", "black", "OS", "canvas", 49.0, 10, "890500500201", "tote-black"),
            ("aura-v-pls-brn-42", "aura", "aura-p-pulse", "PULSE-BRN-42", "brown", "42", "suede-mesh", 69.0, 6, "890600600142", "lookalike"),
        ]
        for vid, shop, pid, sku, color, size, material, price, stock, barcode, img_key in aura_variants:
            conn.execute(
                "INSERT INTO variants (variant_id, shop_id, product_id, sku, color, size, material, price, currency, stock_qty, barcode) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (vid, shop, pid, sku, color, size, material, price, "USD", stock, barcode),
            )
            img_path = imgs[img_key]
            conn.execute(
                "INSERT INTO product_images (image_id, shop_id, product_id, variant_id, angle, path, is_primary, color_hint, tags, source_url) VALUES (?,?,?,?,?,?,?,?,?,?)",
                (f"img-{vid}-front", shop, pid, vid, "front", _rel(img_path), 1, color, f"{color},{pid}", IMAGE_SOURCES.get(img_key, "")),
            )
            # Side angle is a black shoe — only attach to black variants
            if pid == "aura-p-sneaker" and color == "black":
                side = imgs["sneaker-side"]
                conn.execute(
                    "INSERT INTO product_images (image_id, shop_id, product_id, variant_id, angle, path, is_primary, color_hint, tags, source_url) VALUES (?,?,?,?,?,?,?,?,?,?)",
                    (f"img-{vid}-side", shop, pid, vid, "side", _rel(side), 0, color, f"{color},side", IMAGE_SOURCES["sneaker-side"]),
                )

        conn.execute(
            "INSERT INTO lookbooks (lookbook_id, shop_id, title, occasion, description, variant_ids_json) VALUES (?,?,?,?,?,?)",
            ("aura-lb-casual", "aura", "Casual Friday", "casual", "Tee + chino + sneakers + tote",
             dumps(["aura-v-tee-wht-m", "aura-v-chn-bei-32", "aura-v-snk-blk-42", "aura-v-tot-bei"])),
        )
        conn.execute(
            "INSERT INTO lookbooks (lookbook_id, shop_id, title, occasion, description, variant_ids_json) VALUES (?,?,?,?,?,?)",
            ("aura-lb-evening", "aura", "Evening Smart", "formal", "Blazer + chino + dark sneakers",
             dumps(["aura-v-blz-nav-m", "aura-v-chn-nav-32", "aura-v-snk-blk-42"])),
        )

        now = _utcnow()
        # Orders Aura
        conn.execute(
            "INSERT INTO orders (order_id, shop_id, customer_id, status, placed_at, total, currency, shipping_address_id) VALUES (?,?,?,?,?,?,?,?)",
            ("48213", "aura", 1, "shipped", (now - timedelta(days=3)).isoformat(), 108.0, "USD", 1),
        )
        conn.execute("INSERT INTO order_lines (shop_id, order_id, variant_id, qty, unit_price) VALUES ('aura','48213','aura-v-snk-blk-38',1,79.0)")
        conn.execute("INSERT INTO order_lines (shop_id, order_id, variant_id, qty, unit_price) VALUES ('aura','48213','aura-v-tee-blk-m',1,29.0)")
        conn.execute(
            "INSERT INTO shipments (shop_id, order_id, carrier, tracking, status, eta, last_event_at, last_event_text) VALUES (?,?,?,?,?,?,?,?)",
            ("aura", "48213", "FastShip", "FS998877", "out_for_delivery", (now + timedelta(days=1)).date().isoformat(), now.isoformat(), "Order 48213 left the hub today"),
        )

        # 149 + 59 + 79 = 287 — catalog prices stay consistent for refund demos
        conn.execute(
            "INSERT INTO orders (order_id, shop_id, customer_id, status, placed_at, total, currency, shipping_address_id) VALUES (?,?,?,?,?,?,?,?)",
            ("55101", "aura", 2, "delivered", (now - timedelta(days=10)).isoformat(), 287.0, "USD", 2),
        )
        conn.execute("INSERT INTO order_lines (shop_id, order_id, variant_id, qty, unit_price) VALUES ('aura','55101','aura-v-blz-nav-m',1,149.0)")
        conn.execute("INSERT INTO order_lines (shop_id, order_id, variant_id, qty, unit_price) VALUES ('aura','55101','aura-v-chn-nav-32',1,59.0)")
        conn.execute("INSERT INTO order_lines (shop_id, order_id, variant_id, qty, unit_price) VALUES ('aura','55101','aura-v-snk-blu-42',1,79.0)")
        conn.execute(
            "INSERT INTO shipments (shop_id, order_id, carrier, tracking, status, eta, last_event_at, last_event_text) VALUES (?,?,?,?,?,?,?,?)",
            ("aura", "55101", "FastShip", "FS112233", "delivered", (now - timedelta(days=5)).date().isoformat(), (now - timedelta(days=5)).isoformat(), "Delivered to building lobby"),
        )
        conn.execute(
            "INSERT INTO refunds (shop_id, order_id, amount, status, reason, requested_at, approved_by, idempotency_key) VALUES (?,?,?,?,?,?,?,?)",
            ("aura", "55101", 40.0, "processed", "partial goodwill", (now - timedelta(days=2)).isoformat(), "system", "ref-55101-40"),
        )

        # Confirmed / not yet shipped — address changes still allowed; no shipment row yet
        conn.execute(
            "INSERT INTO orders (order_id, shop_id, customer_id, status, placed_at, total, currency, shipping_address_id) VALUES (?,?,?,?,?,?,?,?)",
            ("66002", "aura", 1, "confirmed", (now - timedelta(hours=6)).isoformat(), 59.0, "USD", 1),
        )
        conn.execute("INSERT INTO order_lines (shop_id, order_id, variant_id, qty, unit_price) VALUES ('aura','66002','aura-v-chn-bei-32',1,59.0)")

        # Omar's second order — every demo account has 2 orders
        conn.execute(
            "INSERT INTO orders (order_id, shop_id, customer_id, status, placed_at, total, currency, shipping_address_id) VALUES (?,?,?,?,?,?,?,?)",
            ("55102", "aura", 2, "shipped", (now - timedelta(days=1)).isoformat(), 49.0, "USD", 2),
        )
        conn.execute("INSERT INTO order_lines (shop_id, order_id, variant_id, qty, unit_price) VALUES ('aura','55102','aura-v-tot-blk',1,49.0)")
        conn.execute(
            "INSERT INTO shipments (shop_id, order_id, carrier, tracking, status, eta, last_event_at, last_event_text) VALUES (?,?,?,?,?,?,?,?)",
            ("aura", "55102", "FastShip", "FS445566", "in_transit", (now + timedelta(days=2)).date().isoformat(), now.isoformat(), "Order 55102 is in transit"),
        )

        # Nordic catalog
        nordic_products = [
            ("nordic-p-lamp", "nordic", "Arc Desk Lamp", "Nordic Home", "lighting",
             "Adjustable brushed-steel desk lamp with warm LED. Dimmer included.",
             "work,casual", "home", "steel, LED", "Wipe with dry cloth."),
            ("nordic-p-vase", "nordic", "Stoneware Vase", "Nordic Home", "decor",
             "Hand-glazed stoneware vase, matte finish. 28cm height.",
             "casual", "home", "stoneware", "Hand wash."),
            ("nordic-p-chair", "nordic", "Oak Lounge Chair", "Nordic Home", "furniture",
             "Solid oak frame with linen seat cushion. Flat-pack hardware included.",
             "casual", "home", "oak, linen", "Vacuum cushion; oil wood yearly."),
            ("nordic-p-candle", "nordic", "Cedar Soy Candle", "Nordic Home", "decor",
             "Soy wax candle, cedar & amber scent, 45h burn time.",
             "casual", "home", "soy wax", "Trim wick; never leave unattended."),
        ]
        for p in nordic_products:
            conn.execute(
                "INSERT INTO products (product_id, shop_id, name, brand, category, description, occasion_tags, department, materials, care_notes) VALUES (?,?,?,?,?,?,?,?,?,?)",
                p,
            )
        nordic_variants = [
            ("nordic-v-lamp-blk", "nordic", "nordic-p-lamp", "NH-LAMP-BLK", "black", "OS", "steel", 89.0, 14, "770100100101", "lamp"),
            ("nordic-v-vase-bei", "nordic", "nordic-p-vase", "NH-VASE-BEI", "beige", "OS", "stoneware", 45.0, 22, "770200200101", "vase"),
            ("nordic-v-chair-oak", "nordic", "nordic-p-chair", "NH-CHAIR-OAK", "oak", "OS", "oak", 320.0, 4, "770300300101", "chair"),
            ("nordic-v-candle", "nordic", "nordic-p-candle", "NH-CANDLE-CED", "cream", "OS", "soy", 28.0, 40, "770400400101", "candle"),
        ]
        for vid, shop, pid, sku, color, size, material, price, stock, barcode, img_key in nordic_variants:
            conn.execute(
                "INSERT INTO variants (variant_id, shop_id, product_id, sku, color, size, material, price, currency, stock_qty, barcode) VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                (vid, shop, pid, sku, color, size, material, price, "USD", stock, barcode),
            )
            conn.execute(
                "INSERT INTO product_images (image_id, shop_id, product_id, variant_id, angle, path, is_primary, color_hint, tags, source_url) VALUES (?,?,?,?,?,?,?,?,?,?)",
                (f"img-{vid}", shop, pid, vid, "front", _rel(imgs[img_key]), 1, color, pid, IMAGE_SOURCES[img_key]),
            )

        conn.execute(
            "INSERT INTO orders (order_id, shop_id, customer_id, status, placed_at, total, currency, shipping_address_id) VALUES (?,?,?,?,?,?,?,?)",
            ("NH9001", "nordic", 3, "shipped", (now - timedelta(days=2)).isoformat(), 365.0, "USD", 3),
        )
        conn.execute("INSERT INTO order_lines (shop_id, order_id, variant_id, qty, unit_price) VALUES ('nordic','NH9001','nordic-v-chair-oak',1,320.0)")
        conn.execute("INSERT INTO order_lines (shop_id, order_id, variant_id, qty, unit_price) VALUES ('nordic','NH9001','nordic-v-vase-bei',1,45.0)")
        conn.execute(
            "INSERT INTO shipments (shop_id, order_id, carrier, tracking, status, eta, last_event_at, last_event_text) VALUES (?,?,?,?,?,?,?,?)",
            ("nordic", "NH9001", "NordParcel", "NP556677", "in_transit", (now + timedelta(days=2)).date().isoformat(), now.isoformat(), "Parcel cleared customs"),
        )
        # Lina's second order — every demo account has 2 orders
        conn.execute(
            "INSERT INTO orders (order_id, shop_id, customer_id, status, placed_at, total, currency, shipping_address_id) VALUES (?,?,?,?,?,?,?,?)",
            ("NH9002", "nordic", 3, "confirmed", (now - timedelta(hours=8)).isoformat(), 89.0, "USD", 3),
        )
        conn.execute("INSERT INTO order_lines (shop_id, order_id, variant_id, qty, unit_price) VALUES ('nordic','NH9002','nordic-v-lamp-blk',1,89.0)")

        bundle = {
            "version_id": settings.shopbot_version,
            "service": "multi-shop",
            "shops": ["aura", "nordic"],
            "models": {"text": "heuristic+optional-llm", "vision": "heuristic+optional-gemini"},
        }
        conn.execute("UPDATE agent_versions SET status='retired' WHERE status='live'")
        conn.execute(
            "INSERT OR REPLACE INTO agent_versions (version_id, bundle_json, status) VALUES (?,?,?)",
            (settings.shopbot_version, dumps(bundle), "live"),
        )

    # Per-shop policy docs
    aura_pol = KNOWLEDGE_DIR / "aura"
    nordic_pol = KNOWLEDGE_DIR / "nordic"
    aura_pol.mkdir(parents=True, exist_ok=True)
    nordic_pol.mkdir(parents=True, exist_ok=True)
    (aura_pol / "returns.md").write_text(
        "# Aura Returns\n\n- Standard: **30 days** from delivery.\n- Loyalty: **45 days**.\n- Damaged items: send photos.\n- Refunds over auto-limit need a human.\n\n"
        "## FAQ\n\n"
        "- How many days can I return? Standard customers get 30 days from delivery; loyalty customers get 45 days.\n"
        "- How much time / duration can I return an order? Standard return window is 30 days from delivery (45 for loyalty).\n"
        "- Could I still return after 40 days? Loyalty members can still be eligible within 45 days if item condition rules are met.\n",
        encoding="utf-8",
    )
    (aura_pol / "cancel.md").write_text(
        "# Aura Cancel\n\n"
        "- You can cancel an order any time **before it ships** (before carrier handoff).\n"
        "- After the order is shipping, out for delivery, or delivered, cancel is no longer available.\n\n"
        "## FAQ\n\n"
        "- How long can I cancel an order? You can cancel any time before the order ships / is handed to the carrier.\n"
        "- Can I cancel after shipping starts? No — once it is shipping or delivered, cancel is locked.\n",
        encoding="utf-8",
    )
    (aura_pol / "shipping.md").write_text(
        "# Aura Shipping\n\n- 3–5 business days standard.\n- Address changes only before shipped.\n- SMS updates available on request.\n",
        encoding="utf-8",
    )
    (nordic_pol / "returns.md").write_text(
        "# Nordic Home Returns\n\n- Standard: **14 days**.\n- Loyalty: **30 days**.\n- Furniture: original packaging preferred.\n- Refunds over $150 need approval.\n",
        encoding="utf-8",
    )
    (nordic_pol / "shipping.md").write_text(
        "# Nordic Home Shipping\n\n- Furniture may ship separately.\n- White-glove delivery available on request via human handoff.\n",
        encoding="utf-8",
    )


if __name__ == "__main__":
    seed(force=True)
    print("Seed complete with shops aura + nordic")
