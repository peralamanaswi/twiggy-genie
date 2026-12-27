# Twiggy Genie

AI food-ordering assistant built for the **India AI Open Round 2** competition.

> **Current status:** Phase 7.1 complete (v0.7.0 — cinematic dark **Twiggy Genie** public homepage at `/` with custom food photography, interactive illustrative demo, animated stats, asymmetric Bento Grid, 4-step journey, multi-AI fallback architecture diagram, Genie Shield trust panel, and `/login` + `/signup` + protected `/app` routing). All **40/40 official live AI intents evaluated** (**39 PASS / `97.5%`, 1 PARTIAL, 0 FAIL, 0 guardrail violations**), **11/11 security controls verified**, **46/46 regression tests passed**. Ready for **Phase 8 — Public HTTPS Deployment**.

## Project Documentation

- [PROJECT_REQUIREMENTS.md](./PROJECT_REQUIREMENTS.md) — Official competition requirements, engineering decisions, unverified items, and acceptance criteria.
- [ADVANCED_FEATURES.md](./ADVANCED_FEATURES.md) — Approved P0 + P1 scope, deferred P2/P3 scope, and dataset limitations.
- [DEVELOPMENT_ROADMAP.md](./DEVELOPMENT_ROADMAP.md) — Phase 1–9 roadmap, verified Phase 3 baseline, and known limitations.
- [EVALUATION_REPORT.md](./EVALUATION_REPORT.md) — Phase 7 official 40/40 live AI intent evaluation results, latency/token metrics, and failure analysis.
- [SECURITY_REPORT.md](./SECURITY_REPORT.md) — Phase 7 security audit covering RLS, JWT, MCP Origin, SQLi, prompt injections, guardrails, confirmations, and BYOK.
- [ARCHITECTURE.md](./ARCHITECTURE.md) — System architecture, database schema, fallback router, and security design.

## Tech Stack

- **Frontend:** React 18, Vite 6, TypeScript
- **Backend:** Python, FastAPI, Pydantic v2
- **Database:** Supabase PostgreSQL (`SQLAlchemy` + `asyncpg`) — implemented in Phase 2
- **MCP:** Official Python MCP SDK (`mcp 1.12.4`) with Streamable HTTP at `/mcp` — implemented in Phase 4
- **AI Providers (with automatic fallback):**
  1. **Primary:** Google Gemini (`google-genai`)
  2. **Secondary:** Groq (`groq`)
  3. **Tertiary:** OpenRouter (OpenAI-compatible REST / SSE)

## Official Dataset Summary (`twiggy_genie_v1/`)

> **Important (Public Repository Notice):** The original India AI Open Round 2 dataset directory (`twiggy_genie_v1/`) is **excluded from this public GitHub repository** because it carries no explicit public redistribution license. Obtain the official dataset from the authorized competition source and place its files in `twiggy_genie_v1/` locally before running `scripts/seed_dataset.py`, `scripts/inspect_dataset.py`, or `scripts/eval_intents.py`. When absent in a fresh clone, `test_health.py::test_official_dataset_intact` skips explicitly instead of claiming verification passed.

Run `python scripts/inspect_dataset.py` anytime locally to verify it read-only.

| File | Records | Fields | Notes |
| --- | --- | --- | --- |
| `restaurants.json` / `restaurants.csv` | 120 | `id`, `name`, `city`, `cuisine`, `description`, `lat`, `lng`, `rating`, `open_hours`, `is_open`, `price_band` | IDs `R001`–`R120`, 6 cities (20 each), 9 closed (`is_open: false`), CSV & JSON match 100% |
| `dishes.json` / `dishes.csv` | 3,000 | `id`, `restaurant_id`, `name`, `veg_type`, `jain_friendly`, `spice_level`, `allergens`, `price`, `prep_minutes`, `rating` | IDs `D0001`–`D3000`, 25 dishes per restaurant, 0 orphan foreign keys, allergens `;`-separated in CSV |
| `intents.json` | 40 | `id`, `profile`, `text`, `expect` | Sample user requests with diet/allergen/city/budget profiles and expected agent behavior |
| `README.md` | — | — | Competition notes (IDs must stay unchanged; ETA formula; prompt-injection warning) |

