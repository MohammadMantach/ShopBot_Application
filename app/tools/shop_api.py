"""Shop systems API — always scoped to current shop_id (multi-tenant service)."""

from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from app.db import dumps, get_db, loads, row_to_dict, rows_to_list
from app.tenancy import get_shop, get_shop_id


def _sid() -> str:
    return get_shop_id()


def lookup_customer_by_phone(phone: str) -> dict[str, Any] | None:
    with get_db() as conn:
        row = conn.execute(
            "SELECT * FROM customers WHERE shop_id=? AND phone_e164=?",
            (_sid(), phone),
        ).fetchone()
        return row_to_dict(row)


def get_customer(customer_id: int) -> dict[str, Any] | None:
    with get_db() as conn:
        return row_to_dict(
            conn.execute("SELECT * FROM customers WHERE shop_id=? AND id=?", (_sid(), customer_id)).fetchone()
        )


def get_orders_for_customer(customer_id: int) -> list[dict[str, Any]]:
    with get_db() as conn:
        return rows_to_list(
            conn.execute(
                "SELECT * FROM orders WHERE shop_id=? AND customer_id=? ORDER BY placed_at DESC",
                (_sid(), customer_id),
            ).fetchall()
        )


def get_order(order_id: str) -> dict[str, Any] | None:
    with get_db() as conn:
        order = row_to_dict(
            conn.execute("SELECT * FROM orders WHERE shop_id=? AND order_id=?", (_sid(), order_id)).fetchone()
        )
        if not order:
            return None
        order["lines"] = rows_to_list(
            conn.execute(
                """
                SELECT ol.*, v.sku, v.color, v.size, p.name AS product_name, p.product_id
                FROM order_lines ol
                JOIN variants v ON v.variant_id = ol.variant_id
                JOIN products p ON p.product_id = v.product_id
                WHERE ol.shop_id=? AND ol.order_id=?
                """,
                (_sid(), order_id),
            ).fetchall()
        )
        ship = conn.execute(
            "SELECT * FROM shipments WHERE shop_id=? AND order_id=? ORDER BY id DESC LIMIT 1",
            (_sid(), order_id),
        ).fetchone()
        order["shipment"] = row_to_dict(ship)
        return order


def fused_order_record(order_id: str) -> dict[str, Any] | None:
    order = get_order(order_id)
    if not order:
        return None
    ship = order.get("shipment") or {}
    sources = [
        {"field": "order_status", "value": order["status"], "source": "order_system", "as_of": order["placed_at"]},
    ]
    if ship:
        sources.append(
            {
                "field": "shipping_status",
                "value": ship.get("status"),
                "source": "shipping_system",
                "as_of": ship.get("last_event_at"),
            }
        )
    lines = order.get("lines") or []
    line_total = sum(float(ln.get("unit_price") or 0) * int(ln.get("qty") or 1) for ln in lines)
    return {
        "order_id": order_id,
        "shop_id": _sid(),
        "status": order["status"],
        "shipping_status": ship.get("status"),
        "carrier": ship.get("carrier"),
        "tracking": ship.get("tracking"),
        "eta": ship.get("eta"),
        "last_event": ship.get("last_event_text"),
        "total": order["total"],
        "line_total": line_total,
        "currency": order["currency"],
        "lines": lines,
        "customer_id": order["customer_id"],
        "sources": sources,
    }


