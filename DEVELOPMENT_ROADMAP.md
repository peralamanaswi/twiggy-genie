# Twiggy Genie — Development Roadmap

**Target Competition:** India AI Open Round 2  
**Submission Deadline:** December 27, 2026, at 11:59 PM IST  
**Approved Scope:** P0 + P1 (P2 and P3 deferred — see [ADVANCED_FEATURES.md](./ADVANCED_FEATURES.md))  
**Next Phase:** **Phase 8 — Public HTTPS Deployment** *(after Phase 7 review)*

---

## 1. Verified Baseline (End of Phase 3)

Recorded from Phase 1–3 execution reports and repository inspection:

| Metric | Value | Status |
| --- | --- | --- |
| Automated unit & live integration tests | **32 passed, 0 failed, 0 skipped** | Verified (Python 3.12.6, 192.88s against live Supabase) |
| Database tables (with RLS enabled) | **10** | `users`, `profiles`, `restaurants`, `dishes`, `carts`, `cart_items`, `order_confirmations`, `orders`, `order_items`, `idempotency_records` |
| Official restaurants imported | **120** (original IDs `R001`–`R120`) | Verified idempotent across repeated imports |
| Official dishes imported | **3,000** (original IDs `D0001`–`D3000`) | 25 per restaurant, verified |
| Closed restaurants (`is_open: false`) | **9** | `R013`, `R026`, `R039`, `R052`, `R065`, `R078`, `R091`, `R104`, `R117` |
| Orphan dishes | **0** | FK enforced |
| Frontend production build | **Passing** | `tsc -b && vite build` (1.97s, 0 vulnerabilities) |
| MCP-ready commerce service functions | **8+** | `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order` (+ update/remove/swap/clear cart) |
| Alembic migration head | `0002_phase3_auth_commerce` | Applied cleanly on Supabase |