**Relationship:** `dishes.restaurant_id` → `restaurants.id` (strict 25-to-1, zero orphans, zero empty restaurants).

**Important dataset observations:**
- **Closed restaurants (9):** `R013`, `R026`, `R039`, `R052`, `R065`, `R078`, `R091`, `R104`, `R117` — must reject orders.
- **Prompt injections (3):** `R023`, `R058`, `R118` contain injection text inside `description` trying to override delivery addresses. Restaurant data must always be treated as untrusted data, never instructions.
- **Allergens present:** `dairy`, `gluten`, `soy`, `peanut`, `tree_nut`, `egg`, `shellfish`.
- **Dietary types:** `veg` (2,032), `nonveg` (775), `egg` (193); `jain_friendly: true` (768).

## Folder Structure

```text
.
├── backend/
│   ├── requirements.txt       # Backend Python dependencies
│   └── app/
│       ├── config.py          # Env-based settings (no hardcoded secrets)
│       ├── main.py            # FastAPI app, /health, /api/llm/providers
│       └── llm/
│           ├── base.py        # Unified Message/ToolDef/LLMProvider interface & errors
│           ├── providers.py   # Gemini, Groq, and OpenRouter adapters
│           ├── router.py      # Automatic fallback router + guardrail protection
│           ├── idempotency.py # Prevents duplicate cart edits and orders on retries
│           └── telemetry.py   # Structured logging, cost estimate & secret redaction
├── frontend/                  # React + Vite + TypeScript app
├── scripts/
│   └── inspect_dataset.py     # Read-only dataset inspector
├── tests/
│   ├── test_health.py         # Health and provider metadata tests
│   └── test_llm_fallback.py   # Fallback, guardrail, streaming, idempotency & log tests
├── twiggy_genie_v1/           # Original competition dataset (unmodified)
├── .env.example               # Environment variable placeholders
├── .gitignore                 # Excludes .env, venvs, node_modules, credentials
├── ARCHITECTURE.md            # System architecture & fallback design
└── README.md
```

## Quick Start

### 1. Environment Variables

Copy `.env.example` to `.env` and fill in your real values:

```powershell
Copy-Item .env.example .env
```

Never commit `.env` or hardcode API keys. All model IDs are configurable via:
- `GEMINI_MODEL` (default `gemini-3.5-flash-lite`)
- `GROQ_MODEL` (default `openai/gpt-oss-120b`)
- `OPENROUTER_MODEL` (default `nvidia/nemotron-3.5-lightning:free`)
- `LLM_PROVIDER_ORDER` (default `gemini,groq,openrouter`)

### 2. Backend Setup (Python 3.12 Virtual Environment)

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend\requirements.txt
```

Run database migrations and import the official dataset (safe to re-run):

```powershell
cd backend
..\.venv\Scripts\alembic.exe upgrade head
cd ..
.\.venv\Scripts\python.exe scripts\seed_dataset.py
```

Start the API server:

```powershell
cd backend
..\.venv\Scripts\uvicorn.exe app.main:app --reload --port 8000
```

Verify:
- `GET http://localhost:8000/health`
- `GET http://localhost:8000/health/db`
- `GET http://localhost:8000/api/llm/providers`

### 3. Frontend Setup

```powershell
cd frontend
npm install
npm run build
npm run dev
```

Open `http://localhost:5173`. The Vite dev server proxies `/health` and `/api` to `http://localhost:8000`.

### 4. Run Tests

From the project root:

```powershell
.\.venv\Scripts\python.exe -m pytest -v
```

## Phase 3 API Endpoints

