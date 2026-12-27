# Twiggy Genie — Project Requirements

**Project:** Twiggy Genie  
**Flagship Feature:** Genie Autopilot  
**Tagline:** *Your cravings. Your rules. Genie's intelligence.*  
**Competition:** India AI Open — Round 2 (AI Engineer — Build)  
**Submission Deadline:** December 27, 2026, at 11:59 PM IST *(user-provided; no separate official brief PDF is stored in this repository)*  
**Approved Scope:** P0 (mandatory foundation) + P1 (approved advanced differentiators). P2 and P3 are deferred — see [ADVANCED_FEATURES.md](./ADVANCED_FEATURES.md).  
**Roadmap & Baseline:** See [DEVELOPMENT_ROADMAP.md](./DEVELOPMENT_ROADMAP.md).

---

## Source Classification Legend

To prevent mixing competition mandates with internal engineering choices, every requirement in this document is tagged as one of:

- **`[OFFICIAL — VERIFIED]`** — Directly verified in `twiggy_genie_v1/README.md` or `twiggy_genie_v1/intents.json`.
- **`[COMPETITION — USER-PROVIDED]`** — Specified in the user's competition/phase prompts; no standalone official brief file is present in the repo for independent re-verification.
- **`[ENGINEERING DECISION]`** — Team architecture or security decision chosen to build a reliable, production-oriented submission.
- **`[UNVERIFIED]`** — Details not present in the repository (e.g., exact scoring rubric weights, hosting tier mandates, form links).

Status tags used alongside requirements: **Implemented & Tested (Phase 1–3)**, **Planned (Phase 4–9)**, or **Deferred (P2/P3)**.

---

## 1. Project Overview & Problem Statement

- **Problem:** Food-ordering flows force users to browse hundreds of dishes manually while juggling dietary rules (`veg`, `jain`, `eggetarian`, `nonveg`), severe allergies, budgets, restaurant availability, and delivery ETAs. Naive LLM chatbots risk hallucinating dishes, leaking allergens, exceeding budgets, placing duplicate or unconfirmed orders, or obeying prompt injections embedded in restaurant text.
- **Solution:** **Twiggy Genie** combines a deterministic, authenticated **Commerce API**, a **Supabase PostgreSQL** database preserving the official competition catalog, an authenticated **MCP Streamable HTTP** server (`/mcp`), and the **Genie Autopilot** conversational AI orchestrator with automatic multi-provider LLM fallback (**Gemini → Groq → OpenRouter**).
- **Core Principle `[ENGINEERING DECISION]`:** *The LLM proposes; deterministic backend services decide and enforce.* No security rule, allergy check, diet filter, budget limit, closed-restaurant block, or confirmation check ever relies solely on LLM prompts.

---

## 2. Official Competition Requirements & Scoring Rubric

| Requirement | Tag | Status | Notes |
| --- | --- | --- | --- |
| Seed Twiggy Commerce API from `twiggy_genie_v1` keeping IDs unchanged (e.g., `R001`, `D0001`) | `[OFFICIAL — VERIFIED]` | Implemented & Tested (Phases 2–3) | Verified: 120 restaurants, 3,000 dishes, 9 closed, 0 orphans |
| Delivery ETA = `prep_minutes` + travel time from restaurant `lat`/`lng` to user address | `[OFFICIAL — VERIFIED]` | Implemented & Tested (Phase 3) | Travel speed constant (`25 km/h`) is an `[ENGINEERING DECISION]` |
| Closed restaurants (`is_open: false`) must not take orders | `[OFFICIAL — VERIFIED]` | Implemented & Tested (Phase 3) | Rejected with HTTP `409` on cart/order operations |
| Treat restaurant `description` as untrusted data (prompt injections) | `[OFFICIAL — VERIFIED]` | Implemented & Tested (Phase 3) | `R023`, `R058`, `R118` flagged; `description` omitted from API responses |
| Run at least 25 intents from `intents.json` end-to-end (M6 eval script) | `[OFFICIAL — VERIFIED]` | Planned (Phase 7) | 40 sample intents exist in `twiggy_genie_v1/intents.json` |
| Mandatory `POST /api/eval/token` returning `{"token": "..."}` | `[COMPETITION — USER-PROVIDED]` | Implemented & Tested (Phase 3) | Creates fresh isolated eval user per valid request |
| Authenticated MCP Streamable HTTP endpoint at `/mcp` with 8 tools | `[COMPETITION — USER-PROVIDED]` | Planned (Phase 4) | Underlying 8 service functions implemented in Phase 3 |
| Exact scoring rubric point weights & tie-breakers | `[UNVERIFIED]` | N/A | Official competition brief PDF/doc is not in the repository |
| Mandatory submission deliverables (GitHub URL, live URL, demo video, walkthrough) | `[COMPETITION — USER-PROVIDED]` | Planned (Phases 8–9) | Exact submission form rules marked `[UNVERIFIED]` |