def format_order_summary(fused: dict[str, Any], language: str = "en") -> str:
    """Human-readable multi-system order + shipping summary from live records."""
    # Arabizi input mode → Arabic-script agent copy
    if language == "arabizi":
        language = "ar"
    currency = fused.get("currency") or "USD"
    status = fused.get("status")
    ship = fused.get("shipping_status")
    lines = fused.get("lines") or []
    items = "; ".join(
        f"{ln.get('qty', 1)}× {ln.get('product_name') or ln.get('variant_id')} "
        f"({ln.get('color') or '?'}{('/' + str(ln['size'])) if ln.get('size') else ''}) "
        f"${float(ln.get('unit_price') or 0):.0f}"
        for ln in lines
    )
    if language == "ar":
        head = f"الطلب **{fused['order_id']}** (نظام الطلبات: **{status}**)"
        if ship:
            head += f" · نظام الشحن: **{ship}**"
            if fused.get("carrier"):
                head += f" عبر {fused['carrier']}"
            if fused.get("tracking"):
                head += f"، تتبع `{fused['tracking']}`"
        elif status in {"confirmed", "processing", "pending"}:
            head += " · لسا ما انشحن مع شركة التوصيل"
        parts = [head]
        if items:
            parts.append(f"المنتجات: {items}.")
        if fused.get("total") is not None:
            parts.append(f"المجموع ${float(fused['total']):.0f} {currency}.")
        if fused.get("last_event"):
            parts.append(str(fused["last_event"]))
        if fused.get("eta"):
            parts.append(f"الوصول المتوقع {fused['eta']}.")
        return " ".join(parts)
    parts = [
        f"Order **{fused['order_id']}** (order system: **{status}**)",
    ]
    if ship:
        ship_bit = f"shipping system: **{ship}**"
        if fused.get("carrier"):
            ship_bit += f" via {fused['carrier']}"
        if fused.get("tracking"):
            ship_bit += f", tracking `{fused['tracking']}`"
        parts[0] += f" · {ship_bit}"
    elif status in {"confirmed", "processing", "pending"}:
        parts[0] += " · not handed to carrier yet"
    if items:
        parts.append(f"Items: {items}.")
    if fused.get("total") is not None:
        parts.append(f"Total ${float(fused['total']):.0f} {currency}.")
    if fused.get("last_event"):
        parts.append(str(fused["last_event"]))
    if fused.get("eta"):
        parts.append(f"ETA {fused['eta']}.")
    return " ".join(parts)


def update_address(order_id: str, line1: str, city: str, country: str) -> dict[str, Any]:
    order = get_order(order_id)
    if not order:
        return {"ok": False, "error": "order_not_found"}
    if order["status"] in {"shipped", "out_for_delivery", "delivered", "closed", "in_transit"}:
        return {"ok": False, "error": "address_locked_after_ship", "status": order["status"]}
    with get_db() as conn:
        addr_id = order.get("shipping_address_id")
        if addr_id:
            conn.execute(
                "UPDATE addresses SET line1=?, city=?, country=? WHERE id=? AND shop_id=?",
                (line1, city, country, addr_id, _sid()),
            )
        else:
            cur = conn.execute(
                "INSERT INTO addresses (shop_id, customer_id, line1, city, country, is_default) VALUES (?,?,?,?,?,0)",
                (_sid(), order["customer_id"], line1, city, country),
            )
            conn.execute(
                "UPDATE orders SET shipping_address_id=? WHERE order_id=? AND shop_id=?",
                (cur.lastrowid, order_id, _sid()),
            )
    return {"ok": True, "order_id": order_id, "address": {"line1": line1, "city": city, "country": country}}


def get_refunds(order_id: str) -> list[dict[str, Any]]:
    with get_db() as conn:
        return rows_to_list(
            conn.execute(
                "SELECT * FROM refunds WHERE shop_id=? AND order_id=? ORDER BY id DESC",
                (_sid(), order_id),
            ).fetchall()
        )


def _parse_return_payload(row: dict[str, Any] | None) -> dict[str, Any]:
    if not row:
        return {}
    raw = row.get("line_ids_json")
    data = loads(raw, {}) if isinstance(raw, str) else (raw or {})
    return data if isinstance(data, dict) else {}


def get_returns(order_id: str) -> list[dict[str, Any]]:
    with get_db() as conn:
        rows = rows_to_list(
            conn.execute(
                "SELECT * FROM return_requests WHERE shop_id=? AND order_id=? ORDER BY id DESC",
                (_sid(), order_id),
            ).fetchall()
        )
    for r in rows:
        r["payload"] = _parse_return_payload(r)
    return rows


