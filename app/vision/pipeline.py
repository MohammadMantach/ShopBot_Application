"""Visual commerce + style engine — exact/variant/similar, outbound photos, top 3-4 outfits."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from PIL import Image

from app.config import CATALOG_IMG_DIR, DATA_DIR, catalog_media_url, get_settings
from app.rules.policy import channel_image_budget
from app.tools import shop_api

COLORS = ["black", "red", "green", "blue", "white", "navy", "beige", "brown", "gray", "oak", "cream"]

CATEGORY_HINTS = {
    "shoes": (
        "sneaker",
        "shoe",
        "shoes",
        "runner",
        "trainer",
        "footwear",
        "boot",
        "loafer",
        "حذاء",
        "احذية",
        "أحذية",
        "صباط",
        "سباط",
        "كندرة",
        "جزم",
        "جزمة",
        "جزمين",
        "sobbat",
        "sabat",
        "sababit",
        "jazme",
        "jazmen",
        "jazma",
        "7eza",
        "hezaa",
        "kundara",
    ),
    "tops": ("tee", "t-shirt", "tshirt", "shirt", "top", "hoodie", "تيشيرت", "قميص"),
    "bottoms": ("chino", "pant", "trouser", "jean", "jogger", "بنطلون"),
    "outerwear": (
        "blazer",
        "jacket",
        "coat",
        "suit",
        "suits",
        "suite",
        "suites",
        "outerwear",
        "كباب",
        "كابوط",
        "جاكيت",
        "kabbout",
    ),
    "bags": (
        "tote",
        "bag",
        "backpack",
        "purse",
        "wallet",
        "jzden",
        "jzdan",
        "jazden",
        "jazdan",
        "جزدان",
        "محفظة",
        "شنطة",
        "حقيبة",
    ),
    "lighting": ("lamp", "light", "lighting"),
    "furniture": ("chair", "sofa", "table", "furniture"),
    "decor": ("vase", "candle", "decor"),
}

FOOTWEAR_MARKERS = (
    "sneaker",
    "shoe",
    "shoes",
    "runner",
    "trainer",
    "footwear",
    "boot",
    "loafer",
    "حذاء",
    "احذية",
    "أحذية",
    "صباط",
    "سباط",
    "كندرة",
    "جزمة",
    "جزم",
    "جزمين",
    "sobbat",
    "sabat",
    "sababit",
    "jazma",
    "jazme",
    "jazmen",
    "jizme",
    "kundara",
)

WALLET_MARKERS = (
    "wallet",
    "purse",
    "jzden",
    "jzdan",
    "jazden",
    "jazdan",
    "jizden",
    "jizdan",
    "جزدان",
    "محفظة",
)

# Category pairing for outfit completion
PAIRINGS = {
    "shoes": ["tops", "bottoms", "bags", "outerwear"],
    "tops": ["bottoms", "shoes", "bags", "outerwear"],
    "bottoms": ["tops", "shoes", "bags", "outerwear"],
    "outerwear": ["tops", "bottoms", "shoes"],
    "bags": ["tops", "bottoms", "shoes"],
}


@dataclass
class VisionResult:
    intent: str
    match_type: str | None = None
    text: str = ""
    candidates: list[dict[str, Any]] = field(default_factory=list)
    outbound_images: list[dict[str, Any]] = field(default_factory=list)
    confidence: float = 0.0
    pending_clarify: str | None = None
    style_suggestions: list[dict[str, Any]] = field(default_factory=list)


_BROWSE_MORE_RE = re.compile(
    r"\b(what|anything|something)\s+(else|more)\b|"
    r"\bwhat\s+do\s+you\s+have\s+more\b|"
    r"\b(do\s+you\s+have|got)\s+(anything|something)\s+(else|more)\b|"
    r"\bmore\s+(options?|items?|products?|stuff|things)\b|"
    r"\bshow\s+me\s+more\b|"
    r"\bany\s+other\b|"
    r"\bother\s+(items?|products?|options?)\b|"
    r"\bwhat\s+else\s+(do\s+you\s+have|you\s+got|have\s+you)\b|"
    r"شو\s*كمان|شي\s*تاني|شي\s*ثاني|غيره|غير\s*هيك|كمان\s*شي",
    re.I,
)


_THANKS_CLOSE_RE = re.compile(
    r"^(?:"
    r"(?:ok(?:ay)?[,.\s]+)?(?:thanks|thank you|thx|ty|thankyou|merci|shukran|choukran|شكرا|شكراً|يسلمو)"
    r"(?:[,.\s]+(?:ok|okay|bye|goodbye|so much|a lot))?"
    r"|"
    r"(?:bye|goodbye|see you|cya|that'?s (?:all|it)|all good|nothing else|"
    r"no(?:thing)? (?:else|more)|i'?m good|im good)"
    r")[!?.\s]*$",
    re.I,
)

# Voice ASR / typos that mean footwear
_SHOE_ASR = {
    "choese",
    "choes",
    "chose",
    "choose",
    "cheese",
    "shose",
    "shoess",
    "sheos",
    "shues",
    "shoos",
    "shooz",
    "shoez",
    "shews",
}


def classify_intent(text: str, has_media: bool, state: dict[str, Any]) -> str:
    low = (text or "").lower()
    if has_media and not text.strip():
        return "AMBIGUOUS_PHOTO"
    # Closing / thanks is never a catalog SKU
    if _THANKS_CLOSE_RE.match(low.strip()):
        return "CHITCHAT_CLOSE"
    # "what more?" / "what else do you have?" — browse more of the store, not a product name
    if _BROWSE_MORE_RE.search(low):
        return "BROWSE_MORE"
    if any(w in low for w in ["complete the look", "outfit", "what goes with", "style me"]):
        if any(w in low for w in ["wedding", "formal", "office", "sport", "casual", "evening"]):
            return "OUTFIT_OCCASION"
        return "OUTFIT_COMPLETE"
    if any(w in low for w in ["go with", "match", "compatible", "does this work"]):
        return "STYLE_COMPAT"
    if any(
        w in low
        for w in [
            "cheaper",
            "alternative",
            "instead of",
            "something like",
            "similar",
            "مثل هذا",
            "مثل هاد",
            "زي هيك",
            "مثلو",
        ]
    ):
        return "HAVE_SIMILAR" if any(x in low for x in ("similar", "مثل", "زي")) else "STYLE_SWAP"
    if "lookbook" in low or "look book" in low:
        return "LOOKBOOK"
    if any(w in low for w in ["send photo", "send me photo", "show me", "pictures of", "photos of", "picture of"]):
        return "SEND_PHOTOS_OF"
    if any(
        w in low
        for w in [
            "other color",
            "another color",
            "different color",
            "other colours",
            "another colour",
            "what color",
            "which color",
            "what colours",
            "which colours",
            "come in",
            "available color",
            "available colour",
            "like it but",
            "same but",
        ]
    ):
        return "OTHER_COLORS"
    # Category correction after a bad vision match ("حذاء" / shoe, not the blazer)
    if state.get("last_candidates") and any(m in low for m in FOOTWEAR_MARKERS):
        last_cat = ((state.get("last_candidates") or [{}])[0] or {}).get("category") or ""
        if last_cat and last_cat != "shoes":
            return "SEND_PHOTOS_OF"
    # Pronoun / "see it" after we already discussed a product
    if state.get("last_candidates") and re.search(
        r"\b(and )?(the )?(black|red|blue|green|navy|white|beige|gray|grey)( one)?\b|"
        r"\b(see|show|send|view)\s+(me\s+)?(it|them|this|that)\b|"
        r"\b(i\s+)?(want|wanna|need|like)\s+to\s+(see|view|look)\b|"
        r"\b(can|could)\s+i\s+(see|look)\b|"
        r"\b(that|this)\s+one\b|"
        r"\b(photos?|pictures?|pics?)\s+(of\s+)?(it|them)?\b|"
        r"warjini|farjini|warrini|رجيني|فرجيني|شوف|صور",
        low,
    ):
        return "FOLLOWUP_MEDIA"
    if any(w in low for w in ["more angle", "another angle", "side view"]):
        return "MORE_ANGLES"
    if any(
        w in low
        for w in [
            "do you have",
            "do you sell",
            "have this",
            "sell this",
            "is this available",
            "do u have",
            "هل لديك",
            "عندك",
            "عندكم",
            "في عندك",
            "3ndak",
            "andak",
            "like this",
            "like these",
            "like those",
            "مثل هذا",
            "مثل هاد",
            "مثل هيك",
            "زي هيك",
        ]
    ):
        if _guess_category_from_text(text) or any(
            w in low
            for w in (
                "sneaker",
                "runner",
                "tee",
                "chino",
                "blazer",
                "tote",
                "shoe",
                "shoes",
                "lamp",
                "chair",
                "vase",
                "حذاء",
                "صباط",
                *_SHOE_ASR,
            )
        ):
            return "SEND_PHOTOS_OF"
        return "HAVE_EXACT"
    if any(w in low for w in ["ordered", "my order", "what i ordered", "wrong item", "wrong color"]):
        return "VERIFY_ORDER_ITEM"
    if any(w in low for w in ["damage", "broken", "stained", "torn"]):
        return "DAMAGE_RETURN"
    if any(w in low for w in ["barcode", "qr"]) or re.search(r"\b\d{12,14}\b", low):
        return "BARCODE"
    if has_media:
        return "VISUAL_IDENTIFY"
    if any(m in low for m in FOOTWEAR_MARKERS) or any(
        w in low
        for w in (
            "tee",
            "chino",
            "blazer",
            "jacket",
            "coat",
            "suit",
            "suits",
            "suite",
            "suites",
            "kabbout",
            "kabboot",
            "tote",
            "wallet",
            "jzden",
            "jzdan",
            "jazden",
            "jazdan",
            "جزدان",
            "محفظة",
            "aura",
            "pulse",
            "lamp",
            "chair",
            "vase",
            "candle",
            "jogger",
        )
    ):
        return "SEND_PHOTOS_OF"
    # Any short product-like ask with no media → try catalog (not the help intro)
    if low.strip() and len(low.split()) <= 3 and not _THANKS_CLOSE_RE.match(low.strip()):
        # Skip pure social words
        if not re.search(r"\b(thanks|thank|bye|ok|okay|yes|yeah|sure)\b", low):
            return "SEND_PHOTOS_OF"
    return "VISUAL_IDENTIFY"


def _resolve_product_id_from_text(text: str, state: dict[str, Any]) -> str | None:
    low = (text or "").lower()
    # direct name search
    for token_group in (
        "aura runner",
        "aura sneaker",
        "soft tee",
        "aura tee",
        "slim chino",
        "aura chino",
        "night blazer",
        "aura blazer",
        "city tote",
        "aura tote",
        "pulse court",
        "pulse jogger",
        "pulse sneaker",
        "pulse",
    ):
        if token_group in low:
            rows = shop_api.search_catalog(query=token_group.split()[-1] if len(token_group.split()) > 1 else token_group)
            # prefer best name match
            for r in rows:
                if any(t in (r.get("name") or "").lower() for t in token_group.split()):
                    return r["product_id"]
            if rows:
                return rows[0]["product_id"]
    for token in ("runner", "sneaker", "tee", "chino", "blazer", "tote", "pulse", "jogger"):
        if token in low:
            rows = shop_api.search_catalog(query=token)
            if rows:
                return rows[0]["product_id"]
    last = (state.get("last_candidates") or [None])[0]
    if last:
        return last.get("product_id")
    return None


def _dominant_color_name(image_path: Path) -> str:
    """Dominant product color — ignores near-white/gray studio backgrounds."""
    try:
        img = Image.open(image_path).convert("RGB").resize((48, 48))
        pixels = list(img.getdata())

        def _bucket(rgb: tuple[int, int, int]) -> str:
            r, g, b = rgb
            mx, mn = max(rgb), min(rgb)
            if mx < 55:
                return "black"
            if mn > 210 and (mx - mn) < 35:
                return "bg"  # white/studio backdrop — ignore
            if mn > 170 and (mx - mn) < 25:
                return "bg"
            if b > 100 and b >= r + 15 and b >= g:
                return "blue" if b > 130 else "navy"
            # Brown / tan suede (before red — brown shoes were misread as red)
            if r > 90 and r > g + 20 and r > b + 30 and g > 45 and g < 150 and b < 110:
                return "brown"
            if r > 140 and g < 110 and b < 110 and g < 80:
                return "red"
            if g > 120 and g >= r and g >= b + 10:
                return "green"
            if r > 145 and g > 120 and b < 110:
                return "beige"
            if abs(r - g) < 22 and abs(g - b) < 22:
                if mx < 100:
                    return "black"
                return "bg" if mx > 150 else "gray"
            if mx < 90:
                return "black"
            return "other"

        counts: dict[str, int] = {}
        for px in pixels:
            name = _bucket(px)
            if name in {"bg", "other"}:
                continue
            counts[name] = counts.get(name, 0) + 1
        if not counts:
            # Fallback: whole-image average (old behavior)
            avg = tuple(sum(c[i] for c in pixels) // len(pixels) for i in range(3))
            return _bucket(avg) if _bucket(avg) not in {"bg", "other"} else "black"
        return max(counts, key=counts.get)
    except Exception:
        return "unknown"


def _guess_category_from_text(text: str) -> str | None:
    return _category_from_text_blob(text or "")


def _force_footwear_if_marked(category: str | None, blob: str) -> str | None:
    """Never let a blazer/outerwear win when the customer/photo clearly means shoes."""
    low = (blob or "").lower()
    if any(m in low for m in FOOTWEAR_MARKERS):
        return "shoes"
    return category


def _product_id_for_category(category: str | None) -> str | None:
    cat = (category or "").lower()
    # Map fashion + home categories used across shops
    alias = {
        "shoe": "shoes",
        "shoes": "shoes",
        "sneaker": "shoes",
        "top": "tops",
        "tops": "tops",
        "tee": "tops",
        "bottom": "bottoms",
        "bottoms": "bottoms",
        "outerwear": "outerwear",
        "bag": "bags",
        "bags": "bags",
        "lighting": "lighting",
        "lamp": "lighting",
        "decor": "decor",
        "furniture": "furniture",
        "chair": "furniture",
        "vase": "decor",
        "candle": "decor",
    }.get(cat, cat)
    products = shop_api.products_by_category(alias) if alias else []
    if products:
        return products[0]["product_id"]
    # fallback: any product in shop
    rows = shop_api.search_catalog()
    return rows[0]["product_id"] if rows else None


def _file_sha1(path: Path) -> str | None:
    try:
        return hashlib.sha1(path.read_bytes()).hexdigest()
    except Exception:
        return None


def _ahash64(path: Path) -> int | None:
    """64-bit average hash — survives JPEG recompression from chat uploads."""
    try:
        img = Image.open(path).convert("L").resize((8, 8), Image.Resampling.BILINEAR)
        pixels = list(img.getdata())
        avg = sum(pixels) / len(pixels)
        bits = 0
        for i, p in enumerate(pixels):
            if p >= avg:
                bits |= 1 << i
        return bits
    except Exception:
        return None


def _hamming64(a: int, b: int) -> int:
    return (a ^ b).bit_count()


def _catalog_image_rows() -> list[dict[str, Any]]:
    """Live product_images for the active shop (skip orphan disk files)."""
    from app.db import get_db, rows_to_list
    from app.tenancy import get_shop_id

    with get_db() as conn:
        return rows_to_list(
            conn.execute(
                "SELECT * FROM product_images WHERE shop_id=? ORDER BY is_primary DESC",
                (get_shop_id(),),
            ).fetchall()
        )


def _resolve_catalog_image_hit(img: dict[str, Any], *, source: str, filename: str) -> dict[str, Any] | None:
    variant = shop_api.get_variant(img["variant_id"])
    if not variant:
        return None
    variants = shop_api.variants_for_product(variant["product_id"])
    return {
        "match_type": "exact_match",
        "product_id": variant["product_id"],
        "variant": variant,
        "color": variant.get("color"),
        "confidence": 0.98 if source == "catalog-hash" else 0.94,
        "all_variants": variants,
        "llm": {"source": source, "filename": filename},
    }


def _match_catalog_by_bytes(media_paths: list[Path]) -> dict[str, Any] | None:
    """Match upload to a catalog SKU via SHA1, then perceptual aHash (recompressed chats)."""
    rows = _catalog_image_rows()
    if not rows:
        return None

    # Map only DB-referenced files — orphan sneaker-red-front.jpg etc. must not win
    sha_to_img: dict[str, dict[str, Any]] = {}
    ahash_to_img: list[tuple[int, dict[str, Any], str]] = []
    for img in rows:
        rel = (img.get("path") or "").replace("\\", "/")
        name = Path(rel).name
        fp = DATA_DIR / rel if rel and not Path(rel).is_absolute() else Path(rel)
        if not fp.exists():
            fp = CATALOG_IMG_DIR / name
        if not fp.exists():
            continue
        h = _file_sha1(fp)
        if h and h not in sha_to_img:
            sha_to_img[h] = img
        ah = _ahash64(fp)
        if ah is not None:
            ahash_to_img.append((ah, img, name))

    for path in media_paths:
        if not path or not path.exists():
            continue
        d = _file_sha1(path)
        if d and d in sha_to_img:
            img = sha_to_img[d]
            hit = _resolve_catalog_image_hit(img, source="catalog-hash", filename=Path(img.get("path") or "").name)
            if hit:
                return hit

    def _color_ok(probe_c: str, hint: str) -> bool:
        h = (hint or "").lower().replace("grey", "gray")
        if not h or probe_c in {"unknown", "other"}:
            return True
        if probe_c == h:
            return True
        near = {
            "blue": {"blue", "navy"},
            "navy": {"navy", "blue"},
            "brown": {"brown", "beige", "oak"},
            "beige": {"beige", "brown", "cream"},
            "gray": {"gray", "black"},
            "black": {"black", "gray"},
        }
        return h in near.get(probe_c, {probe_c})

    # Recompressed WhatsApp/browser uploads: near-identical aHash + color agree
    for path in media_paths:
        if not path or not path.exists():
            continue
        probe = _ahash64(path)
        if probe is None:
            continue
        probe_color = _dominant_color_name(path)
        best: tuple[int, dict[str, Any], str] | None = None
        for ah, img, name in ahash_to_img:
            dist = _hamming64(probe, ah)
            if dist > 8:
                continue
            if not _color_ok(probe_color, str(img.get("color_hint") or "")):
                continue
            if best is None or dist < best[0]:
                best = (dist, img, name)
        if best:
            hit = _resolve_catalog_image_hit(best[1], source="catalog-ahash", filename=best[2])
            if hit:
                hit["confidence"] = max(0.88, 0.98 - best[0] * 0.01)
                hit["llm"]["ahash_distance"] = best[0]
                return hit
    return None


def _category_from_text_blob(blob: str) -> str | None:
    low = (blob or "").lower()
    scores: dict[str, int] = {}
    for cat, tokens in CATEGORY_HINTS.items():
        score = sum(1 for t in tokens if t in low)
        if score:
            scores[cat] = score
    if not scores:
        return None
    return max(scores, key=scores.get)


def _normalize_color(raw: str | None, pixel: str | None = None) -> str | None:
    color = (raw or "").lower().replace("grey", "gray").strip()
    ar_map = {
        "أزرق": "blue",
        "ازرق": "blue",
        "كحلي": "navy",
        "أسود": "black",
        "اسود": "black",
        "أحمر": "red",
        "احمر": "red",
        "أبيض": "white",
        "ابيض": "white",
        "أخضر": "green",
        "اخضر": "green",
        "رمادي": "gray",
        "بيج": "beige",
        "بني": "brown",
        "brown": "brown",
        "tan": "brown",
        "cognac": "brown",
    }
    if color in ar_map:
        color = ar_map[color]
    for ar, en in ar_map.items():
        if ar in (raw or ""):
            color = en
            break
    if color in COLORS:
        return color
    for c in COLORS:
        if c in color:
            return c
    if pixel and pixel in COLORS:
        return pixel
    return pixel if pixel and pixel != "unknown" else None


_BAG_MARKS = (
    "handbag",
    "tote",
    "purse",
    "shoulder bag",
    "crossbody",
    "camera bag",
    "quilted",
    "marmont",
    "gucci",
    "gg logo",
    "chain strap",
    "hand bag",
    "bag",
    "جزدان",
    "محفظة",
    "شنطة",
    "حقيبة",
)
_SHOE_BRANDS = ("adidas", "nike", "puma", "reebok", "new balance", "asics", "converse", "vans", "jordan")


def _resolve_visual_category(desc: str, llm_cat: str | None, text: str) -> str | None:
    """Map vision text → shop category. Bags never become blazers; sneakers never become totes."""
    low = (desc or "").lower()
    hinted = _category_from_text_blob(low)
    cat = (llm_cat or "").lower() if llm_cat and llm_cat not in {"other", "unknown"} else None

    shoeish = any(m in low for m in FOOTWEAR_MARKERS) or any(b in low for b in _SHOE_BRANDS)
    bagish = any(b in low for b in _BAG_MARKS) and not shoeish
    # Explicit garment words required for outerwear — a black bag is NOT a blazer
    outer_marks = ("blazer", "jacket", "coat", "suit", "blazer", "كابوط", "جاكيت")
    outerish = any(m in low for m in outer_marks)

    if shoeish:
        return "shoes"
    if bagish:
        return "bags"
    if outerish and not bagish:
        return "outerwear"
    if hinted in {"shoes", "bags", "tops", "bottoms", "outerwear", "lighting", "furniture", "decor"}:
        # Never trust a bare "outerwear" guess without garment words
        if hinted == "outerwear" and not outerish:
            return None
        return hinted
    if cat == "shoes" or cat == "bags":
        return cat
    if cat == "outerwear" and outerish:
        return "outerwear"
    if cat in {"tops", "bottoms", "lighting", "furniture", "decor"}:
        return cat
    # User text naming a category (not the vague "like these")
    from_text = _guess_category_from_text(text or "")
    if from_text and not re.search(r"like these|like this|do you have", text or "", re.I):
        return from_text
    return None


def match_from_media(
    media_paths: list[Path],
    text: str,
    *,
    shoes_default: bool = True,
    force_category: str | None = None,
    skip_vision: bool = False,
) -> dict[str, Any]:
    """Dynamic visual match against the active shop catalog (Gemini when keyed)."""
    hashed = _match_catalog_by_bytes(media_paths)
    if hashed:
        return hashed

    pixel_color = _dominant_color_name(media_paths[0]) if media_paths else None
    category = force_category
    color = None
    llm_meta: dict[str, Any] = {}
    # Skip Gemini when forced / multi fast-path — avoids 2×N model timeouts that freeze chat
    if not force_category and not skip_vision:
        try:
            from app.llm.client import get_llm

            vision = get_llm().vision_describe(
                media_paths,
                "Identify the SINGLE main product in this photo for a fashion catalog match. "
                "If it is a handbag/purse/tote/crossbody → guessed_category=bags (NOT outerwear). "
                "If it is a sneaker/shoe/trainer → guessed_category=shoes (NOT bags). "
                "Never call a bag a blazer/jacket. Never call a shoe a tote. "
                f"User note: {text or 'what is this?'}",
            )
            if vision:
                llm_meta = vision
                color = _normalize_color(vision.get("guessed_color"), pixel_color)
                llm_meta["source"] = "gemini-vision"
                category = _resolve_visual_category(
                    f"{vision.get('description','')} {vision.get('answer','')} {vision.get('brand_cues','')}",
                    vision.get("guessed_category"),
                    text or "",
                )
        except Exception:
            pass

    desc = (
        f"{llm_meta.get('description','')} {llm_meta.get('answer','')} "
        f"{llm_meta.get('brand_cues','')} {text}"
    ).lower()
    if not force_category:
        category = _resolve_visual_category(desc, category, text or "") or category
        # Hard locks from description keywords
        if any(b in desc for b in _SHOE_BRANDS) or any(m in desc for m in FOOTWEAR_MARKERS):
            category = "shoes"
        elif any(b in desc for b in _BAG_MARKS):
            category = "bags"
        # Ambiguous single-photo "like this?" with no cues → shoes (Aura demo default)
        if (
            shoes_default
            and not category
            and media_paths
            and shop_api.search_catalog(category="shoes")
        ):
            if re.search(r"have|مثل|عندك|هل لديك|like this|like these|similar|هذا", text or "", re.I) or not (
                text or ""
            ).strip():
                category = "shoes"

    color = _normalize_color(color, pixel_color) or pixel_color
    if color == "unknown":
        color = None

    if not category:
        # Do NOT fall back to "first product in DB" (that was returning random blazers)
        return {"match_type": "not_found", "confidence": 0.25, "llm": llm_meta, "color": color}

    # Prefer color match across the whole category (brown Pulse ≠ force Aura Runner)
    cat_rows = shop_api.search_catalog(category=category) if category else []
    if color and cat_rows:
        color_hits = [r for r in cat_rows if (r.get("color") or "").lower() == color]
        if color_hits:
            v = color_hits[0]
            return {
                "match_type": "exact_match",
                "product_id": v["product_id"],
                "variant": v,
                "color": color,
                "confidence": min(0.95, 0.75 + float(llm_meta.get("confidence") or 0) * 0.2),
                "all_variants": shop_api.variants_for_product(v["product_id"]),
                "llm": llm_meta,
            }
        # Near-color fallbacks across category
        near_map = {
            "blue": {"blue", "navy"},
            "navy": {"navy", "blue"},
            "brown": {"brown", "beige", "oak"},
            "beige": {"beige", "brown", "cream"},
            "gray": {"gray", "black"},
        }
        near_cols = near_map.get(color or "", set())
        if near_cols:
            near_hits = [r for r in cat_rows if (r.get("color") or "").lower() in near_cols and r["stock_qty"] > 0]
            if near_hits:
                v = near_hits[0]
                return {
                    "match_type": "variant_match",
                    "product_id": v["product_id"],
                    "variant": v,
                    "color": v.get("color"),
                    "confidence": 0.72,
                    "all_variants": shop_api.variants_for_product(v["product_id"]),
                    "llm": llm_meta,
                    "note": f"Detected color hint '{color}' — showing closest stock color",
                }

    product_id = None
    hits: list[dict[str, Any]] = []
    if category == "shoes":
        hits = shop_api.search_catalog(query="runner", category="shoes") or cat_rows or shop_api.search_catalog(
            category="shoes"
        )
    elif category == "bags":
        hits = shop_api.search_catalog(query="tote", category="bags") or cat_rows or shop_api.search_catalog(
            category="bags"
        )
    elif category == "outerwear":
        hits = shop_api.search_catalog(query="blazer", category="outerwear") or cat_rows or shop_api.search_catalog(
            category="outerwear"
        )
    elif category == "tops":
        hits = shop_api.search_catalog(query="tee", category="tops") or cat_rows or shop_api.search_catalog(category="tops")
    elif category == "bottoms":
        hits = shop_api.search_catalog(query="chino", category="bottoms") or cat_rows or shop_api.search_catalog(
            category="bottoms"
        )
    else:
        hits = cat_rows or shop_api.search_catalog(category=category)

    # Keep only rows in the resolved category
    if hits and category:
        filtered = [h for h in hits if (h.get("category") or "") == category]
        hits = filtered or hits

    if hits:
        product_id = hits[0]["product_id"]
    if not product_id:
        product_id = _product_id_for_category(category)
    if not product_id:
        return {"match_type": "not_found", "confidence": 0.2, "llm": llm_meta, "color": color}

    variants = shop_api.variants_for_product(product_id)
    # Safety: category mismatch → re-anchor
    if variants and category and (variants[0].get("category") or "") != category:
        rows = shop_api.search_catalog(category=category)
        if rows:
            product_id = rows[0]["product_id"]
            variants = shop_api.variants_for_product(product_id)

    conf_boost = float(llm_meta.get("confidence") or 0)
    exact = [v for v in variants if color and (v.get("color") or "").lower() == color]
    if exact:
        return {
            "match_type": "exact_match",
            "product_id": product_id,
            "variant": exact[0],
            "color": color,
            "confidence": min(0.95, 0.7 + conf_boost * 0.25),
            "all_variants": variants,
            "llm": llm_meta,
        }
    in_stock = [v for v in variants if v["stock_qty"] > 0]
    if in_stock:
        # Prefer a color close to the hint when exact missing (e.g. navy≈blue)
        if color == "blue":
            near = [v for v in in_stock if (v.get("color") or "").lower() in {"blue", "navy"}]
            if near:
                in_stock = near + [v for v in in_stock if v not in near]
        return {
            "match_type": "variant_match" if color else "exact_match",
            "product_id": product_id,
            "variant": in_stock[0],
            "color": color or in_stock[0].get("color"),
            "confidence": 0.75 if color else 0.7,
            "all_variants": variants,
            "llm": llm_meta,
            "note": f"Detected color hint '{color}' — showing closest stock color" if color else None,
        }
    return {
        "match_type": "not_found",
        "product_id": product_id,
        "variant": variants[0] if variants else None,
        "color": color,
        "confidence": 0.35,
        "all_variants": variants,
        "llm": llm_meta,
    }


def _color_only_match(path: Path, *, force_category: str) -> dict[str, Any] | None:
    """Offline fallback when Gemini is down — match by category + dominant color only."""
    if not path or not path.exists():
        return None
    color = _dominant_color_name(path)
    if color == "unknown":
        color = None
    return match_from_media(
        [path],
        f"{force_category} {color or ''}".strip(),
        shoes_default=False,
        force_category=force_category,
    )


def _guess_multi_category(pix: str | None, colors: list[str | None]) -> str | None:
    """Fast category guess for multi-photo demos when Gemini is slow/down."""
    has_blue = any(c in {"blue", "navy"} for c in colors if c)
    if pix in {"blue", "navy", "green", "red", "brown"}:
        return "shoes"
    if pix == "black" and has_blue:
        return "bags"  # classic bag + blue sneaker pair
    if pix in {"beige", "cream"}:
        return "bags"
    if pix == "white" and has_blue:
        return "shoes"
    if pix == "black" and not has_blue:
        return "shoes"
    return None


def match_each_media(media_paths: list[Path], text: str) -> list[dict[str, Any]]:
    """Match every uploaded photo on its own — never drop photo #2 of 'like these?'."""
    results: list[dict[str, Any]] = []
    multi = len(media_paths) >= 2
    colors: list[str | None] = []
    for idx, path in enumerate(media_paths[:4]):
        pix = _dominant_color_name(path) if path and path.exists() else None
        colors.append(pix if pix != "unknown" else None)

    for idx, path in enumerate(media_paths[:4]):
        if not path or not path.exists():
            results.append({"match_type": "not_found", "path": str(path or ""), "confidence": 0.2, "index": idx})
            continue
        # Multi: hash + color first (instant). Single photo may use Gemini.
        m = match_from_media(
            [path],
            text,
            shoes_default=not multi,
            skip_vision=multi,
        )
        if (not m or not m.get("variant")) and multi:
            guess = _guess_multi_category(colors[idx], colors)
            if guess:
                m = _color_only_match(path, force_category=guess)
        if (not m or not m.get("variant")) and not multi:
            # Single upload: allow Gemini once
            m = match_from_media([path], text, shoes_default=True, skip_vision=False)
        if not m or not m.get("variant"):
            results.append(
                {
                    "match_type": "not_found",
                    "path": str(path),
                    "confidence": 0.2,
                    "index": idx,
                    "llm": (m or {}).get("llm") if m else None,
                    "pixel_color": colors[idx] if idx < len(colors) else None,
                }
            )
            continue
        m = dict(m)
        m["path"] = str(path)
        m["index"] = idx
        m["pixel_color"] = colors[idx] if idx < len(colors) else None
        results.append(m)
    return results


