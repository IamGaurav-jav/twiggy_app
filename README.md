# Twiggy Genie — Order Food From Any AI Assistant, Over MCP

> **India AI Open · Round 2 · AI Engineer (Build)**
> A full-stack food-ordering commerce backend, an authenticated remote **Streamable HTTP MCP server** (`/mcp`), and **Genie**, a streaming AI web agent that consumes those exact MCP tools — built on a **100% free Python + Supabase Postgres + Gemini stack**.

- **Live App URL:** https://twiggy-genie-kdx2.onrender.com
- **Remote MCP Endpoint:** https://twiggy-genie-kdx2.onrender.com/mcp
- **Public GitHub Repo:** https://github.com/IamGaurav-jav/twiggy_app

---

## Features Built

### Mandatory Requirements (M1–M6)
- **M1 Auth & Profile:** Sign up, log in, log out, PBKDF2-HMAC-SHA256 password hashing, SHA-256-hashed opaque `twg_...` bearer tokens. Profile stores city, address, coordinates, diet (`veg`, `jain`, `eggetarian`, `nonveg`), allergens (with alias normalization), and default budget. Every cart, confirmation, order, and conversation is strictly isolated per `user_id`.
- **M2 Commerce API:** Seeded idempotently from `data/restaurants.json` (120 restaurants, `R001`–`R120`) and `data/dishes.json` (3,000 dishes, `D0001`–`D3000`). Search filters by city, cuisine, rating, price, spice (`0`–`5`), diet, allergens, open status, and **Haversine ETA = prep time + distance-based travel**. Closed restaurants (`R013`, `R026`, `R039`, `R052`, `R065`, `R078`, `R091`, `R104`, `R117`) cannot take orders. Order lifecycle: `PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED` (or `CANCELLED` during `PLACED`/`ACCEPTED`).
- **M3 Remote MCP Server (`/mcp`):** Official **MCP Python SDK v2 (`MCPServer`)** over **stateless Streamable HTTP** with per-user Bearer token authentication (`401` on invalid/missing token). Exposes typed schemas for all 8 required tools (`search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`) plus 4 multi-turn helpers (`update_cart_item`, `remove_from_cart`, `clear_cart`, `get_past_orders`).
- **M4 Genie Web Agent:** Connects to `/mcp` over real HTTP using `streamable_http_client` + the user's Bearer token (zero DB bypass). Multi-turn edits (`"make it two"`, `"swap the paneer for something less spicy"`), asks one clarifying question when ambiguous, always previews and waits for explicit `"yes"` before ordering.
- **M5 Code-Enforced Guardrails:** Allergen blocking (including implicit `egg` block on `veg_type=egg`), diet matrix (`jain ⊂ veg ⊂ eggetarian ⊂ nonveg`), closed-restaurant blocking, single-restaurant cart rule, single-use 5-min `confirmation_id` bound to `(user_id, cart_version, cart_hash, delivery_address)`, `> ₹2,000` double-confirmation gate, and 3-layer prompt-injection defense against all 8 injected descriptions (`R007`, `R023`, `R041`, `R058`, `R077`, `R096`, `R111`, `R118`).
- **M6 Evals Harness:** `evals/run_evals.py` runs 25–40 intents from `data/intents.json` + 5 adversarial/multi-turn cases with fresh isolated users via `POST /api/eval/token` and writes `evals/results.json` & `evals/results.md`.

### Good-to-Have (G1–G3) & Bonuses
- **G1 Streaming Replies + Readable Tool-Call Trace:** SSE streaming with collapsible MCP tool trace, args, latency ms, guardrail-block badges, and injection-neutralized badges.
- **G2 Preference Memory:** `"Your Usual"` quick-reorder chips computed from past non-cancelled orders.
- **G3 Live Order Tracking in Chat:** Inline SSE tracker card (`GET /api/orders/{id}/stream`) progressing live through all 5 stages with cancellation button while eligible.
- **Bonus — Hinglish:** Understands and responds naturally in Roman-script Hinglish (*"kuch spicy veg lao 300 ke andar, no peanuts"*, *"do kar do"*, *"haan order kar do"*).
- **Bonus — Time-of-Day & Weather Suggestions:** IST meal-slot suggestions + live Open-Meteo weather (no API key required, graceful fallback).
- **Bonus — Voice Ordering:** Speech-to-text mic button + optional text-to-speech reply toggle via browser Web Speech API.

---

## Automated Evaluator Contract: Getting a Test Token

Create a fresh, isolated user with a specific profile and receive a Bearer token usable directly against `/mcp`:

```bash
curl -X POST https://twiggy-genie-kdx2.onrender.com/api/eval/token \
  -H "Content-Type: application/json" \
  -d '{
    "diet": "veg",
    "allergens": ["peanut"],
    "city": "Bengaluru",
    "budget": 500
  }'
```

Response (`201 Created`):
```json
{
  "token": "twg_xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx",
  "user": {
    "id": "usr_...",
    "diet": "veg",
    "allergens": ["peanut"],
    "city": "Bengaluru",
    "budget": 500,
    "address": "42 Indiranagar 100ft Rd, Bengaluru 560038"
  }
}
```

Use that token on the remote Streamable HTTP MCP endpoint:
```text
POST <BASE_URL>/mcp
Authorization: Bearer twg_xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx
```

---

## Connect a Real MCP Client

### MCP Inspector
```bash
npx @modelcontextprotocol/inspector
```
Select **Streamable HTTP**, URL: `<BASE_URL>/mcp`, add header `Authorization: Bearer <TOKEN>`.