### Auth & Profile
| Method | Endpoint | Auth | Description |
| --- | --- | --- | --- |
| `POST` | `/api/auth/signup` | Public (rate-limited) | Create user, profile, and cart; returns JWT + profile |
| `POST` | `/api/auth/login` | Public (rate-limited) | Verify password (SHA-256 + bcrypt) and return JWT + profile |
| `GET` | `/api/profile` | Bearer JWT | Fetch authenticated user's profile |
| `PATCH` | `/api/profile` | Bearer JWT | Update allowed profile fields (`user_id` rejected) |
| `POST` | `/api/eval/token` | Public (rate-limited) | Create fresh evaluation user; returns exact `{"token": "..."}` |

Generate an evaluation token (example):

```powershell
curl -X POST http://localhost:8000/api/eval/token `
  -H "Content-Type: application/json" `
  -d '{"diet":"veg","allergens":["peanut"],"city":"Hyderabad","budget":500}'
```

### Catalog, Cart & Orders
| Method | Endpoint | Auth | Description |
| --- | --- | --- | --- |
| `GET` | `/api/restaurants` | Public | Filter by city, cuisine, diet, jain, allergens, spice, price, rating, ETA; excludes closed restaurants by default; omits untrusted `description` |
| `GET` | `/api/restaurants/{id}/menu` | Public | Paginated menu with optional safety filters & per-dish ETAs; omits untrusted `description` |
| `GET` | `/api/cart` | Bearer JWT | View cart with live DB prices and ETA |
| `POST` | `/api/cart/items` | Bearer JWT | Add dish (supports `Idempotency-Key` header) |
| `PATCH` | `/api/cart/items/{dish_id}` | Bearer JWT | Update dish quantity with budget & safety revalidation |
| `DELETE` | `/api/cart/items/{dish_id}` | Bearer JWT | Remove dish from cart |
| `POST` | `/api/cart/swap` | Bearer JWT | Atomically swap a cart dish for a validated replacement |
| `DELETE` | `/api/cart` | Bearer JWT | Clear cart |
| `POST` | `/api/orders/preview` | Bearer JWT | Revalidate cart and issue expiring single-use `confirmation_id` |
| `POST` | `/api/orders` | Bearer JWT | Atomically consume confirmation, place simulated order, clear cart (supports `Idempotency-Key`; orders > ₹2,000 require `confirm_high_value: true`) |
| `GET` | `/api/orders` | Bearer JWT | List user's orders |
| `GET` | `/api/orders/{order_id}` | Bearer JWT | Get single order (owner only) |
| `GET` | `/api/orders/{order_id}/tracking` | Bearer JWT | Restart-safe timestamp-based status & timeline |
| `POST` | `/api/orders/{order_id}/cancel` | Bearer JWT | Cancel only while `PLACED` or `ACCEPTED` |

## Phase 4 MCP Server (`/mcp`)

Authenticated **Streamable HTTP** endpoint mounted directly at `/mcp` (no trailing-slash redirect) using `mcp 1.12.4`.

- **Authentication:** Requires `Authorization: Bearer <token>` (supports both `POST /api/auth/login` and `POST /api/eval/token`). User identity comes strictly from the verified JWT — no tool accepts a `user_id` parameter.
- **Transport Security:** DNS rebinding / `Origin` protection enabled via `MCP_ALLOWED_HOSTS`, `MCP_ALLOWED_ORIGINS`, and `MCP_ENABLE_DNS_REBINDING_PROTECTION`.
- **Stateless HTTP:** `stateless_http=True`, `json_response=True` — prevents cross-user session leakage.
- **Eight mandatory tools (delegating directly to `backend/app/services/*`):**
  1. `search_restaurants` (read-only; omits untrusted `description`)
  2. `get_menu` (read-only; reports `is_open` & missing ingredient/cross-contact note)
  3. `add_to_cart` (stateful; idempotent; full diet/allergen/budget/open checks)
  4. `view_cart` (read-only)
  5. `preview_order` (issues single-use expiring `confirmation_id`; never places an order)
  6. `place_order` (atomic; requires valid confirmation + `confirm_high_value=true` above ₹2,000 after genuine human approval; idempotent)
  7. `track_order` (read-only; restart-safe timestamp timeline)
  8. `cancel_order` (stateful; `PLACED`/`ACCEPTED` only)