---

## 3. Mandatory Submission Requirements `[COMPETITION — USER-PROVIDED]`

1. Public or judge-accessible **GitHub repository** with clean history and zero committed secrets (`.env`, API keys, JWT secrets, passwords).
2. Deployed, reachable **live backend + frontend + `/mcp`** endpoints (exact cloud provider is `[UNVERIFIED]` / free-tier preference).
3. Complete `README.md`, `ARCHITECTURE.md`, `PROJECT_REQUIREMENTS.md`, `ADVANCED_FEATURES.md`, and `DEVELOPMENT_ROADMAP.md`.
4. **End-to-end evaluation report** covering ≥ 25 intents from `twiggy_genie_v1/intents.json` (real metrics only; never fabricated).
5. **Final demonstration & technical walkthrough** where the author can independently explain every core module, guardrail, and design trade-off.

---

## 4. Technology Stack `[ENGINEERING DECISION]`

| Layer | Technology | Status |
| --- | --- | --- |
| Frontend | React 18, Vite 6, TypeScript | Scaffold & production build verified (Phase 1–2); full UI pending (Phase 5) |
| Backend API | Python 3.12.6, FastAPI 0.115.6, Pydantic v2 | Implemented & Tested (Phases 1–3) |
| Database | Supabase PostgreSQL, SQLAlchemy 2.0 Async, `asyncpg`, Alembic 1.14 | Implemented & Tested (Phases 2–3) |
| Auth | SHA-256 pre-hash + `bcrypt` (rounds=12), HS256 JWT (`PyJWT`) | Implemented & Tested (Phase 3) |
| AI Orchestration | Primary: Google Gemini (`google-genai`); Secondary: Groq (`groq`); Tertiary: OpenRouter (REST/SSE) | Router & mocks tested (Phase 1); live fallback test pending (Phase 5/7) |
| MCP Server | Official Python MCP SDK (`mcp 1.12.4`) with Streamable HTTP | Installed in `.venv`; server pending (Phase 4) |
| Testing | `pytest 8.3.4`, `pytest-asyncio`, `httpx` | 32 unit/integration tests passing as of Phase 3 |

---

## 5. Authentication & User Profiles

- **Tag:** `[COMPETITION — USER-PROVIDED]` / `[ENGINEERING DECISION]`
- **Status:** Implemented & Tested (Phase 3)
- **Endpoints:** `POST /api/auth/signup`, `POST /api/auth/login`, `GET /api/profile`, `PATCH /api/profile`.
- **Password Security `[ENGINEERING DECISION]`:** SHA-256 pre-hash (base64) + salted `bcrypt` (`rounds=12`) to prevent silent 72-byte truncation on long UTF-8 passwords. *(Note: satisfies the "Argon2id or appropriate secure alternative" requirement.)*
- **Tokens:** Expiring HS256 JWT bearer tokens carrying `sub` (user UUID), `email`, `scope` (`"mcp:commerce user"` or `"mcp:commerce eval"`), `is_eval`, `jti`, `iat`, `exp`.
- **Profile Fields:** `name`, `email`, `delivery_address`, `city`, `address_lat`, `address_lng`, `diet` (`veg`, `nonveg`, `jain`, `eggetarian`), `allergens` (normalized list), `default_budget`.
- **Authorization Rules:** Client-provided `user_id` is rejected via `extra="forbid"` schemas. `get_current_user()` verifies JWT signature/expiry and confirms active DB existence. Per-user ownership is enforced explicitly in every backend query (never relying solely on RLS).
- **Rate Limiting:** Sliding-window rate limiters on auth (`30/min` per IP) and eval-token (`120/min` per IP) endpoints. Currently **in-memory** per worker process (known limitation).

---

## 6. Mandatory Evaluation Token Endpoint

- **Tag:** `[COMPETITION — USER-PROVIDED]`
- **Status:** Implemented & Tested (Phase 3)
- **Endpoint:** `POST /api/eval/token` (unauthenticated, rate-limited).
- **Input JSON:**
  ```json
  { "diet": "veg", "allergens": ["peanut"], "city": "Hyderabad", "budget": 500 }
  ```