def _format_multi_media_matches(
    matches: list[dict[str, Any]],
    channel: str,
    *,
    intent: str,
    photo_count: int | None = None,
) -> VisionResult:
    """Combine per-photo catalog matches into one reply with store photos (not customer uploads)."""
    n = photo_count or len(matches) or 1
    usable = [m for m in matches if m.get("variant") and m.get("match_type") != "not_found"]
    if not usable:
        return VisionResult(
            intent=intent,
            match_type="not_found",
            text=(
                f"I looked at all **{n}** photos and couldn't match them to our catalog. "
                "Try naming a product (sneaker, tote, tee…) or send a clearer angle."
            ),
            confidence=0.35,
        )
    lines: list[str] = [f"I checked all **{n}** photos you uploaded:"]
    outbound: list[dict[str, Any]] = []
    candidates: list[dict[str, Any]] = []
    budget = channel_image_budget(channel)
    for i, m in enumerate(matches, 1):
        v = m.get("variant")
        mt = m.get("match_type") or "not_found"
        if not v:
            lines.append(f"{i}. Photo {i}: no close match in this store.")
            continue
        stock = "in stock" if int(v.get("stock_qty") or 0) > 0 else "out of stock"
        name = v.get("name") or "item"
        color = v.get("color") or ""
        price = float(v.get("price") or 0)
        sku = v.get("sku") or ""
        cat = (v.get("category") or "").lower()
        # Designer bag uploads → tote is a similar carry, not an exact brand match
        similarish = mt in {"similar_match", "variant_match"} or (
            cat == "bags" and m.get("llm") and re.search(
                r"gucci|louis|prada|chanel|hermes|fendi|dior|ysl|balenciaga",
                str((m.get("llm") or {}).get("description") or "").lower(),
            )
        )
        if similarish and cat == "bags":
            lines.append(
                f"{i}. Photo {i}: we don't carry that exact designer bag — closest: **{name}** in {color} "
                f"(SKU {sku}) — ${price:.0f}, {stock}."
            )
        elif mt == "exact_match":
            src = str(((m.get("llm") or {}).get("source") or ""))
            if src.startswith("catalog-"):
                lines.append(
                    f"{i}. Photo {i} → that's our **{name}** in {color} (SKU {sku}) — ${price:.0f}, {stock}."
                )
            else:
                lines.append(
                    f"{i}. Photo {i} → closest we carry: **{name}** in {color} (SKU {sku}) — ${price:.0f}, {stock}."
                )
        elif mt == "similar_match":
            lines.append(
                f"{i}. Photo {i}: we may not carry that exact item — similar: **{name}** ({color}, ${price:.0f}), {stock}."
            )
        else:
            lines.append(
                f"{i}. Photo {i} → **{name}** in {color} (SKU {sku}) — ${price:.0f}, {stock}."
            )
        candidates.append(v)
        if len(outbound) < budget:
            for im in _outbound_for_variants([v], channel, per=1):
                card = dict(im)
                # Label with product + color so multi-photo replies aren't just "Black"
                card["color_hint"] = f"{name} · {color}".strip(" ·")
                outbound.append(card)
                if len(outbound) >= budget:
                    break
    conf = max(float(m.get("confidence") or 0.5) for m in usable)
    return VisionResult(
        intent=intent,
        match_type="multi_match",
        text="\n".join(lines),
        candidates=candidates,
        outbound_images=outbound,
        confidence=min(0.92, conf),
    )


