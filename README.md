# ShopBot Professional Complete (All Free)

CPaaS-grade order-support and visual shopping agent from your **CPaaS Agent** decks — runs locally at **$0**.

## What you get

- **Channels:** WhatsApp / SMS / Voice **simulators** + same agent brain  
- **Orders:** status, SMS update offer, address rules, fused shipping record  
- **Returns/refunds:** policy RAG + **policy-as-code** refund limit → human handoff  
- **Vision:** product photos in/out, other colors, similar items, barcode lookup  
- **Style:** complete-the-look / occasion — **best 3–4** catalog suggestions  
- **Commerce:** add to cart, draft order, saved style profile  
- **Ops desktop:** handoffs, traces (PII redacted), metrics, versions  

Paid WhatsApp Business / real phone numbers are **not required** (optional later).

## Quick start

```bash
cd ShopBot_Application
python -m venv .venv

# Windows PowerShell
.\.venv\Scripts\Activate.ps1

pip install -r requirements.txt
copy .env.example .env
python -m app.seed
python -m app.main
```

Open **http://127.0.0.1:8000** (chat) and **http://127.0.0.1:8000/ops** (ops).

### Live AI (recommended — still free)

1. Get a free key: [Google AI Studio](https://aistudio.google.com/apikey) (Gemini) and/or [Groq](https://console.groq.com/)
2. Either paste it in the yellow banner on the home page, **or** put it in `.env`:
   ```
   GEMINI_API_KEY=your_key_here
   ```
3. Hard-refresh the browser. Live signal should show `gemini · live`.

With a key:
- Replies are **dynamically written** by the model from tool facts (not static scripts)
- **Real photos** are analyzed with Gemini vision
- **Call** mode talks continuously (listen → speak → you can interrupt)

Without a key the app still runs on the heuristic brain.

## Multi-store service

ShopBot is **not hard-wired to one brand**. Pick a store in the UI (or send `X-Shop-Id`).

| shop_id | Store | Demo phone | Notes |
|---------|-------|------------|--------|
| `aura` | Aura Shop (fashion) | `+15551230001` Sara / `+15551230002` Omar | Orders `48213`, `55101` |
| `nordic` | Nordic Home | `+15551230003` Lina | Order `NH9001`, furniture/decor |

Real product photos live in `data/catalog/images/`. How to add another store: [STORES.md](STORES.md).

## Learning map (decks → code)

| Deck stage | Code |
|------------|------|
| Inputs & fusion | `app/fusion/normalize.py`, `shop_api.fused_order_record` |
| Knowledge / RAG | `app/knowledge/rag.py`, `data/knowledge/policies/` |
| Rules | `app/rules/policy.py` |
| Multi-agent orchestration | `app/agents/orchestrator.py` |
| Channels | `app/output/formatters.py` + web tabs |
| Vision & style | `app/vision/pipeline.py` |
| Logging | `app/logging_tracing/` |
| Handoff | `app/handoff/` + `/ops` |
| Versioning | `agent_versions` table + `SHOPBOT_VERSION` |

## Try

1. WhatsApp: `Where is my order? It was due yesterday.` → then `Yes please`  
2. `Can I return this after 40 days?` (Sara = loyalty yes)  
3. `Send me photos of Aura Runner in red`  
4. Upload any dark/red image + `Do you have this?`  
5. `Complete the look` → `Add it to cart` → `Draft order`  
6. Switch to Omar → `I want a refund of 250 dollars` → handoff in Ops  
7. Call tab: start call → `Where is my order?` (browser TTS)  