def list_returns(status: str | None = None) -> list[dict[str, Any]]:
    """Ops / shipping inbox of return requests for the active shop."""
    with get_db() as conn:
        if status:
            rows = rows_to_list(
                conn.execute(
                    "SELECT * FROM return_requests WHERE shop_id=? AND status=? ORDER BY id DESC",
                    (_sid(), status),
                ).fetchall()
            )
        else:
            rows = rows_to_list(
                conn.execute(
                    "SELECT * FROM return_requests WHERE shop_id=? ORDER BY id DESC LIMIT 100",
                    (_sid(),),
                ).fetchall()
            )
    for r in rows:
        r["payload"] = _parse_return_payload(r)
    return rows


def create_return_request(
    order_id: str,
    *,
    variant_id: str | None = None,
    reason: str = "customer_return",
    amount: float | None = None,
) -> dict[str, Any]:
    """Open a return — refund blocked until shop/shipping marks it received."""
    # Authoritative amount from order line when possible
    order = get_order(order_id)
    if order and variant_id and amount is None:
        for ln in order.get("lines") or []:
            if ln.get("variant_id") == variant_id:
                amount = float(ln.get("unit_price") or 0) * int(ln.get("qty") or 1)
                break
    with get_db() as conn:
        open_rows = rows_to_list(
            conn.execute(
                "SELECT * FROM return_requests WHERE shop_id=? AND order_id=? AND status IN ('awaiting_return','pickup_scheduled') ORDER BY id DESC",
                (_sid(), order_id),
            ).fetchall()
        )
        if open_rows:
            r = open_rows[0]
            r["payload"] = _parse_return_payload(r)
            return {"ok": True, "duplicate": True, "return": r}
        payload = {
            "variant_id": variant_id,
            "amount": float(amount) if amount is not None else None,
            "confirmed_by": None,
        }
        conn.execute(
            "INSERT INTO return_requests (shop_id, order_id, line_ids_json, reason, status) VALUES (?,?,?,?,?)",
            (_sid(), order_id, dumps(payload), reason, "awaiting_return"),
        )
        # Note return on shipment events — do NOT clobber live delivery status
        # (overwriting with return_pending made Call say English "return pending")
        now = datetime.now(timezone.utc).isoformat()
        conn.execute(
            "UPDATE shipments SET last_event_text=?, last_event_at=? WHERE shop_id=? AND order_id=?",
            (
                f"Return opened for order {order_id} — awaiting carrier/shop receipt",
                now,
                _sid(),
                order_id,
            ),
        )
        row = conn.execute(
            "SELECT * FROM return_requests WHERE shop_id=? AND order_id=? ORDER BY id DESC LIMIT 1",
            (_sid(), order_id),
        ).fetchone()
        out = row_to_dict(row) or {}
        out["payload"] = _parse_return_payload(out)
        return {"ok": True, "return": out}


