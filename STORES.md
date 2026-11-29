# ShopBot as a multi-store service

ShopBot is **store-agnostic**. Every request is scoped by `shop_id` (header `X-Shop-Id` or body/query `shop_id`).

## Demo stores seeded

| shop_id | Name | Domain | Demo phone | Sample order |
|---------|------|--------|------------|--------------|
| `aura` | Aura Shop | Apparel / fashion | `+15551230001`, `+15551230002` | `48213`, `55101` |
| `nordic` | Nordic Home | Home / furniture | `+15551230003` | `NH9001` |

Each store has its own:
- catalog (products, variants, **real photos**)
- customers & addresses
- orders, shipments, refunds
- return-window / refund-limit rules
- policy docs under `data/knowledge/{shop_id}/`

## Onboard a new store

1. Insert a row in `shops` (or extend `app/seed.py`).
2. Load products / variants / images under that `shop_id`.
3. Add customers + sample orders for testing.
4. Add policy markdown in `data/knowledge/{shop_id}/`.
5. Call the API with `X-Shop-Id: your_shop`.

No Aura-specific logic is required in the agent — catalog search, vision, and policies are shop-scoped.

## API

```http
POST /api/chat
X-Shop-Id: nordic
{"text":"Where is my order?","phone":"+15551230003","channel":"whatsapp"}
```