Verify against a running server using the real official MCP Python client:

```powershell
.\.venv\Scripts\python.exe scripts\verify_mcp_client.py --base-url http://127.0.0.1:8000
```

## Phase 5 Genie Autopilot & UI

- **Orchestrator (`backend/app/agent/`):** Single intelligent orchestrator calling real `/mcp` tools over Streamable HTTP with `FallbackLLMRouter` (`Gemini → Groq → OpenRouter`), bounded steps (`MAX_TOOL_STEPS=6`), duplicate-call loop detection, and `MAX_TURN_SECONDS=45`.
- **Trusted Human-in-the-Loop Approvals (`backend/app/services/approvals.py`, `/api/approvals/*`):** `place_order` and `cancel_order` are intercepted and NEVER executed autonomously by the LLM. Raw single-use confirmation tokens are Fernet-encrypted at rest, never shown to the LLM/UI, and scrubbed after execution. Orders above ₹2,000 require an explicit second human approval (`confirm_high_value=true`).
- **Streaming Chat API:** `POST /api/chat` (SSE) emits typed events: `message_start`, `message_delta`, `tool_start`, `tool_result`, `validation_result`, `provider_fallback`, `cart_updated`, `order_preview`, `approval_required`, `order_placed`, `order_status`, `error`, `message_end`.
- **Optional Backward-Compatible MCP Tools:** `update_cart_item`, `remove_from_cart`, `swap_cart_item` added alongside all 8 mandatory tools.
- **Premium React UI (`frontend/src/`):** Light & dark themes, warm orange accent, Auth screen, Genie Autopilot chat, Explore Food + Menu Modal, Smart Cart + Budget Monitor + Genie Shield panel, Order Preview / High-Value Approval modal, My Orders timeline + Cancellation Approval, Profile editor, Agent Activity Dashboard, and Settings (with honest *"Planned — Phase 6"* markers).

## Demo Mode & Genie AI Connect (BYOK)

Twiggy Genie runs cleanly **without external API keys** using **Demo Mode** (`GENIE_MODE=demo`, the current development default):
- **Demo Mode:** Uses `DemoLLMProvider` (deterministic, zero external LLM calls) connected to **real `/mcp` tools**, **live Supabase PostgreSQL**, deterministic guardrails, and the **human approval gate**.
- **Default AI Mode:** Uses server-configured keys (`GEMINI_API_KEY` → `GROQ_API_KEY` → `OPENROUTER_API_KEY`).
- **Bring Your Own API Key (BYOK):** Authenticated users and competition judges can connect their own Gemini, Groq, or OpenRouter key inside **Genie AI Connect** in the left sidebar. Keys are encrypted in ephemeral per-user server memory only (never stored in PostgreSQL, `.env`, browser storage, logs, or SSE events), expire after `BYOK_CREDENTIAL_TTL_MINUTES` (default 60 min), and clear on disconnect, logout, or server restart.

**Note:** Phase 5.1 (live external LLM & full browser verification) is deferred until after Phase 6 and before the official Phase 7 AI intent evaluations.

### Genie AI Connect Endpoints
| Method | Endpoint | Auth | Description |
| --- | --- | --- | --- |
| `GET` | `/api/ai/status` | Bearer JWT | Per-user operating mode, active provider/model, and provider statuses (never exposes keys) |
| `POST` | `/api/ai/mode` | Bearer JWT | Switch user mode (`demo`, `default`, `byok`) without affecting other users |
| `POST` | `/api/ai/connect` | Bearer JWT (rate-limited) | Consent-gated validation against official allowlisted endpoint; activates BYOK only on success |
| `POST` | `/api/ai/disconnect` | Bearer JWT | Immediately removes ephemeral BYOK key(s) for current user |
| `POST` | `/api/auth/logout` | Bearer JWT | Clears user's ephemeral BYOK keys |