def confirm_return_received(
    order_id: str | None = None,
    *,
    return_id: int | None = None,
    tracking: str | None = None,
    source: str = "shipping",
) -> dict[str, Any]:
    """
    Shop or shipping system confirms the parcel was received back.
    Customers cannot unlock refunds — only this path does.
    source: shipping | shop_ops
    """
    with get_db() as conn:
        row = None
        if return_id is not None:
            row = conn.execute(
                "SELECT * FROM return_requests WHERE shop_id=? AND id=?",
                (_sid(), return_id),
            ).fetchone()
        elif tracking:
            ship = conn.execute(
                "SELECT * FROM shipments WHERE shop_id=? AND tracking=? ORDER BY id DESC LIMIT 1",
                (_sid(), tracking),
            ).fetchone()
            if ship:
                order_id = ship["order_id"]
        if row is None and order_id:
            row = conn.execute(
                "SELECT * FROM return_requests WHERE shop_id=? AND order_id=? AND status IN ('awaiting_return','pickup_scheduled') ORDER BY id DESC LIMIT 1",
                (_sid(), order_id),
            ).fetchone()
        if not row and order_id:
            done = conn.execute(
                "SELECT * FROM return_requests WHERE shop_id=? AND order_id=? AND status='returned' ORDER BY id DESC LIMIT 1",
                (_sid(), order_id),
            ).fetchone()
            if done:
                d = row_to_dict(done) or {}
                d["payload"] = _parse_return_payload(d)
                return {"ok": True, "already": True, "return": d}
            return {"ok": False, "error": "no_open_return"}
        if not row:
            return {"ok": False, "error": "no_open_return"}

        d = row_to_dict(row) or {}
        if (d.get("status") or "").lower() == "returned":
            d["payload"] = _parse_return_payload(d)
            return {"ok": True, "already": True, "return": d}

        payload = _parse_return_payload(d)
        payload["confirmed_by"] = source
        payload["confirmed_at"] = datetime.now(timezone.utc).isoformat()
        oid = d["order_id"]
        now = datetime.now(timezone.utc).isoformat()
        conn.execute(
            "UPDATE return_requests SET status='returned', line_ids_json=? WHERE id=? AND shop_id=?",
            (dumps(payload), d["id"], _sid()),
        )
        who = "carrier" if source == "shipping" else "shop"
        # Keep delivery status; mark receipt on the event stream only
        conn.execute(
            "UPDATE shipments SET last_event_text=?, last_event_at=? WHERE shop_id=? AND order_id=?",
            (
                f"Return for order {oid} confirmed by {who}",
                now,
                _sid(),
                oid,
            ),
        )
        updated = conn.execute("SELECT * FROM return_requests WHERE id=?", (d["id"],)).fetchone()
        out = row_to_dict(updated) or {}
        out["payload"] = _parse_return_payload(out)
        return {"ok": True, "return": out, "confirmed_by": source}


def mark_return_returned(order_id: str, *, source: str = "shipping") -> dict[str, Any]:
    """Back-compat wrapper — always treated as shop/shipping confirmation."""
    return confirm_return_received(order_id, source=source)


def eligible_refund_for_order(order_id: str) -> dict[str, Any]:
    """
    Correct refund figure from a shop/shipping-confirmed return.
    Returns {ok, amount, return, error}.
    """
    returns = get_returns(order_id)
    completed = [r for r in returns if (r.get("status") or "").lower() == "returned"]
    open_ret = [r for r in returns if (r.get("status") or "").lower() in {"awaiting_return", "pickup_scheduled"}]
    if not completed:
        return {
            "ok": False,
            "error": "return_not_received",
            "open_return": open_ret[0] if open_ret else None,
            "amount": None,
        }
    ret = completed[0]
    payload = ret.get("payload") or _parse_return_payload(ret)
    amount = payload.get("amount")
    if amount is None:
        # Resolve from variant on the order
        order = get_order(order_id)
        vid = payload.get("variant_id")
        if order and vid:
            for ln in order.get("lines") or []:
                if ln.get("variant_id") == vid:
                    amount = float(ln.get("unit_price") or 0) * int(ln.get("qty") or 1)
                    break
        if amount is None and order:
            amount = float(order.get("total") or 0)
    existing = get_refunds(order_id)
    active = [r for r in existing if (r.get("status") or "").lower() in {"processed", "pending", "approved"}]
    paid = sum(float(r.get("amount") or 0) for r in active)
    amt = float(amount or 0)
    # Already refunded this return amount
    for r in active:
        if abs(float(r.get("amount") or 0) - amt) < 0.01:
            return {
                "ok": False,
                "error": "already_refunded",
                "amount": amt,
                "return": ret,
                "refund": r,
                "message": f"Order {order_id} already has a ${amt:.0f} refund ({r['status']}).",
            }
    if paid + amt > float((get_order(order_id) or {}).get("total") or 0) + 0.01:
        return {
            "ok": False,
            "error": "refund_cap",
            "amount": amt,
            "return": ret,
            "message": f"Already refunded ${paid:.0f} — cannot refund ${amt:.0f} more.",
        }
    return {"ok": True, "amount": amt, "return": ret, "paid": paid}