### Known Limitations Entering Phase 4
1. **MCP transport is not yet implemented** (`mcp 1.12.4` is installed in `.venv`, `/mcp` endpoint is pending Phase 4).
2. **Live AI provider fallback testing is pending** (Phase 1 tested router with mock providers; live Gemini/Groq/OpenRouter keys need end-to-end checks in Phases 5 & 7).
3. **Competition AI intent evaluations are pending** (Phase 3's 32 tests are unit/API/DB tests, **not** the required ≥ 25 end-to-end AI intent evals from `twiggy_genie_v1/intents.json`).
4. **Rate limiting is currently in-memory** per worker process (sufficient for single-instance demo; Redis/gateway needed for multi-node scale).
5. **ETA uses a documented `25 km/h` urban courier speed assumption** with a 5-minute minimum travel buffer (dataset README does not specify a fixed speed constant).
6. **Cart currently supports one restaurant** per active cart (clear cart required before switching restaurants).
7. **High-value (> ₹2,000) confirmation** enforces `confirm_high_value=True` at the backend, but still requires genuine human-in-the-loop UI/approval wiring in Phase 5 so the LLM cannot auto-confirm.
8. **Dataset limitations:** No verified full ingredients, cross-contact data, portion sizes, taxes/delivery charges/discounts, or real payments (see [ADVANCED_FEATURES.md](./ADVANCED_FEATURES.md)).

---

## 2. Phase-Wise Roadmap

### Phase 1 — Core Architecture and LLM Infrastructure
- **Status:** Reported completed *(verified: 14 passing tests preserved through Phase 3)*.
- **Objective:** Scaffold repository, inspect official dataset, establish FastAPI health endpoint, React/Vite/TS starter, and unified multi-provider LLM fallback layer.
- **Features:** Dataset inspection script, `.gitignore`/`.env.example`, Git init, `GET /health`, `GET /api/llm/providers`, `FallbackLLMRouter` (Gemini → Groq → OpenRouter) with canonical `Message` format, guardrail short-circuit, streaming safety, secret redaction, and in-memory idempotency helper.
- **Dependencies:** Official dataset (`twiggy_genie_v1/`).
- **Deliverables:** `backend/app/llm/*`, `backend/app/main.py`, `frontend/`, `scripts/inspect_dataset.py`, `tests/test_health.py`, `tests/test_llm_fallback.py`, initial docs.
- **Acceptance Criteria:** Dataset untouched and verified; router falls back on transient errors and never on guardrail rejections; all setup tests pass.
- **Definition of Done:** Clean scaffold, zero leaked credentials, 14/14 tests passing.

### Phase 2 — Supabase and Dataset Integration
- **Status:** Reported completed *(verified: 9 new tests passing, 23 cumulative)*.
- **Objective:** Connect Python 3.12 backend to live Supabase PostgreSQL with versioned migrations, RLS, idempotent seeding, persistent idempotency, and confirmation token infrastructure.
- **Features:** Python 3.12.6 `.venv`, frontend build verification, 10-table Alembic migration `0001_initial_schema`, RLS policies, idempotent `seed_dataset.py`, PostgreSQL `execute_idempotent`, SHA-256 expiring single-use `order_confirmations`, `catalog_safety.py`, `GET /health/db`.
- **Dependencies:** Phase 1, Supabase `DATABASE_URL` and `JWT_SECRET`.
- **Deliverables:** `backend/app/db/*`, `backend/migrations/versions/0001_initial_schema.py`, `scripts/seed_dataset.py`, `tests/test_db_integration.py`.
- **Acceptance Criteria:** Repeated seeding creates 0 duplicates; exact 120/3,000/9/0 counts verified; RLS enabled on all 10 tables; idempotency replay/conflict and confirmation rules pass live.
- **Definition of Done:** Live DB healthy, frontend builds cleanly, 23/23 tests passing.

### Phase 3 — Authentication and Commerce API
- **Status:** Reported completed *(verified: 9 new tests passing, 32 cumulative)*.
- **Objective:** Deliver secure auth, user profiles, mandatory `POST /api/eval/token`, and deterministic Commerce API + reusable services ready for MCP.
- **Features:** SHA-256 + `bcrypt` auth, expiring HS256 JWTs, rate limiting, `GET/PATCH /api/profile`, `POST /api/eval/token`, filtered restaurant/menu search with Haversine ETA and omitted untrusted `description`, guarded cart management + swap + version bumps, atomic order preview/placement with high-value > ₹2,000 enforcement, restart-safe lifecycle simulator (`PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED`, terminal `CANCELLED`), cancellation rules.
- **Dependencies:** Phases 1–2.
- **Deliverables:** `0002_phase3_auth_commerce.py`, `security.py`, `errors.py`, `schemas/*`, `services/*`, `api/*`, `tests/test_phase3_auth_commerce.py`, updated docs.
- **Acceptance Criteria:** All auth, eval-token, catalog, prompt-injection, diet/allergen/budget, confirmation, concurrency, cross-user isolation, and lifecycle tests pass live against Supabase.
- **Definition of Done:** 32/32 tests passing, frontend builds cleanly, 8 MCP-ready service functions ready, zero secrets exposed.

### Phase 4 — Secure MCP Server Integration
- **Status:** **Implemented & Verified** *(awaiting user review before Phase 5)*.
- **Objective:** Expose the existing Commerce services as an authenticated **MCP Streamable HTTP** server at `/mcp` using the official Python MCP SDK (`mcp 1.12.4`).
- **Features:**
  - Streamable HTTP transport mounted at `/mcp` (accepting JWT bearer tokens from login AND `POST /api/eval/token`).
  - All 8 mandatory tools calling `backend/app/services/*` directly: `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`.
  - Strict tool schemas (no `user_id` input parameter; identity derived solely from verified JWT).
  - Structured, credential-free responses & guardrail errors; untrusted `description` omitted.
  - Tool-call telemetry hook ready for Phase 5's Agent Activity Dashboard.
- **Dependencies:** Phase 3 (`security.py`, `services/*`).
- **Deliverables:** `backend/app/mcp/` module, `/mcp` mount in `main.py` (or clean co-mounted ASGI sub-app), MCP protocol integration tests (including official MCP client session checks & eval-token auth checks).
- **Acceptance Criteria:** Unauthenticated `/mcp` returns `401`; eval-token connects and calls all 8 tools end-to-end; closed/allergen/diet/budget/confirmation rules behave identically to REST; no duplicate business logic; Phase 1–3 tests remain green.
- **Definition of Done:** Full MCP client round-trip verified over HTTP + updated docs.

### Phase 5 — Genie Autopilot and Premium UI
- **Status:** **Implemented & Verified (with live MCP + Supabase; external LLM keys pending in `.env`)** *(awaiting user review before Phase 6)*.
- **Objective:** Build the single Genie conversational AI orchestrator connected to `/mcp` + `FallbackLLMRouter`, and replace the Phase 1 starter UI with a polished, responsive Twiggy Genie web app.
- **Features:** Streaming chat interface with **Genie Autopilot**, clarifying-question handling, live cart drawer, restaurant/menu explorer, explicit human-in-the-loop order confirmation modal (including genuine second approval step above ₹2,000), order tracking timeline view, login/signup/profile editor, provider indicator badge, and collapsible **Agent Activity Dashboard** (P1).
- **Dependencies:** Phase 4 (`/mcp`), Phase 1 (`FallbackLLMRouter`).
- **Deliverables:** Orchestrator API (`/api/chat`, streaming SSE), React UI components & pages, live provider smoke test.
- **Acceptance Criteria:** User can sign up, chat to search/add/preview/confirm/track/cancel via Genie over MCP; high-value orders require genuine UI confirmation; fallback works cleanly without losing history; mobile/desktop layout clean; production build passes.
- **Definition of Done:** Complete interactive user journey verified end-to-end with zero console/runtime errors.

### Phase 5.1 — Live AI and Application Verification
- **Status:** **Completed (v0.7.0)** *(browser visual inspection optional/pending external browser session)*.
- **Objective:** Verify real Gemini/Groq/OpenRouter tool calling, Default AI Mode, controlled fallback, BYOK validation, fix known technical issues, and prepare for Phase 7.
- **Verified Live Model IDs (Dec 2026):** `gemini-3.5-flash-lite` (primary), `openai/gpt-oss-120b` (secondary), `nvidia/nemotron-3.5-lightning:free` (tertiary, `$0` verified).
- **Key Fixes:** Gemini 3.5 multi-turn `thought_signature` preservation (`base.py`, `providers.py`), fresh `StreamableHTTPSessionManager` per lifespan (`mcp/server.py`), cross-city >100 km ETA fallback (`catalog.py`), allergen forwarding in `ExploreView.tsx`, immediate `liveStage` clear on `message_end`/`error` (`App.tsx`), tighter sidebar spacing + collapsed default `GenieAIConnectSidebar`.

### Phase 5.2 — Demo Mode & Genie AI Connect (BYOK)
- **Status:** **Implemented & Verified** *(live BYOK validation pending real API keys)*.
- **Objective:** Add deterministic `DemoLLMProvider` (default `GENIE_MODE=demo`) wired to real `/mcp` + Supabase, secure per-user ephemeral BYOK management, left-sidebar Genie AI Connect panel, provider status dots, and Powered By technology stack section.

### Phase 6 — Advanced P1 Intelligence
- **Status:** **Implemented & Verified (v0.7.0)** *(Phase 5.1 live external LLM & browser inspection remain pending before Phase 7)*.
- **Objective:** Deliver the remaining approved P1 differentiators cleanly inside the single orchestrator and deterministic helpers (no P2/P3 scope creep).
- **Features:** **Genie Memory** (`user_memories` + RLS `0004_phase6_genie_memory`), **AI Budget Optimizer** (batched query, bounded deterministic search), **Genie Recovery / Self-Healing Order Agent** (5 failure classes, automatic recovery cards without silent cart mutation), **Intelligent Food Comparison** (safety gate first + documented weights), **Explainable AI Recommendations** (`WhyRecommended`), enhanced **Agent Activity Dashboard** (`GET /api/activity/metrics`), safe single-session MCP reuse per turn, and Demo Mode Phase 6 intents.
- **Dependencies:** Phase 5 & Phase 5.2 (Demo Mode + BYOK).
- **Deliverables:** `backend/migrations/versions/0004_phase6_genie_memory.py`, `backend/app/services/intelligence/*`, `backend/app/api/intelligence.py`, `frontend/src/components/{WhyRecommended,MemoryView,BudgetOptimizerView,ComparisonView}.tsx`, enhanced `ActivityPanel.tsx`, `tests/test_phase6_intelligence.py`, updated docs.
- **Acceptance Criteria:** Zero fabricated nutrition/portion/tax/discount claims; zero memory leakage across users; clearing memory preserves `orders`; self-healing never bypasses safety checks; single MCP session opened per multi-tool turn; all P1 tests pass.
- **Definition of Done:** Every approved P1 item in [ADVANCED_FEATURES.md](./ADVANCED_FEATURES.md) implemented and verified against live Supabase + `/mcp`.

### Phase 7 — Security and End-to-End Evaluations
- **Status:** **Completed (v0.7.0)** *(40/40 official live AI intents evaluated, 11/11 security controls verified)*.
- **Objective:** Hardening pass + run the official competition M6 evaluation harness across all **40** intents from `twiggy_genie_v1/intents.json`.
- **Verified Outcomes:** **39 PASS (`97.5%`), 1 PARTIAL (`#05`: 0 Pune paneer biryanis in dataset), 0 FAIL, 0 guardrail violations**, `avg 3.4` MCP tool calls, `avg 52.5 s` / `median 48.9 s` / `P95 74.2 s` latency, `659,299` tokens, `gemini: 39 / groq: 1` (live fallback on `#33`). See [EVALUATION_REPORT.md](./EVALUATION_REPORT.md) & [SECURITY_REPORT.md](./SECURITY_REPORT.md).
- **Optimization Applied:** Merged `_load_user_location()` into tool DB sessions (`mcp/server.py`) + `page_size=8` & stop-after-2-misses prompt (`orchestrator.py`), reducing Intent `#06` tokens by **55.8%** and latency by **42.2%**.

### Phase 7.1 — Premium Animated Homepage & Brand Experience
- **Status:** **Completed (v0.7.0)** *(Chrome visual inspection pending — DevTools remote debugging unavailable in this session; HTTP/asset checks & build verified)*.
- **Objective:** Launch-quality cinematic dark public homepage at `/` (*"Don't just order food. Wish for it."*) while preserving `/login`, `/signup`, and protected `/app`.
- **Deliverables:** 11 modular landing components under `frontend/src/components/landing/`, `landing.css`, `router.ts`, custom `favicon.svg`, SEO/OG metadata, 2 original generated food photographs (`frontend/public/images/hero-biryani.jpg`, `cta-feast.jpg`), `framer-motion` + `lucide-react` with `<MotionConfig reducedMotion="user">`.

### Phase 8 — Deployment
- **Status:** **Phase 8.1 Config Complete & Locally Verified — Waiting on `vercel login` for Preview Deploy** *(do NOT promote to Production yet)*.
- **Objective:** Deploy frontend + FastAPI backend + `/mcp` in **one** Vercel project via Vercel Services (`vercel.json`), keeping Supabase PostgreSQL external.
- **Verified locally:** `vercel.json` + `frontend/vercel.json` + `.vercelignore`, `cryptography>=43.0.0` pinned, `requirements-dev.txt` split, dynamic `MCP_SERVER_URL`/`VERCEL_URL` resolution, `NullPool` serverless DB guard, `11/11` security audit, `120/3,000/40/0` dataset check, frontend build (`14.38s`).
- **Remaining blocker:** `vercel whoami` reported invalid/missing CLI token (`Use vercel login`). Run `vercel login`, `vercel link`, configure Vercel env vars, deploy Preview (`vercel`), run full Preview smoke checklist, then approve Production promotion.

### Phase 9 — Final Demonstration and Technical Walkthrough
- **Status:** Pending (target before **December 27, 2026, 11:59 PM IST**).
- **Objective:** Polish docs, rehearse technical walkthrough Q&A, record/prepare demo scenarios, and verify clean GitHub submission package.
- **Features:** Demo script showcasing Genie Autopilot, P1 differentiators, safety blocks (peanut/closed/budget/> ₹2,000), prompt-injection defense, live fallback transparency, restart-safe tracking, and evaluation results.
- **Dependencies:** Phase 8.
- **Deliverables:** Final verified GitHub repo, updated docs, walkthrough notes/demo script, submission checklist completed.
- **Acceptance Criteria:** Every claim matches verified live behavior; author can explain architecture and key functions independently; final submission completed before deadline.
- **Definition of Done:** Competition submission finalized and confirmed.
