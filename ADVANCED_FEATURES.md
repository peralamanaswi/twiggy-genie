# Twiggy Genie — Advanced Features & Scope Prioritization

**Approved Execution Scope:** **P0 + P1** (+ supporting **Genie AI Connect / Demo Mode**) only.  
**Deferred Scope:** **P2 + P3** (explicitly excluded from the current competition build).  
**Architectural Rule:** Use **one intelligent Genie orchestrator** backed by deterministic Python services (`backend/app/services/`) and MCP tools — **do not** introduce unnecessary swarms of independent LLM agents.

---

## 1. Priority Overview

| Tier | Status in Current Scope | Summary |
| --- | --- | --- |
| **P0** | Approved — Mandatory foundation | Core auth, DB, Commerce API, 8 MCP tools, Genie chat, multi-LLM fallback, safety, confirmations, tracking, evals, deploy |
| **P1** | Approved — Differentiators | 7 high-value features built cleanly on top of the single orchestrator & real dataset |
| **P2** | **Deferred** (do not implement) | Mood-to-Food, Group Negotiator, Snap & Find, Event Planner, Surprise Me, Regional Languages |
| **P3** | **Future Scope** (do not implement) | Autonomous Support Agent, Zero Food Waste Assistant |

---

## 2. Dataset Limitations (Apply to ALL Features)

Every P0 and P1 feature **must respect these verified limitations** of `twiggy_genie_v1/` and **must never fabricate missing catalog facts**:

1. **No verified full ingredient lists:** Only structured dish names, `veg_type`, `jain_friendly`, `spice_level`, and the 7-item `allergens` array exist. Genie must not claim unlisted ingredients are guaranteed absent beyond dataset tags.
2. **No verified cross-contact information:** No kitchen cross-contamination / shared-fryer / "may contain traces" metadata exists. Severe-allergy warnings should stay transparent.
3. **No verified portion-size information:** No grams, servings, calories, or macro nutrition fields exist in `dishes.json`.
4. **No verified taxes, delivery charges, or discounts:** Dish prices are integer INR amounts; GST, surge fees, packaging fees, and promo coupons are not in the dataset. Twiggy Genie currently uses `FLAT_DELIVERY_FEE_INR = 0` as a documented simulation value.
5. **No real payment or refund integration:** All orders, cancellations, and tracking states are simulated competition records.

---

## 3. P0 — Mandatory Foundation

| Feature | Current Status | Phase |
| --- | --- | --- |
| Authentication & user profiles (`signup`, `login`, `GET/PATCH /api/profile`, `POST /api/eval/token`) | Implemented & Tested | Phase 3 |
| Supabase PostgreSQL & official dataset integration (120 restaurants, 3,000 dishes, 10 tables, RLS) | Implemented & Tested | Phase 2 |
| Commerce API (search, menu, ETA, cart, swap, preview, order, track, cancel) | Implemented & Tested | Phase 3 |
| Eight mandatory MCP tools on authenticated `/mcp` Streamable HTTP | Implemented & Tested (+3 optional cart tools) | Phase 4 |
| Genie conversational AI agent (single orchestrator + clarifying questions) | Implemented & Tested (Demo/Mock; live LLM pending Phase 5.1) | Phase 5 |
| Multi-provider AI fallback (Gemini → Groq → OpenRouter) | Router Tested (live test pending Phase 5.1) | Phases 1, 5, 5.1, 7 |
| Food Safety Intelligence (strict diet + allergen + Jain + open-restaurant guardrails) | Implemented & Tested (backend + Genie Shield + disclosures) | Phases 3, 5, 6 |
| Secure order confirmation (single-use, expiring, cart-version bound, > ₹2,000 double confirm) | Implemented & Tested (backend + trusted UI approvals) | Phases 3, 5 |
| Order tracking & cancellation (restart-safe simulator, terminal state protection) | Implemented & Tested | Phase 3 |
| Security guardrails (prompt-injection omission, redacted logs, auth isolation, rate limits) | Core Implemented & Tested | Phases 1–4, 7 |
| Evaluations (≥ 25 intents from `twiggy_genie_v1/intents.json`) | Planned | Phase 7 |
| Deployment & documentation | Docs in progress; deploy planned | Phases 8–9 |

---

## 4. P1 — Approved Advanced Differentiators