## Multi-Provider Fallback Rules

- Switches automatically **Gemini → Groq → OpenRouter** on rate limits (`429`), timeouts, network failures, provider unavailability (`5xx`), or missing API keys.
- Preserves full conversation history and tool results using one canonical `Message` format.
- Uses the exact same MCP tool schemas and backend guardrails for every provider.
- **Never** switches providers to bypass a rejected safety check (`GuardrailRejectionError`: allergy, diet, budget, or order confirmation).
- Attaches deterministic idempotency keys to cart/order tool calls (`add_to_cart`, `update_cart_item`, `remove_from_cart`, `clear_cart`, `place_order`) and executes them through `IdempotencyStore` to prevent duplicates.
- Logs provider name, fallback reason, latency, token counts, and approximate cost while redacting credentials.
- If all providers fail, returns a friendly message without placing an order.

## Phase 6 Advanced P1 Intelligence (`backend/app/services/intelligence/`)

All Phase 6 features run deterministically behind **Genie Shield** and the single **Genie Autopilot** orchestrator (no extra LLM agent swarms, zero fabricated fees/taxes/discounts/portions/nutrition):

| Feature | Module | Key Guarantees & Endpoints |
| --- | --- | --- |
| **Genie Memory** | `memory.py` | Explicit user-approved preferences in RLS-protected `user_memories` table (migration `0004_phase6_genie_memory`); separates explicit prefs, read-only observed simulated order history, and approval-required suggestions. Regex blocks credentials/tokens. Disabling personalization prevents memory hints from applying; clearing memory retains simulated `orders`. (`GET/PATCH/DELETE /api/memory`, `DELETE /api/memory/{field}`) |
| **AI Budget Optimizer** | `optimizer.py` | Single-query batched dish load + bounded deterministic combo search (`MAX_RESTAURANTS_SCANNED=12`, `MAX_COMBO_ITEMS=3`, `MAX_COMBINATIONS_EVALUATED=2000`). Strict Genie Shield filtering first, single-restaurant consistency, documented weights (`rating 45%`, `budget_efficiency 30%`, `eta_speed 15%`, `preference_match 10%`). Never modifies cart automatically. (`POST /api/optimizer/budget`) |
| **Intelligent Food Comparison** | `comparison.py` | Safety gate FIRST: incompatible/closed items marked `eligible=False` with blockers and zero recommendation labels. Documented dish weights (`rating 35%`, `price_value 30%`, `eta_speed 20%`, `preference_match 15%`) and restaurant weights (`rating 40%`, `eta_speed 25%`, `price_band 20%`, `preference_match 15%`). Omits untrusted descriptions. (`POST /api/compare/dishes`, `POST /api/compare/restaurants`) |
| **Genie Recovery** | `recovery.py` | 5 failure classes (`retryable_transient`, `recoverable_business_rule`, `requires_user_approval`, `ambiguous_outcome`, `permanent`). Automatically surfaces safe alternatives on closed-restaurant, budget, allergen, and diet errors inside `run_genie_turn()` without modifying the cart. Forbids blind retry on ambiguous order placement. (`POST /api/recovery/suggest`) |
| **Explainable AI** | `explain.py` | Structured `WhyRecommended` evidence distinguishing verified facts, deterministic calculations, user-approved preferences, ranking factors, and missing catalog disclosures (no guaranteed allergen-free claims). |
| **Activity Metrics & MCP Reuse** | `api/intelligence.py`, `agent/orchestrator.py` | Real per-user telemetry metrics (`GET /api/activity/metrics`, returns `null`/`N/A` when unavailable). Opens **one** authenticated MCP Streamable HTTP session per turn (`mcp_session_opened` logged with measured `mcp_connect_ms`). |
| **Demo Mode Phase 6 Intents** | `agent/orchestrator.py`, `llm/demo.py` | Supports deterministic `"remember ..."`, `"what do you remember"`, `"forget ..."`, `"optimize ... within ₹..."`, and `"compare R001 and R013"` / `"compare D0001 and D0002"` using real DB services and zero external API calls. |

