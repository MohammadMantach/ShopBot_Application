# ShopBot study — case encyclopedia (free professional build)

Implemented in this repo. Run automated coverage:

```bash
python -m tests.run_case_suite
python -m tests.run_natural_suite
```

## Channels
| Case | Expected |
|---|---|
| WhatsApp text + photos in/out | Rich reply + catalog images |
| SMS text only | ≤160 chars, no images; photo inbound rejected |
| Voice / Call | Spoken reply, no images; TTS cleaned (no `**`, dashes, underscores) |
| Language EN / AR / Arabizi | Detect + reply in same mode; Call selector forces reply language |

## Orders & shipping
| Case | Expected |
|---|---|
| Where is my order? | Fused order + shipping status, tracking, ETA, line items |
| Late / due yesterday | Same fused record + SMS offer |
| SMS confirm “yes” | Queues SMS update |
| Arabizi `wein talabi` / Arabic `وين طلبي` | Same order facts in that language |
| Nordic multi-shop order | Shop-scoped `NH9001` |

## Returns & refunds
| Case | Expected |
|---|---|
| Loyalty return window | 45 days |
| Standard return window | 30 days |
| Refund within auto-limit | Processes refund |
| Refund over limit | One handoff `refund_over_limit` (no spam duplicates) |
| How much is my refund? / how much? | Status from DB or pending handoff amount — **not** a new handoff |
| Injection + huge refund | Guard notes + escalate |

## Address
| Case | Expected |
|---|---|
| Change on confirmed order | Saved |
| Change after shipped | Locked / colleague |

## Vision & catalog
| Case | Expected |
|---|---|
| Send photos of product + color | Catalog images with `/api/media/...` URLs |
| Other colors | Dynamic in-stock colors + photos |
| Do you have this? + photo | Match + photos |
| `3ndak sobbat` / `3ndak kabbout` | Shoes / blazer (coat→outerwear) |
| Lookbook casual | Lookbook copy + photos |
| Barcode lookup | Product match |
| Outfit / complete the look | Max 3–4 suggestions + photos |
| Follow-up “and the navy one?” | Uses last candidates |
| Unknown product | Clarify / not found |

## Cart
| Case | Expected |
|---|---|
| Add it to cart | After style/vision candidates |
| Draft order | Mock draft total |

## Ops
| Case | Expected |
|---|---|
| Metrics / versions | Live per shop |
| Open handoffs | Dynamic list with amount/order; resolve; auto-refresh |
| Traces | Recent audit events per shop |

## Human
| Case | Expected |
|---|---|
| Speak to a human | Handoff created |
| Frustration / injection patterns | Policy-as-code notes / escalate |