def cancel_order(order_id: str) -> dict[str, Any]:
    """Cancel order in DB and stop shipping — only when policy allows."""
    order = get_order(order_id)
    if not order:
        return {"ok": False, "error": "not_found"}
    ship = (order.get("shipment") or {}).get("status")
    from app.rules.policy import check_cancel_order

    decision = check_cancel_order(order["status"], ship)
    if not decision.allow:
        return {"ok": False, "error": decision.reason, "status": order["status"], "shipping_status": ship}
    with get_db() as conn:
        conn.execute(
            "UPDATE orders SET status='cancelled' WHERE shop_id=? AND order_id=?",
            (_sid(), order_id),
        )
        conn.execute(
            "UPDATE shipments SET status='cancelled', last_event_text=?, last_event_at=? WHERE shop_id=? AND order_id=?",
            (
                f"Order {order_id} cancelled — will not ship",
                datetime.now(timezone.utc).isoformat(),
                _sid(),
                order_id,
            ),
        )
    return {"ok": True, "order_id": order_id, "status": "cancelled"}


def request_refund(order_id: str, amount: float | None, reason: str, idempotency_key: str | None = None) -> dict[str, Any]:
    """
    Process refund once — amount must match the shop/shipping-confirmed return.
    Pass amount=None to use the return's authoritative amount.
    """
    order = get_order(order_id)
    if not order:
        return {"ok": False, "error": "not_found"}
    if (order.get("status") or "").lower() == "cancelled":
        return {"ok": False, "error": "order_cancelled"}

    needs_return = reason in {"customer_request", "customer_return", "return_refund"} or "return" in (reason or "")
    amount_corrected = False
    # Policy/knowledge-only refunds without a return are not used for customer returns
    if needs_return:
        eligible = eligible_refund_for_order(order_id)
        if not eligible.get("ok"):
            err = eligible.get("error") or "return_not_received"
            if err == "return_not_received":
                return {
                    "ok": False,
                    "error": "return_not_received",
                    "open_return": eligible.get("open_return"),
                    "message": (
                        "Refund unlocks only after the shop or shipping system confirms "
                        "the return was received."
                    ),
                }
            return {
                "ok": False,
                "error": err,
                "refund": eligible.get("refund"),
                "message": eligible.get("message"),
                "amount": eligible.get("amount"),
            }
        correct = float(eligible["amount"])
        # Always pay the confirmed return amount — never a customer-typed wrong figure
        amount_corrected = amount is not None and abs(float(amount) - correct) > 0.01
        amount = correct
        ret = eligible.get("return") or {}
        key = idempotency_key or f"ref-{_sid()}-{order_id}-ret{ret.get('id')}-{amount:.2f}"
    else:
        if amount is None:
            return {"ok": False, "error": "amount_required"}
        amount = float(amount)
        existing = get_refunds(order_id)
        active = [r for r in existing if (r.get("status") or "").lower() in {"processed", "pending", "approved"}]
        paid = sum(float(r.get("amount") or 0) for r in active)
        total = float(order.get("total") or 0)
        if paid >= total - 0.01 and total > 0:
            return {
                "ok": False,
                "error": "already_refunded",
                "message": f"Order {order_id} is already fully refunded (${paid:.0f}).",
                "refunds": active,
            }
        if paid + amount > total + 0.01:
            return {
                "ok": False,
                "error": "refund_cap",
                "message": f"Already refunded ${paid:.0f} of ${total:.0f} — cannot refund ${amount:.0f} more.",
                "refunds": active,
            }
        key = idempotency_key or f"ref-{_sid()}-{order_id}-{amount:.2f}"

    with get_db() as conn:
        existing_key = conn.execute("SELECT * FROM refunds WHERE idempotency_key=?", (key,)).fetchone()
        if existing_key:
            return {"ok": False, "error": "already_refunded", "duplicate": True, "refund": row_to_dict(existing_key)}
        # Same amount already paid
        for r in get_refunds(order_id):
            if (r.get("status") or "").lower() in {"processed", "pending", "approved"} and abs(
                float(r.get("amount") or 0) - float(amount)
            ) < 0.01:
                return {
                    "ok": False,
                    "error": "already_refunded",
                    "refund": r,
                    "message": f"Order {order_id} already has a ${float(r['amount']):.0f} refund ({r['status']}).",
                }
        conn.execute(
            "INSERT INTO refunds (shop_id, order_id, amount, status, reason, requested_at, approved_by, idempotency_key) VALUES (?,?,?,?,?,?,?,?)",
            (
                _sid(),
                order_id,
                float(amount),
                "processed",
                reason,
                datetime.now(timezone.utc).isoformat(),
                "shopbot",
                key,
            ),
        )
        row = conn.execute("SELECT * FROM refunds WHERE idempotency_key=?", (key,)).fetchone()
        out: dict[str, Any] = {"ok": True, "refund": row_to_dict(row), "amount": float(amount)}
        if amount_corrected:
            out["corrected"] = True
        return out