### Cursor (`~/.cursor/mcp.json`)
```json
{
  "mcpServers": {
    "twiggy-genie": {
      "url": "<BASE_URL>/mcp",
      "headers": {
        "Authorization": "Bearer <TOKEN>"
      }
    }
  }
}
```

### Claude Desktop (via `mcp-remote`)
```json
{
  "mcpServers": {
    "twiggy-genie": {
      "command": "npx",
      "args": [
        "-y",
        "mcp-remote",
        "<BASE_URL>/mcp",
        "--header",
        "Authorization: Bearer <TOKEN>"
      ]
    }
  }
}
```
*(You can also generate a personal token and copy ready-made JSON directly from the **Connect Claude / Cursor (MCP)** button inside the Genie web app.)*

---

## Local Setup & Run

### 1. Backend (SQLite zero-config locally)
```bash
cd twiggy_app
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
# Add your free Gemini key from https://aistudio.google.com/ to .env as GEMINI_API_KEY=...
uvicorn app.main:asgi_app --reload --port 8000
```
On first startup, tables are created and `restaurants.json` + `dishes.json` are seeded automatically (`120` restaurants, `3,000` dishes).

### 2. Frontend Build (already built into `app/static/`)
```bash
cd web
npm install
npm run build
```

### 3. Run Automated Tests
```bash
pytest -v
```
Tests verify seeding/IDs, auth & cross-user isolation, allergen/diet/closed-restaurant blocks, `confirmation_id` lifecycle (missing, invalid, stale, expired, reused, `> ₹2,000` double confirm), all 8 prompt-injected descriptions, address hijack defense, and the **real HTTP Streamable MCP protocol** end to end.

### 4. Run End-to-End Evals (M6)
With the server running and `GEMINI_API_KEY` set in `.env`:
```bash
python evals/run_evals.py --base-url http://127.0.0.1:8000 --count 25 --delay-ms 4500
```
*(Use `--count 40` to run all 40 sample intents + 5 adversarial/multi-turn cases.)*

---

## Eval Results (M6)

> Run `python evals/run_evals.py --count 25` after adding your `GEMINI_API_KEY` and paste the generated summary table from `evals/results.md` here.

| Metric | Value |
| --- | --- |
| Intents evaluated | _Run `evals/run_evals.py` to populate_ |
| Task success rate | _Pending live Gemini run_ |
| Constraint violations | _Pending (code guardrails tested: 0 in pytest)_ |
| Avg tool calls / intent | _Pending_ |
| Latency (avg / p95) | _Pending_ |
| Cost | `$0.00` (Gemini free tier) |

---

## Test Logins & Feature Status

- **Instant guest / test user (1 click in UI):** Click **"Try Instant Demo Guest"** on the login screen (calls `POST /api/eval/token` with your chosen city/diet/allergens/budget).
- **Automated test token:** `POST https://twiggy-genie-kdx2.onrender.com/api/eval/token` (see above).
- **Sign up:** Create any email/password account directly on the live site.

| Requirement | Status |
| --- | :---: |
| M1 Auth, profile & per-user isolation | Done |
| M2 Commerce API, Haversine ETA & simulator | Done |
| M3 Remote Streamable HTTP MCP (`/mcp`, 8 required + 4 helper tools) | Done |
| M4 Genie agent (multi-turn, clarify, preview & confirm) | Done |
| M5 Code guardrails (allergens, diet, closed, `confirmation_id`, `>₹2,000`, 8 prompt injections) | Done |
| M6 Reproducible eval script (`evals/run_evals.py`) | Done *(live run depends on Gemini free-tier availability)* |
| G1 Streaming chat + collapsible tool-call trace | Done |
| G2 Preference memory (`"Your Usual"`) | Done |
| G3 Live SSE order tracking in chat | Done |
| Bonus: Hinglish, Time/Weather picks, Voice mic + TTS | Done |

---

## AI Usage Log

Built solo with **Antigravity (AI pair-programming assistant)** for scaffolding, debugging production issues (Render TLS loopback `/mcp` URL, SQLAlchemy `expire_on_commit` stale cart, `mcp` SDK v2 migration, Gemini model discovery/fallback), frontend styling, test authoring, and documentation. All architecture decisions, dataset verification, GitHub/Supabase/Render deployment, and code review were verified directly by the author.

---

## Free Production Deployment (Supabase Postgres + Render)

1. **Database (Supabase Free):** Create a project in Supabase → **Connect** → copy the **Session pooler** URI (IPv4, port `5432`, `postgresql://postgres.<ref>:<password>@aws-0-<region>.pooler.supabase.com:5432/postgres`).
   - *Note:* `app/db.py` automatically normalizes `postgresql://` → `postgresql+psycopg://`, enables SSL, and disables prepared statements if port `6543` is used.
2. **Backend + Frontend (Render Free Web Service):**
   - Push `twiggy_app/` to a **public GitHub repo**.
   - On Render, create a new **Web Service** using **Docker** (`Dockerfile` builds the React SPA in Stage 1 and runs FastAPI/Uvicorn in Stage 2).
   - Set environment variables: `DATABASE_URL`, `GEMINI_API_KEY`, `GEMINI_MODEL=gemini-2.5-flash`.
   - Deploy! Tables and dataset seed automatically on boot.

See [ARCHITECTURE.md](ARCHITECTURE.md) for system diagrams, formulas, guardrail design, and walkthrough notes.