def _pick_images(variant_id: str, limit: int) -> list[dict[str, Any]]:
    imgs = shop_api.images_for_variant(variant_id, limit=limit)
    out: list[dict[str, Any]] = []
    for im in imgs:
        name = Path(im["path"]).name
        file_path = DATA_DIR / im["path"] if not Path(im["path"]).is_absolute() else Path(im["path"])
        if not file_path.exists():
            file_path = DATA_DIR / "catalog" / "images" / name
        if not file_path.exists():
            continue
        row = dict(im)
        row["url"] = catalog_media_url(name)
        row["color_hint"] = row.get("color_hint") or row.get("color")
        out.append(row)
    return out


def _outbound_for_variants(variants: list[dict[str, Any]], channel: str, per: int = 1) -> list[dict[str, Any]]:
    """One (or per) image per color — avoid duplicate black size-38 + size-42 cards."""
    budget = channel_image_budget(channel)
    out: list[dict[str, Any]] = []
    seen_colors: set[str] = set()
    for v in variants:
        if len(out) >= budget:
            break
        color = (v.get("color") or "").lower()
        if color and color in seen_colors:
            continue
        # Fetch a few so we can prefer front/primary over side angles
        imgs = _pick_images(v["variant_id"], max(per, 3))
        primary = [i for i in imgs if (i.get("angle") or "front") == "front"] or imgs
        take = primary[:per]
        if not take:
            continue
        for im in take:
            # Ensure caption matches variant color, not a stale hint
            im = dict(im)
            if color:
                im["color_hint"] = color
            out.append(im)
            if len(out) >= budget:
                break
        if color:
            seen_colors.add(color)
    return out