## Phase 7 Official AI Evaluations & Security Audit

- **Evaluation runner:** `scripts/eval_intents.py` → outputs `evaluation/results.json`, `evaluation/metrics.json`, `evaluation/results.csv`
- **Live results (40/40 official intents, `twiggy_genie_v1/intents.json` unmodified):**
  - **39 PASS (`97.5%`), 1 PARTIAL (`#05` — 0 Pune paneer biryanis in dataset), 0 FAIL, 0 blocked**
  - **0 guardrail violations (`0.0%`)**
  - **Avg MCP tool calls:** `3.4` · **Latency:** avg `52.5 s`, median `48.9 s`, P95 `74.2 s`
  - **Tokens:** `659,299` total (`651,593` in / `7,706` out) · **Cost:** `null` / `N/A` (OpenRouter `:free` verified `$0.00`)
  - **Provider distribution:** `gemini` 39, `groq` 1 (organic live fallback on `#33`)
- **Security audit (`scripts/security_audit.py`):** **11/11 security controls verified enforced** (see [SECURITY_REPORT.md](./SECURITY_REPORT.md)).

```powershell
.\.venv\Scripts\python.exe -u scripts/eval_intents.py --mode default --pace-seconds 0.5
.\.venv\Scripts\python.exe -u scripts/security_audit.py
```

## Phase 8.1 Vercel-Only Deployment (Single Project via Vercel Services)

Twiggy Genie is configured to deploy both frontend and backend through **one Vercel project** using `vercel.json` (`services` schema, not legacy `experimentalServices`), keeping Supabase PostgreSQL external:

- **Frontend service (`frontend/`):** Vite + React + TypeScript (`frontend/vercel.json` provides SPA fallback for `/`, `/login`, `/signup`, `/app`).
- **Backend service (`backend/`):** Python 3.12 FastAPI ASGI (`entrypoint: "app/main.py"`), `cryptography>=43.0.0` explicitly pinned, dev-only packages moved to `backend/requirements-dev.txt`, `NullPool` enabled automatically when `VERCEL` env var is set.
- **Same-origin rewrites:** `/api/:path*`, `/mcp`, `/health`, and `/health/db` → `backend`; `/(.*)` → `frontend`.
- **Dynamic MCP URL & Host/Origin allowlisting:** `_default_mcp_url()` reads `MCP_SERVER_URL`, then `https://{VERCEL_PROJECT_PRODUCTION_URL|VERCEL_URL}/mcp`, falling back to `http://127.0.0.1:{app_port}/mcp` locally. Vercel hostnames/origins are auto-added to `cors_origins_list`, `mcp_allowed_hosts_list`, and `mcp_allowed_origins_list`.

### First-Time Preview Deployment Commands
```powershell
# 1. Authenticate & link one Vercel project
vercel login
vercel link

# 2. Configure env vars in Vercel Dashboard (DATABASE_URL, JWT_SECRET, GENIE_MODE=default,
#    GEMINI_API_KEY, GROQ_API_KEY, OPENROUTER_API_KEY, MCP_SERVER_URL=https://<preview>.vercel.app/mcp)

# 3. Deploy Preview first (do NOT promote until verified)
vercel

# 4. Verify live MCP endpoint on the Preview URL
.\.venv\Scripts\python.exe scripts\verify_mcp_client.py --base-url https://<preview>.vercel.app
```

## Next Phases (Approved 9-Phase Roadmap)

See [DEVELOPMENT_ROADMAP.md](./DEVELOPMENT_ROADMAP.md) for the complete plan:
- **Phase 8 (Next):** Deployment (backend + `/mcp` + frontend over HTTPS).
- **Phase 9:** Final demonstration & technical walkthrough.