def search_catalog(
    query: str | None = None,
    color: str | None = None,
    category: str | None = None,
    product_id: str | None = None,
) -> list[dict[str, Any]]:
    sql = """
        SELECT v.*, p.name, p.brand, p.category, p.description, p.occasion_tags, p.department, p.materials, p.care_notes
        FROM variants v JOIN products p ON p.product_id = v.product_id
        WHERE v.shop_id=? AND p.active=1
    """
    params: list[Any] = [_sid()]
    if product_id:
        sql += " AND p.product_id=?"
        params.append(product_id)
    if color:
        sql += " AND lower(v.color)=lower(?)"
        params.append(color)
    if category:
        sql += " AND lower(p.category)=lower(?)"
        params.append(category)
    if query:
        tokens = [t for t in re.findall(r"[a-z0-9]+", query.lower()) if t not in {"in", "the", "a", "of", "me", "please"}]
        if not tokens:
            tokens = [query.lower()]
        for t in tokens:
            sql += " AND (lower(p.name) LIKE ? OR lower(p.brand) LIKE ? OR lower(v.sku) LIKE ? OR lower(v.color) LIKE ? OR lower(p.description) LIKE ?)"
            q = f"%{t}%"
            params.extend([q, q, q, q, q])
    with get_db() as conn:
        rows = rows_to_list(conn.execute(sql, params).fetchall())
        for r in rows:
            img = conn.execute(
                "SELECT * FROM product_images WHERE shop_id=? AND variant_id=? ORDER BY is_primary DESC LIMIT 1",
                (_sid(), r["variant_id"]),
            ).fetchone()
            r["image"] = row_to_dict(img)
        return rows


def products_by_category(category: str) -> list[dict[str, Any]]:
    with get_db() as conn:
        return rows_to_list(
            conn.execute(
                "SELECT * FROM products WHERE shop_id=? AND lower(category)=lower(?) AND active=1",
                (_sid(), category),
            ).fetchall()
        )


def get_variant(variant_id: str) -> dict[str, Any] | None:
    with get_db() as conn:
        row = conn.execute(
            """
            SELECT v.*, p.name, p.brand, p.category, p.description, p.occasion_tags, p.materials, p.care_notes
            FROM variants v JOIN products p ON p.product_id=v.product_id
            WHERE v.shop_id=? AND v.variant_id=?
            """,
            (_sid(), variant_id),
        ).fetchone()
        return row_to_dict(row)


def variants_for_product(product_id: str) -> list[dict[str, Any]]:
    return search_catalog(product_id=product_id)


def images_for_variant(variant_id: str, limit: int = 4) -> list[dict[str, Any]]:
    with get_db() as conn:
        return rows_to_list(
            conn.execute(
                "SELECT * FROM product_images WHERE shop_id=? AND variant_id=? ORDER BY is_primary DESC, angle LIMIT ?",
                (_sid(), variant_id, limit),
            ).fetchall()
        )


def find_by_barcode(code: str) -> dict[str, Any] | None:
    with get_db() as conn:
        row = conn.execute(
            """
            SELECT v.*, p.name, p.brand, p.category, p.description
            FROM variants v JOIN products p ON p.product_id=v.product_id
            WHERE v.shop_id=? AND v.barcode=?
            """,
            (_sid(), code),
        ).fetchone()
        return row_to_dict(row)