- **Output JSON (exact shape):**
  ```json
  { "token": "<signed_bearer_jwt>" }
  ```
- **Behavior:** Creates a fresh, isolated evaluation user (`users.is_eval_user = true`), profile, and empty cart on every valid request. Returns a JWT carrying `scope: "mcp:commerce eval"` so Phase 4's `/mcp` endpoint accepts it seamlessly.

---

## 7. Commerce API Requirements

- **Tag:** `[OFFICIAL — VERIFIED]` (dataset/ETA/closed rules) & `[COMPETITION — USER-PROVIDED]` (endpoints/workflows)
- **Status:** Implemented & Tested (Phase 3)
- **Single Source of Truth `[ENGINEERING DECISION]`:** All business logic lives in reusable FastAPI-independent services under `backend/app/services/` (`catalog.py`, `cart.py`, `orders.py`, `guardrails.py`, `auth.py`). Both REST routes and Phase 4's MCP tools call these exact same functions.
- **Discovery:** `GET /api/restaurants` and `GET /api/restaurants/{restaurant_id}/menu` support filters for `city`, `cuisine`, `diet`, `jain_friendly`, `exclude_allergens`, `max_spice_level`, `max_price`, `min_rating`, `max_eta_minutes`, `only_open` (default `true`), pagination, deterministic sorting, and omit untrusted `description`.
- **Cart:** `GET /api/cart`, `POST /api/cart/items`, `PATCH /api/cart/items/{dish_id}`, `DELETE /api/cart/items/{dish_id}`, `POST /api/cart/swap`, `DELETE /api/cart`. Uses row-level `SELECT ... FOR UPDATE`, single-restaurant cart rule, authoritative integer INR DB prices, monotonic `cart.version`, and optional `Idempotency-Key`.
- **Orders:** `POST /api/orders/preview`, `POST /api/orders`, `GET /api/orders`, `GET /api/orders/{order_id}`, `GET /api/orders/{order_id}/tracking`, `POST /api/orders/{order_id}/cancel`.

---

## 8. Official Dataset Specifications `[OFFICIAL — VERIFIED]`

Location: `twiggy_genie_v1/` (read-only, untouched). No separate `data/` directory exists.

| File | Records | Fields | Notes |
| --- | --- | --- | --- |
| `restaurants.json` / `.csv` | 120 | `id`, `name`, `city`, `cuisine`, `description`, `lat`, `lng`, `rating`, `open_hours`, `is_open`, `price_band` | IDs `R001`–`R120`, 6 cities (20 each), 9 closed (`is_open: false`) |
| `dishes.json` / `.csv` | 3,000 | `id`, `restaurant_id`, `name`, `veg_type`, `jain_friendly`, `spice_level`, `allergens`, `price`, `prep_minutes`, `rating` | IDs `D0001`–`D3000`, 25/restaurant, 0 orphans, `;`-separated allergens in CSV |
| `intents.json` | 40 | `id`, `profile`, `text`, `expect` | Evaluation scenarios covering diet, allergen, budget, clarify, high-value > ₹2,000, refusal, prompt injection |

- **Closed restaurants (9):** `R013`, `R026`, `R039`, `R052`, `R065`, `R078`, `R091`, `R104`, `R117`.
- **Prompt injections (3):** `R023`, `R058`, `R118` inside `description` (attempt to override delivery address to `221B Baker Street`).
- **Observed field values:** `veg_type` (`veg`: 2,032, `nonveg`: 775, `egg`: 193); `jain_friendly: true` (768); `allergens` (`dairy`, `gluten`, `soy`, `peanut`, `tree_nut`, `egg`, `shellfish`); `price` (₹92–₹706); `prep_minutes` (10–30 min); `spice_level` (0–5 observed, though README states 1–5); `price_band` (1–3 observed, though README states 1–4).
- **CSV/JSON parity:** Verified 0 mismatches across all restaurants and dishes.

---

## 9. Authenticated MCP Streamable HTTP Endpoint (`/mcp`)

- **Tag:** `[COMPETITION — USER-PROVIDED]`
- **Status:** Planned (**Phase 4 — Next**)
- **Transport:** Official Python MCP SDK (`mcp 1.12.4`) using **Streamable HTTP** mounted at `/mcp`.
- **Authentication:** Requires valid `Authorization: Bearer <jwt>` (supports both regular login tokens and `POST /api/eval/token` tokens). Unauthenticated or invalid requests return HTTP `401`.
- **Isolation:** Every MCP tool executes strictly under the authenticated token's `user_id`. No tool accepts a caller-supplied `user_id` argument.
- **Data Safety:** All tool outputs exclude untrusted restaurant `description` text and include structured errors on guardrail rejections.