### 4.1 Genie Autopilot *(Flagship Feature)*
- **Purpose:** Turn a single natural-language goal (e.g., *"Spicy veg lunch under ₹300 in 30 min, no peanuts"*) into a safe, budget-checked cart and ready-to-confirm order preview in one guided flow.
- **Functional Requirements:** Parse constraints (city, diet, allergens, budget, spice, ETA), search via MCP, filter safely, build cart draft, explain trade-offs, ask clarifying questions when underspecified, stop at order preview, and wait for explicit human confirmation (plus extra approval > ₹2,000).
- **User Value:** Dramatically fewer taps while staying 100% safe and transparent.
- **Technical Approach:** Single orchestrator loop calling `search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, and `preview_order` over MCP with deterministic backend enforcement.
- **Dependencies:** Phase 4 (`/mcp`), Phase 5 (chat UI + confirmation modal), Phase 1 (`FallbackLLMRouter`).
- **Security Requirements:** Never auto-call `place_order` without explicit human approval; never override profile diet/allergens; ignore restaurant `description` injections.
- **Dataset Limitations:** Cannot verify unrecorded ingredients, calories, portion sizes, or real taxes/discounts.
- **Acceptance Criteria:** Completes valid end-to-end flows in ≤ 1 user intent + confirmation step; 0 diet/allergen violations; always asks before ordering; stops on ambiguity.

### 4.2 Genie Memory
- **Purpose:** Remember a user's persistent food preferences and recent order context across sessions without re-asking every time.
- **Functional Requirements:** Persist and surface diet, allergens, city, default budget, favorite/disliked cuisines or spice preference, and recent orders (scoped strictly per user). Allow users to view, edit, and clear learned preferences.
- **User Value:** Personalized recommendations from the first message ("my usual").
- **Technical Approach:** Extend `profiles` / add a lightweight per-user preferences JSON/table in Phase 6 using explicit user-approved updates only (no silent overriding of explicit prompt constraints or allergies).
- **Dependencies:** Phase 3 (`profiles` & `orders`), Phase 5 (orchestrator & UI).
- **Security Requirements:** Strictly scoped by authenticated `user_id`; prompt injections or untrusted catalog text must **never** write into memory; allergens can never be silently removed.
- **Dataset Limitations:** No portion history or real delivery feedback ratings exist; memory reflects only simulated Twiggy Genie interactions.
- **Acceptance Criteria:** Returning user sees saved preferences applied automatically; cross-user memory leakage is zero; user can clear preferences immediately.

### 4.3 AI Budget Optimizer
- **Purpose:** Help users stay comfortably within an explicit budget by suggesting the best-rated, fastest, or highest-value compatible dish combinations or swaps.
- **Functional Requirements:** Given a target budget and safe candidate dishes from a single open restaurant, compute optimal valid combinations using deterministic Python logic, show remaining budget, and propose cheaper swaps when a cart approaches or exceeds budget.
- **User Value:** Maximizes meal quality per rupee with zero surprise overspend.
- **Technical Approach:** Deterministic knapsack/ranking helper over filtered `services.catalog` output; LLM explains options naturally without fabricating prices or discounts.
- **Dependencies:** Phase 3 (`services.catalog`, `services.cart.swap_cart_item`), Phase 4 (`/mcp`).
- **Security Requirements:** Uses authoritative integer INR prices from PostgreSQL only; never silently raises `default_budget` or invents coupons/discounts.
- **Dataset Limitations:** No verified taxes, delivery fees, packaging charges, or promo discounts; optimize strictly on listed dish prices (`price`).
- **Acceptance Criteria:** Every suggested bundle has exact summed DB total ≤ budget, matches user diet/allergens, and comes from an open restaurant.

### 4.4 Self-Healing Order Agent
- **Purpose:** Recover gracefully when an ordering step fails (closed restaurant, allergen/diet mismatch, budget overrun, stale cart confirmation, or LLM provider outage).
- **Functional Requirements:** Detect structured errors (`guardrail_restaurant_closed`, `guardrail_allergen_conflict`, `guardrail_budget_exceeded`, `guardrail_invalid_confirmation`, `AllProvidersFailedError`), explain clearly what failed, and automatically propose safe alternatives (e.g., an open similar restaurant, allergen-free swap, cheaper dish, or fresh preview) without mutating silently.
- **User Value:** Eliminates dead-end error screens during ordering.
- **Technical Approach:** Orchestrator inspects typed `CommerceError` codes from MCP tools + `FallbackLLMRouter` handles transient LLM failures seamlessly (`Gemini → Groq → OpenRouter`).
- **Dependencies:** Phase 1 (`FallbackLLMRouter`), Phase 3 (`errors.py`, cart/order guardrails), Phase 4 (`/mcp`).
- **Security Requirements:** **Never** "self-heal" by bypassing a safety guardrail, dropping an allergen, switching LLM providers after a guardrail rejection, or placing an order without fresh confirmation.
- **Dataset Limitations:** Alternatives are constrained to the 111 open restaurants and 3,000 catalog dishes; no live kitchen stock-out signals exist.
- **Acceptance Criteria:** On closed-restaurant / allergen / budget failures, Genie explains the exact blocker and proposes valid, re-validated safe alternatives (or politely refuses if none exist).

### 4.5 Intelligent Food Comparison
- **Purpose:** Present structured side-by-side comparisons of 2–4 candidate dishes or restaurants to help users decide quickly.
- **Functional Requirements:** Compare authoritative fields side by side: price (INR), rating, spice level, `veg_type`, `jain_friendly`, listed allergens, `prep_minutes`, Haversine ETA, distance, and `open_hours`.
- **User Value:** Clear, fast decision-making without scanning raw menus.
- **Technical Approach:** Deterministic comparison formatter fed by `search_restaurants` / `get_menu`; frontend renders a compact comparison card/table.
- **Dependencies:** Phase 3 (`services.catalog`), Phase 5 (UI components).
- **Security Requirements:** Excludes untrusted restaurant `description` text; marks comparison strictly to verified DB fields.
- **Dataset Limitations:** No calories, protein/macros, portion sizes, or verified customer review text exist — comparison cards must never invent them.
- **Acceptance Criteria:** All displayed numbers match PostgreSQL exactly; zero fabricated nutritional or review claims.

### 4.6 Explainable AI Recommendations
- **Purpose:** Show concise, evidence-backed reasons for every recommended dish and why unsafe options were excluded.
- **Functional Requirements:** Attach structured badges/reasons grounded in real attributes (e.g., *"Veg & Jain-friendly · Peanut-free tag · ₹240 (under ₹300) · ~24 min ETA · 4.6★"*), plus clear exclusion counts when items are filtered out for diet/allergens/closed status.
- **User Value:** Builds user trust and makes AI behavior easy to audit during the competition walkthrough.
- **Technical Approach:** Deterministic reason tags produced by backend guardrail/filter metadata; LLM writes concise natural-language rationale strictly grounded in those tags.
- **Dependencies:** Phase 3 (`services.guardrails`, `services.catalog`), Phase 5 (UI badges).
- **Security Requirements:** Explanations never reveal system prompts, secrets, or untrusted prompt-injection text.
- **Dataset Limitations:** Explainability is limited to structured dataset tags (no unverified ingredient-level sourcing claims).
- **Acceptance Criteria:** Every stated recommendation claim maps directly to a verifiable DB column or computed ETA.

### 4.7 Agent Activity Dashboard
- **Purpose:** Give users and competition judges live visibility into what Genie did behind the scenes.
- **Functional Requirements:** Show active AI provider & model (e.g., `gemini` / `groq` / `openrouter`), fallback events & reasons, MCP tool calls invoked, latency, token counts, approximate cost, and guardrail checks passed/blocked — strictly redacted of credentials and sensitive tokens.
- **User Value:** Instant transparency and effortless technical walkthrough demo.
- **Technical Approach:** Surface sanitized telemetry events from `backend/app/llm/telemetry.py` and MCP tool-call trace logs (scoped per user session) in a collapsible UI drawer.
- **Dependencies:** Phase 1 (`telemetry.py`), Phase 4 (`/mcp` tool logging), Phase 5 (UI drawer).
- **Security Requirements:** Apply `redact_secrets()` on every displayed log string; never display JWTs, confirmation raw tokens, passwords, or API keys.
- **Dataset Limitations:** Token cost estimates are approximate USD list prices, not live provider billing invoices.
- **Acceptance Criteria:** Real-time trace updates accurately per chat turn with zero exposed secrets and clear pass/blocked status badges.

---

## 5. P2 — Deferred Enhancements *(Do Not Implement in Current Scope)*

Explicitly deferred past Round 2 submission to keep focus and code quality sharp:
- **Mood-to-Food Intelligence** — Mapping free-form emotional states to dish moods.
- **AI Group Food Negotiator** — Multi-user shared carts resolving conflicting diets/budgets.
- **Snap & Find Food** — Vision/image upload matching to catalog dishes.
- **AI Event and Party Planner** — Multi-person catering quantity estimation (also constrained by missing portion-size data).
- **Surprise Me Mode** — Gamified randomized meal discovery.
- **Regional Language Intelligence** — Multi-language UI/voice ordering beyond English.

---

## 6. P3 — Future Scope *(Do Not Implement in Current Scope)*

Post-competition long-term roadmap ideas:
- **Autonomous Customer Support Agent** — Post-delivery complaints, refund triage, and ticket resolution (requires real order ops & payment APIs).
- **Zero Food Waste Assistant** — Surplus-inventory bundles and expiration-aware discounts (requires live kitchen inventory feeds).