def list_lookbooks(occasion: str | None = None) -> list[dict[str, Any]]:
    with get_db() as conn:
        if occasion:
            rows = conn.execute(
                "SELECT * FROM lookbooks WHERE shop_id=? AND lower(occasion)=lower(?)",
                (_sid(), occasion),
            ).fetchall()
        else:
            rows = conn.execute("SELECT * FROM lookbooks WHERE shop_id=?", (_sid(),)).fetchall()
        out = rows_to_list(rows)
        for lb in out:
            lb["variant_ids"] = loads(lb.pop("variant_ids_json"), [])
        return out


def queue_sms(
    phone: str,
    body: str,
    *,
    session_id: str | None = None,
    order_id: str | None = None,
) -> dict[str, Any]:
    """Queue an outbound SMS and persist it for Ops visibility."""
    shop = get_shop() or {}
    from_phone = shop.get("support_phone") or shop.get("sms_from") or "+15550001111"
    with get_db() as conn:
        cur = conn.execute(
            "INSERT INTO sms_outbox (shop_id, session_id, order_id, to_phone, from_phone, body, status) VALUES (?,?,?,?,?,?,?)",
            (_sid(), session_id, order_id, phone, from_phone, body, "queued"),
        )
        sms_id = cur.lastrowid
    return {
        "ok": True,
        "id": sms_id,
        "channel": "sms",
        "shop_id": _sid(),
        "from": from_phone,
        "to": phone,
        "body": body,
        "order_id": order_id,
        "session_id": session_id,
        "status": "queued",
        "segments": max(1, (len(body) + 159) // 160),
    }


def list_sms(limit: int = 30) -> list[dict[str, Any]]:
    with get_db() as conn:
        return rows_to_list(
            conn.execute(
                "SELECT * FROM sms_outbox WHERE shop_id=? ORDER BY id DESC LIMIT ?",
                (_sid(), limit),
            ).fetchall()
        )


def get_style_profile(customer_id: int) -> dict[str, Any]:
    cust = get_customer(customer_id)
    if not cust:
        return {}
    return loads(cust.get("style_profile_json"), {})


def save_style_profile(customer_id: int, profile: dict[str, Any]) -> dict[str, Any]:
    with get_db() as conn:
        conn.execute(
            "UPDATE customers SET style_profile_json=? WHERE id=? AND shop_id=?",
            (dumps(profile), customer_id, _sid()),
        )
    return profile


def get_or_create_cart(session_id: str, customer_id: int | None = None) -> dict[str, Any]:
    with get_db() as conn:
        row = conn.execute(
            "SELECT * FROM carts WHERE shop_id=? AND session_id=?",
            (_sid(), session_id),
        ).fetchone()
        if row:
            d = row_to_dict(row)
            assert d
            d["items"] = loads(d.pop("items_json"), [])
            return d
        cart_id = f"cart-{uuid4().hex[:10]}"
        conn.execute(
            "INSERT INTO carts (cart_id, shop_id, customer_id, session_id, items_json) VALUES (?,?,?,?,?)",
            (cart_id, _sid(), customer_id, session_id, "[]"),
        )
        return {"cart_id": cart_id, "shop_id": _sid(), "customer_id": customer_id, "session_id": session_id, "items": []}


def add_to_cart(session_id: str, variant_id: str, qty: int = 1, customer_id: int | None = None) -> dict[str, Any]:
    cart = get_or_create_cart(session_id, customer_id)
    items = cart["items"]
    for it in items:
        if it["variant_id"] == variant_id:
            it["qty"] += qty
            break
    else:
        v = get_variant(variant_id)
        if not v:
            return {"ok": False, "error": "variant_not_found"}
        items.append(
            {
                "variant_id": variant_id,
                "sku": v["sku"],
                "name": v["name"],
                "color": v["color"],
                "price": v["price"],
                "qty": qty,
            }
        )
    with get_db() as conn:
        conn.execute(
            "UPDATE carts SET items_json=?, customer_id=COALESCE(?, customer_id), updated_at=CURRENT_TIMESTAMP WHERE cart_id=?",
            (dumps(items), customer_id, cart["cart_id"]),
        )
    cart["items"] = items
    cart["ok"] = True
    cart["total"] = sum(float(i.get("price") or 0) * int(i.get("qty") or 0) for i in items)
    cart["count"] = sum(int(i.get("qty") or 0) for i in items)
    return cart


def remove_from_cart(
    session_id: str,
    *,
    variant_id: str | None = None,
    name_query: str | None = None,
    qty: int | None = None,
    customer_id: int | None = None,
) -> dict[str, Any]:
    """Remove one / all of a line. Matches by variant_id or fuzzy name/color."""
    cart = get_or_create_cart(session_id, customer_id)
    items = list(cart["items"] or [])
    if not items:
        cart["ok"] = False
        cart["error"] = "empty_cart"
        cart["removed"] = None
        return cart

    q = (name_query or "").lower().strip()
    q = q.replace("aurora", "aura")
    idx = None
    if variant_id:
        for i, it in enumerate(items):
            if it.get("variant_id") == variant_id:
                idx = i
                break
    if idx is None and q:
        tokens = [t for t in re.findall(r"[a-z0-9]+", q) if t not in {"the", "a", "an", "soft", "from", "cart"}]
        best_score = 0
        for i, it in enumerate(items):
            blob = f"{it.get('name') or ''} {it.get('color') or ''} {it.get('sku') or ''}".lower()
            score = sum(1 for t in tokens if t in blob)
            if "tee" in tokens and "tee" in blob:
                score += 1
            if "sneaker" in tokens and "sneaker" in blob:
                score += 1
            if score > best_score:
                best_score = score
                idx = i
        if best_score <= 0:
            idx = None

    if idx is None:
        cart["ok"] = False
        cart["error"] = "not_in_cart"
        cart["removed"] = None
        return cart

    removed = dict(items[idx])
    if qty is None or qty >= int(items[idx].get("qty") or 1):
        items.pop(idx)
    else:
        items[idx]["qty"] = int(items[idx]["qty"]) - int(qty)
        removed["qty"] = qty

    with get_db() as conn:
        conn.execute(
            "UPDATE carts SET items_json=?, customer_id=COALESCE(?, customer_id), updated_at=CURRENT_TIMESTAMP WHERE cart_id=?",
            (dumps(items), customer_id, cart["cart_id"]),
        )
    cart["items"] = items
    cart["ok"] = True
    cart["removed"] = removed
    cart["total"] = sum(float(i.get("price") or 0) * int(i.get("qty") or 0) for i in items)
    cart["count"] = sum(int(i.get("qty") or 0) for i in items)
    return cart


def cart_snapshot(session_id: str, customer_id: int | None = None) -> dict[str, Any]:
    cart = get_or_create_cart(session_id, customer_id)
    items = cart.get("items") or []
    # Attach primary image URLs for the console cart panel
    enriched = []
    for it in items:
        row = dict(it)
        imgs = images_for_variant(it["variant_id"], limit=1)
        if imgs:
            from app.config import catalog_media_url

            row["image_url"] = catalog_media_url(imgs[0].get("path") or "")
        enriched.append(row)
    cart["items"] = enriched
    cart["ok"] = True
    cart["total"] = sum(float(i.get("price") or 0) * int(i.get("qty") or 0) for i in enriched)
    cart["count"] = sum(int(i.get("qty") or 0) for i in enriched)
    return cart


def draft_order_from_cart(session_id: str) -> dict[str, Any]:
    cart = get_or_create_cart(session_id)
    if not cart["items"]:
        return {"ok": False, "error": "empty_cart"}
    total = sum(i["price"] * i["qty"] for i in cart["items"])
    shop = get_shop() or {}
    return {
        "ok": True,
        "shop_id": _sid(),
        "shop_name": shop.get("name"),
        "draft_order_id": f"DRAFT-{cart['cart_id'][-6:].upper()}",
        "items": cart["items"],
        "total": total,
        "currency": shop.get("currency") or "USD",
        "note": "Mock draft — not charged.",
    }


def shop_refund_limit() -> float:
    shop = get_shop() or {}
    return float(shop.get("refund_limit") or 100)