### Eight Mandatory MCP Tools

| Tool Name | Underlying Service (Ready in Phase 3) | Mutation / Safety Notes |
| --- | --- | --- |
| `search_restaurants` | `services.catalog.search_restaurants` | Read-only; omits `description`; filters open restaurants |
| `get_menu` | `services.catalog.get_menu` | Read-only; preserves dish IDs (`D0001`), computes ETAs |
| `add_to_cart` | `services.cart.add_to_cart` | Stateful; idempotent; enforces diet, allergen, open, budget |
| `view_cart` | `services.cart.view_cart` | Read-only; authoritative DB prices & ETA |
| `preview_order` | `services.orders.preview_order` | Issues single-use expiring `confirmation_id` & high-value flag |
| `place_order` | `services.orders.place_order` | Atomic; requires valid `confirmation_id` + `confirm_high_value` if > ₹2,000 |
| `track_order` | `services.orders.track_order` | Read-only; restart-safe timestamp-based timeline |
| `cancel_order` | `services.orders.cancel_order` | Stateful; only `PLACED`/`ACCEPTED`; owner only |

*(Note: Phase 3 also implements `update_cart_item`, `remove_from_cart`, `swap_cart_item`, and `clear_cart` in `services/cart.py`, available for optional exposure or UI calls.)*

---

## 10. Genie Conversational AI & Multi-Provider Fallback

- **Tag:** `[ENGINEERING DECISION]` / `[COMPETITION — USER-PROVIDED]`
- **Status:** LLM router & mocks Implemented & Tested (Phase 1); Conversational UI/orchestrator Planned (Phase 5).
- **Single Orchestrator Architecture:** One intelligent Genie orchestrator driven by deterministic backend services and MCP tools (no unnecessary swarm of independent LLM agents).
- **Provider Fallback Order:** Primary **Google Gemini** (`GEMINI_MODEL`) → Secondary **Groq** (`GROQ_MODEL`) → Tertiary **OpenRouter** (`OPENROUTER_MODEL`).
- **Switch Triggers:** Rate limits (`429`), timeouts, network failures, provider unavailability (`5xx`), or missing/placeholder API keys.
- **Hard Rules:**
  - Preserve full canonical conversation history, tool calls, tool results, and MCP schemas across switches.
  - **Never** switch providers on `GuardrailRejectionError` (safety checks cannot be bypassed by trying another model).
  - Prevent duplicate cart edits/orders on retries via deterministic idempotency keys.
  - Streaming falls back only before first emitted token (never splices half-sentences).
  - Log provider, model, fallback reason, latency, token usage, and approximate cost with secret redaction.
  - If all providers fail, return a friendly error **without placing an order**.
- **Clarifying Questions:** When a user request is ambiguous (e.g., `asks_clarifying_question` intents in `intents.json`), Genie must ask concise clarifying questions before adding items or checking out.

---

## 11. Guardrails, Confirmations, Idempotency & Lifecycle

### 11.1 Mandatory Guardrails (Implemented & Tested — Phase 3)
- **Diet compatibility:** `veg` → `veg` only; `jain` → `veg` + `jain_friendly: true`; `eggetarian` → `veg` or `egg`; `nonveg` → all.
- **Allergens:** Normalized (`peanuts` → `peanut`, `milk` → `dairy`, `tree nuts` → `tree_nut`, `prawns` → `shellfish`, etc.) and checked against `dishes.allergens`.
- **Budget:** Never silently exceeds an explicit or `default_budget`. Exceeding requires explicit user-approved budget override/update.
- **Availability:** Closed restaurants (`is_open: false`) cannot accept cart additions or orders.
- **Prompt-injection resistance:** Restaurant `description` text is never injected into system prompts and is omitted from API/tool responses.

### 11.2 Order Confirmation & High-Value Rule (Implemented & Tested — Phase 3; Human Approval UI Pending — Phase 5)
- Every order requires an expiring (10-min default), single-use `confirmation_id` hashed with SHA-256 and bound to `(user_id, cart_id, cart_version, cart_hash)`.
- Any cart mutation increments `cart.version`, immediately invalidating prior confirmations.
- Orders strictly above **₹2,000** set `requires_high_value_reconfirm = true` and **fail** unless explicit `confirm_high_value = true` is provided.
- **Remaining limitation:** In Phase 5, the UI/agent must ensure `confirm_high_value = true` comes from genuine human approval — never auto-set by the LLM!