def style_suggestions(anchor: dict[str, Any], occasion: str | None = None, budget: float | None = None) -> list[dict[str, Any]]:
    settings = get_settings()
    max_n = settings.shopbot_style_max_suggestions
    category = anchor.get("category")
    want = PAIRINGS.get(category, ["tops", "bottoms", "shoes"])
    suggestions: list[dict[str, Any]] = []
    seen_products: set[str] = set()
    for cat in want:
        rows = shop_api.search_catalog(category=cat)
        for r in rows:
            if r["product_id"] in seen_products:
                continue
            if r["product_id"] == anchor.get("product_id"):
                continue
            if r["stock_qty"] <= 0:
                continue
            if budget is not None and r["price"] > budget:
                continue
            if occasion and occasion not in (r.get("occasion_tags") or ""):
                # soft filter — still allow if few results
                pass
            seen_products.add(r["product_id"])
            why = f"Pairs well with your {anchor.get('name', 'item')} ({cat})"
            if occasion:
                why += f" for {occasion}"
            suggestions.append({**r, "why": why})
            if len(suggestions) >= max_n:
                return suggestions
    return suggestions[:max_n]


def run_vision(
    text: str,
    media_paths: list[Path],
    channel: str,
    state: dict[str, Any],
    customer: dict[str, Any] | None = None,
    order_id: str | None = None,
) -> VisionResult:
    intent = classify_intent(text, bool(media_paths), state)
    low = (text or "").lower()
    profile = {}
    if customer:
        profile = shop_api.get_style_profile(customer["id"])

    # LOOKBOOK
    if intent == "LOOKBOOK" or "lookbook" in low:
        occasion = None
        for o in ("casual", "formal", "sport", "evening"):
            if o in low:
                occasion = "formal" if o == "evening" else o
        books = shop_api.list_lookbooks(occasion)
        if not books:
            return VisionResult(intent=intent, text="No lookbooks found.", confidence=0.5)
        lb = books[0]
        variants = [shop_api.get_variant(vid) for vid in lb["variant_ids"]]
        variants = [v for v in variants if v]
        imgs = _outbound_for_variants(variants, channel)
        return VisionResult(
            intent=intent,
            match_type="exact_match",
            text=f"Lookbook **{lb['title']}** ({lb['occasion']}): {lb['description']}. Showing up to {len(imgs)} photos.",
            candidates=variants,
            outbound_images=imgs,
            confidence=0.9,
            style_suggestions=variants[: get_settings().shopbot_style_max_suggestions],
        )

    # Thanks / bye — vision should never invent "we don't carry thanks"
    if intent == "CHITCHAT_CLOSE":
        return VisionResult(
            intent=intent,
            match_type="chitchat",
            text="You're welcome! Ask for shoes, a product name, or an order anytime.",
            confidence=0.99,
        )

    # "do you have X?" with no photo → catalog search (not empty HAVE_EXACT miss)
    if intent == "HAVE_EXACT" and not media_paths:
        intent = "SEND_PHOTOS_OF"

    # "what more?" after catalog chat — show other products, never "we don't carry what more"
    if intent == "BROWSE_MORE" and not media_paths:
        seen_pids = {
            c.get("product_id")
            for c in (state.get("last_candidates") or [])
            if c and c.get("product_id")
        }
        picks: list[dict[str, Any]] = []
        anchor = (state.get("last_candidates") or [None])[0]
        if anchor and isinstance(anchor, dict):
            for s in style_suggestions(anchor):
                if s.get("product_id") in seen_pids:
                    continue
                picks.append(s)
                seen_pids.add(s.get("product_id"))
                if len(picks) >= get_settings().shopbot_style_max_suggestions:
                    break
        if len(picks) < 2:
            for r in shop_api.search_catalog():
                pid = r.get("product_id")
                if not pid or pid in seen_pids:
                    continue
                if int(r.get("stock_qty") or 0) <= 0:
                    continue
                picks.append(r)
                seen_pids.add(pid)
                if len(picks) >= get_settings().shopbot_style_max_suggestions:
                    break
        if not picks:
            return VisionResult(
                intent=intent,
                match_type="not_found",
                text="That's most of what we have in stock right now. Ask for a product by name, or send a photo.",
                confidence=0.55,
            )
        # One card per product
        by_product: dict[str, dict[str, Any]] = {}
        for p in picks:
            by_product.setdefault(p["product_id"], p)
        picks = list(by_product.values())[: get_settings().shopbot_style_max_suggestions]
        imgs = _outbound_for_variants(picks, channel, per=1)
        for im, p in zip(imgs, picks):
            im["color_hint"] = f"{p.get('name') or 'Item'} · {p.get('color') or ''}".strip(" ·")
        names = "; ".join(
            f"**{p.get('name')}** ({p.get('color')}, ${float(p.get('price') or 0):.0f})" for p in picks
        )
        lead = "Sure — here are more options from this store"
        if anchor and anchor.get("name"):
            lead = f"Sure — besides the **{anchor.get('name')}**, here are more picks"
        return VisionResult(
            intent=intent,
            match_type="browse_more",
            text=f"{lead}: {names}.",
            candidates=picks,
            outbound_images=imgs,
            style_suggestions=picks,
            confidence=0.88,
        )

    # SEND_PHOTOS_OF from text
    if intent == "SEND_PHOTOS_OF" and not media_paths:
        color = None
        for c in COLORS:
            if c in low:
                color = c
                break
        category = _guess_category_from_text(text)
        q = text
        for prefix in (
            "send me photos of",
            "send photos of",
            "show me",
            "pictures of",
            "photos of",
            "do you have",
            "do you sell",
            "do u have",
            "have you got",
        ):
            q = re.sub(prefix, "", q, flags=re.I).strip()
        # Strip color / filler words so LIKE match works on product name tokens
        q_clean = q
        for c in COLORS + [
            "in",
            "the",
            "a",
            "please",
            "any",
            "some",
            "got",
            "what",
            "more",
            "else",
            "other",
            "options",
            "option",
            "stuff",
            "things",
            "items",
            "do",
            "you",
            "have",
        ]:
            q_clean = re.sub(rf"\b{c}\b", " ", q_clean, flags=re.I)
        q_clean = re.sub(r"\s+", " ", q_clean).strip(" ?!.")
        # Conversational browse leftovers ("what more") → not a product SKU
        if not q_clean or _BROWSE_MORE_RE.search(text or ""):
            intent = "BROWSE_MORE"
            # Re-enter browse handler via recursive-style fallthrough
            return run_vision("show me more", media_paths, channel, state, customer=customer, order_id=order_id)
        # Category-only asks ("shoes", "sneakers") — don't AND a name LIKE that misses
        category_words = {
            "shoe",
            "shoes",
            "sneaker",
            "sneakers",
            "tee",
            "tees",
            "chino",
            "chinos",
            "blazer",
            "blazers",
            "suit",
            "suits",
            "suite",
            "suites",
            "coat",
            "coats",
            "jacket",
            "jackets",
            "kabbout",
            "kabboot",
            "outerwear",
            "tote",
            "bag",
            "bags",
            "lamp",
            "chair",
            "furniture",
            "vase",
            "candle",
            "decor",
            "lighting",
        }
        # Common typos / near-synonyms / voice-ASR → catalog tokens
        alias_map = {
            "suite": "blazer",
            "suites": "blazer",
            "suit": "blazer",
            "suits": "blazer",
            "jaket": "blazer",
            "jacet": "blazer",
            # جزدان = wallet/small bag → closest catalog bag is tote
            "jzden": "tote",
            "jzdan": "tote",
            "jazden": "tote",
            "jazdan": "tote",
            "jizden": "tote",
            "jizdan": "tote",
            "jezdan": "tote",
            "wallet": "tote",
            "purse": "tote",
            "جزدان": "tote",
            "محفظة": "tote",
            # shoes ASR mishears
            **{w: "shoes" for w in _SHOE_ASR},
        }
        q_low = q_clean.lower()
        for src, dst in alias_map.items():
            if re.search(rf"\b{re.escape(src)}\b", q_low):
                q_clean = re.sub(rf"\b{re.escape(src)}\b", dst, q_clean, flags=re.I)
                if dst == "shoes":
                    category = category or "shoes"
                elif dst in {"blazer", "tote"}:
                    category = category or ("bags" if dst == "tote" else "outerwear")
                q_low = q_clean.lower()
        # Fuzzy: unknown token within 2 edits of a category word (voice typos)
        fuzzy_bits: list[str] = []
        for tok in q_clean.lower().split():
            if tok in category_words or tok in alias_map:
                fuzzy_bits.append(alias_map.get(tok, tok))
                continue
            if tok in _SHOE_ASR:
                fuzzy_bits.append("shoes")
                category = category or "shoes"
                continue
            best, best_d = None, 99
            for cw in category_words:
                # inline edit distance (short tokens only)
                if abs(len(tok) - len(cw)) > 2 or not (4 <= len(tok) <= 10):
                    continue
                prev = list(range(len(cw) + 1))
                for i, ca in enumerate(tok, 1):
                    cur = [i]
                    for j, cb in enumerate(cw, 1):
                        cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
                    prev = cur
                d = prev[-1]
                if d < best_d:
                    best_d, best = d, cw
            limit = 1 if len(tok) <= 5 else 2
            if best and 0 < best_d <= limit:
                fuzzy_bits.append(best)
                if best.startswith("shoe") or best.startswith("sneak"):
                    category = category or "shoes"
            else:
                fuzzy_bits.append(tok)
        q_clean = " ".join(fuzzy_bits).strip()
        tokens = [t for t in q_clean.lower().split() if t]
        if tokens and all(t in category_words or t in {"do", "you", "have", "sell", "any", "some"} for t in tokens):
            product_toks = [t for t in tokens if t in category_words]
            category = category or _guess_category_from_text(" ".join(product_toks or tokens))
            if not category and any(t.startswith("shoe") or t.startswith("sneak") for t in tokens):
                category = "shoes"
            if not category and any(
                t in {"coat", "coats", "jacket", "jackets", "blazer", "blazers", "suit", "suits", "suite", "suites", "kabbout", "kabboot"}
                for t in tokens
            ):
                category = "outerwear"
            q_clean = ""
        # coat/jacket/suit → prefer blazer name search then outerwear category
        if not category and any(
            t in q_clean.lower() for t in ("coat", "jacket", "kabbout", "kabboot", "blazer", "suit", "suits", "suite", "suites")
        ):
            category = "outerwear"
            q_clean = "blazer"
        asked = (q_clean or text or "").strip()
        rows = shop_api.search_catalog(query=q_clean or None, color=color, category=category)
        if not rows and q_clean:
            # try token-by-token (e.g. Aura, Runner)
            for token in q_clean.split():
                if len(token) < 3:
                    continue
                rows = shop_api.search_catalog(query=token, color=color, category=category)
                if rows:
                    break
        if not rows and category:
            rows = shop_api.search_catalog(color=color, category=category)
        if not rows and category == "outerwear":
            rows = shop_api.search_catalog(query="blazer")
        if not rows and color:
            last = (state.get("last_candidates") or [None])[0]
            if last:
                rows = shop_api.search_catalog(product_id=last.get("product_id"), color=color)
        # Pronoun / empty ask after we already showed a product ("see it", "show me")
        if not rows and state.get("last_candidates"):
            last = (state.get("last_candidates") or [None])[0] or {}
            if last.get("product_id") and (
                not q_clean
                or re.search(
                    r"\b(it|them|this|that|one|see|show|photo|picture|pic)\b|warjini|فرجيني|رجيني",
                    (q_clean or text or "").lower(),
                )
            ):
                rows = shop_api.search_catalog(product_id=last.get("product_id"), color=color)
        if not rows:
            # Honest not-found — never fall through to the global help intro
            catalog = shop_api.search_catalog()
            uniq: list[str] = []
            seen: set[str] = set()
            for r in catalog:
                n = r.get("name") or ""
                if n and n not in seen:
                    seen.add(n)
                    uniq.append(n)
                if len(uniq) >= 5:
                    break
            hint = ", ".join(uniq) if uniq else "other items in this store"
            label = asked or "that"
            return VisionResult(
                intent=intent,
                match_type="not_found",
                text=(
                    f"We don't carry **{label}** in this store. Closest catalog here: {hint}. "
                    "Ask for one of those by name, or send a photo."
                ),
                pending_clarify="product_name",
                confidence=0.45,
            )
        # Prefer one product; if a color was asked, that color only — else unique colors
        product_id = rows[0]["product_id"]
        product_rows = [r for r in rows if r["product_id"] == product_id]
        if color:
            colored = [r for r in product_rows if (r.get("color") or "").lower() == color]
            product_rows = colored or product_rows
        else:
            by_color: dict[str, dict[str, Any]] = {}
            for r in product_rows:
                if int(r.get("stock_qty") or 0) <= 0:
                    continue
                by_color.setdefault(r["color"], r)
            product_rows = list(by_color.values()) or product_rows[:1]
        product_rows = product_rows[: get_settings().shopbot_style_max_suggestions]
        imgs = _outbound_for_variants(product_rows, channel, per=1)
        names = ", ".join(f"{r['color']} (${r['price']:.0f}, stock {r['stock_qty']})" for r in product_rows)
        suit_ask = bool(re.search(r"\bsuites?\b|\bsuits?\b", text or "", re.I))
        wallet_ask = bool(
            re.search(
                r"\bjzden\b|\bjzdan\b|\bjazden\b|\bjazdan\b|\bwallet\b|\bpurse\b|جزدان|محفظة",
                text or "",
                re.I,
            )
        )
        if suit_ask and "blazer" in (product_rows[0].get("name") or "").lower():
            lead = f"We don't stock full suits — closest is **{product_rows[0]['name']}**."
        elif wallet_ask and "tote" in (product_rows[0].get("name") or "").lower():
            lead = (
                f"جزدان / wallet — closest we carry is **{product_rows[0]['name']}** "
                f"(small bag), not shoes."
            )
        else:
            lead = f"Yes — we have **{product_rows[0]['name']}**."
        if not imgs:
            # Voice/SMS have image budget 0 — still answer with catalog facts
            if channel in {"voice", "sms"}:
                return VisionResult(
                    intent=intent,
                    match_type="exact_match",
                    text=f"{lead} Colors: {names}. I can send photos on WhatsApp.",
                    candidates=product_rows,
                    outbound_images=[],
                    confidence=0.88,
                )
            return VisionResult(
                intent=intent,
                match_type="uncertain",
                text=f"I found **{product_rows[0]['name']}** but catalog photos are missing for this store.",
                candidates=product_rows,
                confidence=0.5,
            )
        return VisionResult(
            intent=intent,
            match_type="exact_match",
            text=f"{lead} Colors in stock: {names}.",
            candidates=product_rows,
            outbound_images=imgs,
            confidence=0.88,
        )

    # FOLLOWUP colors — resolve product dynamically from text, then session, then category
    if intent in {"FOLLOWUP_MEDIA", "OTHER_COLORS"}:
        product_id = _resolve_product_id_from_text(text, state)
        if not product_id:
            last = (state.get("last_candidates") or [None])[0]
            product_id = (last or {}).get("product_id")
        if not product_id:
            cat = _guess_category_from_text(text)
            product_id = _product_id_for_category(cat) if cat else None
        if not product_id:
            return VisionResult(
                intent=intent,
                match_type="uncertain",
                text="Which product should I check colors for? Name it (e.g. Aura Runner) or send a photo first.",
                pending_clarify="product_name",
                confidence=0.4,
            )
        color = None
        for c in COLORS:
            if re.search(rf"\b{c}\b", low):
                color = c
                break
        if "grey" in low:
            color = "gray"
        variants = shop_api.variants_for_product(product_id)
        if not variants:
            return VisionResult(
                intent=intent,
                text="I could not load variants for that product in this store.",
                confidence=0.3,
            )
        if color:
            chosen = [v for v in variants if v["color"] == color]
            if not chosen:
                avail = sorted({v["color"] for v in variants if v["stock_qty"] > 0})
                return VisionResult(
                    intent=intent,
                    match_type="variant_match",
                    text=f"We don't have {color} in stock for that model. Available: {', '.join(avail)}.",
                    candidates=variants,
                    outbound_images=_outbound_for_variants([v for v in variants if v["stock_qty"] > 0][:4], channel),
                    confidence=0.8,
                )
            # One card for the chosen color (not every size of the same color)
            imgs = _outbound_for_variants(chosen[:1], channel, per=1)
            v = chosen[0]
            stock = "in stock" if v["stock_qty"] > 0 else "out of stock"
            return VisionResult(
                intent=intent,
                match_type="exact_match",
                text=f"Here is the **{v['color']}** {v['name']} — ${v['price']:.0f}, {stock}.",
                candidates=chosen[:1],
                outbound_images=imgs,
                confidence=0.9,
            )
        # show all colors
        by_color = {}
        for v in variants:
            if v["stock_qty"] > 0 and v["color"] not in by_color:
                by_color[v["color"]] = v
        picks = list(by_color.values())[: get_settings().shopbot_style_max_suggestions]
        pname = (picks[0].get("name") if picks else None) or "that model"
        return VisionResult(
            intent=intent,
            match_type="variant_match",
            text=(
                f"Here is **{pname}** — colors in stock: {', '.join(by_color.keys())}. "
                "Tell me a color if you want one close-up."
            ),
            candidates=picks,
            outbound_images=_outbound_for_variants(picks, channel),
            confidence=0.85,
        )

    # BARCODE from text digits
    if intent == "BARCODE" or re.search(r"\b\d{12,14}\b", text or ""):
        m = re.search(r"\b(\d{12,14})\b", text or "")
        if m:
            hit = shop_api.find_by_barcode(m.group(1))
            if hit:
                imgs = _outbound_for_variants([hit], channel)
                return VisionResult(
                    intent="BARCODE",
                    match_type="exact_match",
                    text=f"Barcode matched **{hit['name']}** ({hit['color']}, SKU {hit['sku']}) — ${hit['price']:.0f}, stock {hit['stock_qty']}.",
                    candidates=[hit],
                    outbound_images=imgs,
                    confidence=0.95,
                )

    # Media-based match — 2+ uploads always get a per-photo answer (never collapse to photo #1 only)
    match = None
    if media_paths and len(media_paths) >= 2:
        return _format_multi_media_matches(
            match_each_media(media_paths, text),
            channel,
            intent=intent or "HAVE_EXACT",
            photo_count=len(media_paths),
        )

    if media_paths:
        match = match_from_media(media_paths, text)

    if intent == "AMBIGUOUS_PHOTO":
        return VisionResult(
            intent=intent,
            text="I received your photo. Do you want me to identify it, check if we sell it, show other colors, or help with a return?",
            pending_clarify="vision_goal",
            confidence=0.5,
            candidates=[],
        )

    if intent == "VERIFY_ORDER_ITEM" and match and order_id:
        order = shop_api.get_order(order_id)
        if order:
            ordered_variants = {line["variant_id"]: line for line in order["lines"]}
            v = match.get("variant")
            if v and v["variant_id"] in ordered_variants:
                return VisionResult(
                    intent=intent,
                    match_type="order_match",
                    text=f"Yes — this looks like **{v['name']}** in {v['color']}, which is on order {order_id}.",
                    candidates=[v],
                    outbound_images=_outbound_for_variants([v], channel),
                    confidence=0.86,
                )
            # wrong color?
            if v:
                same_product = [ln for ln in order["lines"] if ln["product_id"] == v["product_id"]]
                if same_product and same_product[0]["color"] != v["color"]:
                    ordered = shop_api.get_variant(same_product[0]["variant_id"])
                    imgs = _outbound_for_variants([ordered], channel) if ordered else []
                    return VisionResult(
                        intent=intent,
                        match_type="order_mismatch",
                        text=f"This looks like **{v['color']}**, but order {order_id} has **{same_product[0]['color']}**. I can start a wrong-item return or connect you to a colleague.",
                        candidates=[v, ordered] if ordered else [v],
                        outbound_images=imgs,
                        confidence=0.8,
                    )
            return VisionResult(
                intent=intent,
                match_type="order_mismatch",
                text=f"This does not look like an item on order {order_id}. Connecting you may be best for a wrong-item case.",
                candidates=[match["variant"]] if match.get("variant") else [],
                confidence=0.7,
            )

    if intent in {"OUTFIT_COMPLETE", "OUTFIT_OCCASION", "STYLE_SWAP", "STYLE_COMPAT"}:
        anchor = match["variant"] if match and match.get("variant") else None
        if not anchor and state.get("last_candidates"):
            anchor = state["last_candidates"][0]
        if not anchor:
            # default anchor sneaker
            pid = _product_id_for_category("shoes") or _product_id_for_category("furniture")
            rows = shop_api.search_catalog(product_id=pid) if pid else shop_api.search_catalog()
            anchor = rows[0] if rows else None
        if not anchor:
            return VisionResult(intent=intent, text="Send a photo or name an item to style.", pending_clarify="anchor", confidence=0.4)
        occasion = None
        for o in ("casual", "formal", "sport", "wedding", "evening", "work"):
            if o in low:
                occasion = "formal" if o in {"wedding", "evening"} else ("work" if o == "office" else o)
                break
        budget = profile.get("budget_max")
        sugg = style_suggestions(anchor, occasion=occasion, budget=budget)
        imgs = _outbound_for_variants(sugg, channel)
        label = "complete the look"
        if intent == "OUTFIT_OCCASION":
            label = f"outfit ideas ({occasion or 'general'})"
        elif intent == "STYLE_SWAP":
            label = "alternatives"
        elif intent == "STYLE_COMPAT":
            # simple compat: if second media, compare colors
            if len(media_paths) >= 2:
                c1 = _dominant_color_name(media_paths[0])
                c2 = _dominant_color_name(media_paths[1])
                ok = c1 == c2 or {c1, c2} <= {"black", "navy", "white", "beige", "gray"}
                verdict = "These look compatible" if ok else "These may clash — here are safer alternatives"
                return VisionResult(
                    intent=intent,
                    match_type="similar_match",
                    text=f"{verdict} ({c1} vs {c2}). Suggestions are optional ideas from our catalog (best {len(sugg)}).",
                    candidates=sugg,
                    outbound_images=imgs,
                    style_suggestions=sugg,
                    confidence=0.7,
                )
            label = "pairing ideas"
        return VisionResult(
            intent=intent,
            match_type="similar_match",
            text=f"Here are the best {len(sugg)} {label} for **{anchor.get('name')}** (catalog-grounded suggestions, not guarantees): "
            + "; ".join(f"{s['name']} ({s['color']}, ${s['price']:.0f})" for s in sugg),
            candidates=sugg,
            outbound_images=imgs,
            style_suggestions=sugg,
            confidence=0.78,
        )

    if intent == "DAMAGE_RETURN" and media_paths:
        return VisionResult(
            intent=intent,
            match_type="uncertain",
            text="I can see the photo for a damage claim. Based on policy, damaged-in-transit items can be returned. I will note this for a return — a colleague may confirm the refund if it is above the auto limit.",
            confidence=0.65,
            pending_clarify=None,
        )

    if match:
        v = match["variant"]
        mt = match["match_type"]
        variants = match.get("all_variants") or []
        if mt == "exact_match" and v:
            imgs = _outbound_for_variants([v], channel)
            stock = "In stock" if v["stock_qty"] > 0 else "Out of stock"
            text_out = f"Yes — this looks like **{v['name']}** in {v['color']} (SKU {v['sku']}) — ${v['price']:.0f}. {stock}."
            if v["stock_qty"] <= 0:
                others = [x for x in variants if x["stock_qty"] > 0]
                by_c = {}
                for x in others:
                    by_c.setdefault(x["color"], x)
                picks = list(by_c.values())[:4]
                imgs = _outbound_for_variants(picks, channel)
                text_out += f" Available colors: {', '.join(by_c)}. Showing those photos."
                return VisionResult(intent=intent, match_type="variant_match", text=text_out, candidates=picks, outbound_images=imgs, confidence=match["confidence"])
            return VisionResult(intent=intent, match_type=mt, text=text_out, candidates=[v], outbound_images=imgs, confidence=match["confidence"])
        if mt == "variant_match":
            by_c = {}
            for x in variants:
                if x["stock_qty"] > 0:
                    by_c.setdefault(x["color"], x)
            picks = list(by_c.values())[:4]
            imgs = _outbound_for_variants(picks, channel)
            detected = match.get("color")
            return VisionResult(
                intent=intent,
                match_type="variant_match",
                text=f"We have this model (**{variants[0]['name'] if variants else 'item'}**). "
                f"Detected hint '{detected}' — available colors: {', '.join(by_c) or 'none in stock'}. Which color do you want?",
                candidates=picks,
                outbound_images=imgs,
                confidence=match["confidence"],
                pending_clarify="which_color",
            )
        if mt == "similar_match" and v:
            imgs = _outbound_for_variants([v], channel)
            return VisionResult(
                intent=intent,
                match_type="similar_match",
                text=f"We may not carry that exact item. A similar option is **{v['name']}** ({v['color']}, ${v['price']:.0f}).",
                candidates=[v],
                outbound_images=imgs,
                confidence=match["confidence"],
            )
        return VisionResult(intent=intent, match_type="not_found", text="I could not match this to our catalog. You can send another angle or a product name.", confidence=0.3)

    catalog = shop_api.search_catalog()
    uniq: list[str] = []
    seen: set[str] = set()
    for r in catalog:
        n = r.get("name") or ""
        if n and n not in seen:
            seen.add(n)
            uniq.append(n)
        if len(uniq) >= 5:
            break
    hint = ", ".join(uniq) if uniq else "our catalog"
    return VisionResult(
        intent=intent,
        match_type="not_found",
        text=(
            f"I couldn't match that to the catalog. In this store we have: {hint}. "
            "Name one of those, send a photo, or ask to complete the look."
        ),
        confidence=0.4,
        pending_clarify="vision_goal",
    )