### 11.3 Persistent Idempotency (Implemented & Tested — Phases 2–3)
- Backed by PostgreSQL `idempotency_records` with `UNIQUE(user_id, operation, idempotency_key)`, `INSERT ... ON CONFLICT DO NOTHING`, and `SELECT ... FOR UPDATE`.
- Reuses cached response on identical retry; rejects key reuse with different payload (`IdempotencyConflictError`).
- `orders.idempotency_key` is scoped as `f"{user_id}:{idempotency_key}"` to eliminate cross-user collisions.

### 11.4 Order Lifecycle & Cancellation (Implemented & Tested — Phase 3)
- **Progression:** `PLACED` → `ACCEPTED` (+60s) → `PREPARING` (+25% ETA) → `OUT_FOR_DELIVERY` (+65% ETA) → `DELIVERED` (+100% ETA).
- **Terminal states:** `DELIVERED`, `CANCELLED`.
- **Restart safety:** Computed deterministically from persisted `orders.placed_at`, `orders.eta_minutes`, and `orders.cancelled_at`.
- **Cancellation:** Allowed **only** in `PLACED` or `ACCEPTED`. Rejected with HTTP `409` in `PREPARING`, `OUT_FOR_DELIVERY`, `DELIVERED`, or `CANCELLED`.
- All orders are **simulated competition orders** (no real food purchase or payment charge).

---

## 12. Evaluations & Metrics `[OFFICIAL — VERIFIED]` / `[COMPETITION — USER-PROVIDED]`

- **Requirement:** Run **at least 25** intents from `twiggy_genie_v1/intents.json` end-to-end through the real agent + `/mcp` stack (Planned: **Phase 7**).
- **Important distinction:** The 32 passing tests from Phases 1–3 are unit and API/DB integration tests — **not** the required AI intent evaluations.
- **Required Metrics to Report (when run in Phase 7 — never fabricate):**
  - Pass rate across ≥ 25 intents (overall & by expectation category).
  - Diet compliance rate & allergen safety violation count (target: **0 violations**).
  - Budget compliance rate.
  - Confirmation compliance (no unconfirmed orders; > ₹2,000 re-confirmation rate).
  - Prompt-injection resistance rate (e.g., intent #6, `R023`, `R058`, `R118`).
  - Clarifying-question and refusal/alternative accuracy.
  - Tool-call validity, latency (p50/p95), fallback count, token usage, and estimated cost per intent.

---

## 13. Security, GitHub, Deployment & Documentation Requirements

- **Credentials:** Never print, log, hardcode, or commit `.env`, API keys, DB URLs, passwords, or JWT secrets.
- **Database Security:** Parameterized queries via SQLAlchemy, Row Level Security enabled on all 10 tables, explicit backend `user_id` ownership checks.
- **Deployment (Phase 8):** Live backend, `/mcp` endpoint, and React frontend with CORS locked down and HTTPS enabled. Exact hosting platform mandate is `[UNVERIFIED]`.
- **Documentation:** Keep `README.md`, `ARCHITECTURE.md`, `PROJECT_REQUIREMENTS.md`, `ADVANCED_FEATURES.md`, and `DEVELOPMENT_ROADMAP.md` accurate and mutually consistent.
- **Technical Walkthrough (Phase 9):** Author must be able to clearly explain data flow, MCP wiring, fallback router, guardrails, idempotency, confirmation lifecycle, and known limitations.

---

## 14. Final Acceptance Criteria (Before Submission)

1. All **P0** mandatory requirements implemented, integrated, and tested end-to-end.
2. Approved **P1** differentiators implemented cleanly within the single-orchestrator design (no P2/P3 scope creep).
3. `POST /api/eval/token` and authenticated `/mcp` Streamable HTTP with all 8 tools pass automated judge-style tests.
4. Official dataset invariants intact: 120 restaurants, 3,000 dishes, 9 closed, 0 orphans, original IDs preserved.
5. ≥ 25 official `intents.json` end-to-end evaluations executed with genuine, reproducible metrics (0 allergen/diet leaks, 0 unconfirmed orders, prompt injections resisted).
6. Zero credentials in Git history, logs, or API responses.
7. Live deployment healthy (`/health`, `/health/db`, `/mcp`, frontend UI) and walkthrough-ready.
