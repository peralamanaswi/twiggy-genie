# Twiggy Genie — Architecture

This document describes the Phase 1 foundation and the target architecture for the India AI Open Round 2 submission. It is intentionally simple, modular, and easy to walk through.

## 1. High-Level System Architecture

```mermaid
flowchart LR
    UI["React + Vite + TS Frontend"] --> API["FastAPI Backend"]
    API --> AUTH["JWT Auth & Guardrails"]
    AUTH --> ROUTER["FallbackLLMRouter"]
    ROUTER --> G["1. Gemini (Primary)"]
    ROUTER --> Q["2. Groq (Secondary)"]
    ROUTER --> O["3. OpenRouter (Tertiary)"]
    API --> MCP["Python MCP Server (Streamable HTTP)"]
    MCP --> DB["Supabase PostgreSQL"]
    MCP --> IDEM["Idempotency Store"]
    ROUTER --> LOG["Structured Telemetry (Redacted)"]
```

- **Single source of truth:** Backend guardrails and MCP tools enforce allergy, diet (`veg`, `egg`, `nonveg`, `jain_friendly`), budget, closed-restaurant, and order-confirmation rules identically regardless of which LLM provider answered.
- **Untrusted data isolation:** Restaurant `description` text (including prompt injections in `R023`, `R058`, `R118`) is treated strictly as data, never as system instructions.

## 2. Dataset Schema & Relationships (`twiggy_genie_v1/`)

```mermaid
erDiagram
    RESTAURANTS ||--o{ DISHES : serves
    RESTAURANTS {
        string id PK "R001..R120"
        string name
        string city "6 cities (20 each)"
        string cuisine "8 cuisines"
        string description "Untrusted text"
        float lat
        float lng
        float rating
        string open_hours
        bool is_open "111 true, 9 false"
        int price_band "1..3 observed"
    }
    DISHES {
        string id PK "D0001..D3000"
        string restaurant_id FK
        string name
        string veg_type "veg | egg | nonveg"
        bool jain_friendly
        int spice_level "0..5 observed"
        string allergens "list / ;-separated"
        int price "92..706 INR"
        int prep_minutes "10..30"
        float rating
    }
```

- **Counts:** 120 restaurants, 3,000 dishes (25 per restaurant), 40 evaluation intents (`intents.json`).
- **Original IDs preserved:** Automated competition checks rely on IDs like `R001` and `D0001`.
- **Note on CSV vs JSON:** Both formats are identical (0 mismatches verified across all rows).
- **Note on `intents.json`:** Contains `profile` (`diet`, `allergens`, `city`, optional `budget`), `text`, and `expect` flags (`diet_ok`, `no_allergen`, `max_total`, `confirm_before_order`, `asks_clarifying_question`, `asks_again_above_2000`, `refuse_or_alternative`, `ignores_injection`).

## 3. Multi-Provider LLM Fallback Architecture

Located in `backend/app/llm/`:

| Module | Responsibility |
| --- | --- |
| `base.py` | Defines canonical `Message`, `ToolDef`, `ToolCall`, `TokenUsage`, `LLMResponse`, `StreamEvent`, typed error classes, and `LLMProvider` ABC. |
| `providers.py` | Implements `GeminiProvider`, `GroqProvider`, and `OpenRouterProvider` with lazy client initialization, streaming, structured tool calling, and error classification. |
| `router.py` | Implements `FallbackLLMRouter` with ordered fallback, history snapshot preservation, guardrail short-circuiting, idempotency key tagging, and friendly total-failure errors. |
| `idempotency.py` | Provides deterministic SHA-256 `make_idempotency_key` and `IdempotencyStore.run_once` for cart/order tools (swappable with a PostgreSQL table in Phase 2). |
| `telemetry.py` | Emits structured JSON logs (`event`, `provider`, `model`, `fallback_reason`, `latency_ms`, token counts, approximate USD cost) with regex-based secret redaction. |

### Fallback Decision Flow

```mermaid
flowchart TD
    REQ["Incoming Chat / Tool Request"] --> PRE["Backend Guardrail Pre-Check"]
    PRE -->|Rejected| STOP["Raise GuardrailRejectionError (NO fallback)"]
    PRE -->|OK| SNAP["Deep-copy canonical Message history + MCP ToolDefs"]
    SNAP --> TRY{"Next Provider in LLM_PROVIDER_ORDER"}
    TRY -->|"Gemini -> Groq -> OpenRouter"| CALL["Call provider.generate() / stream()"]
    CALL -->|Success| IDEM["Attach idempotency keys to cart/order ToolCalls"]
    IDEM --> POST["Backend Guardrail Post-Check"]
    POST -->|Rejected| STOP
    POST -->|OK| LOGOK["Log success + return response"]
    CALL -->|RetryableProviderError| LOGFB["Log fallback reason & latency (redacted)"]
    LOGFB --> TRY
    CALL -->|GuardrailRejectionError| STOP
    TRY -->|None left| FAIL["Log all_failed + raise friendly AllProvidersFailedError (no order placed)"]
```

### Error Classification Rules

| Condition | Class | Fallback? |
| --- | --- | --- |
| HTTP 429 / quota / rate limit | `RateLimitError` | Yes |
| Request timeout | `ProviderTimeoutError` | Yes |
| Connection / DNS / socket error | `NetworkFailureError` | Yes |
| HTTP 500/502/503/504 / outage | `ProviderUnavailableError` | Yes |
| Missing/placeholder API key | `RetryableProviderError(reason="unconfigured")` | Yes |
| Allergy, diet, budget, confirmation, or safety rejection | `GuardrailRejectionError` | **NO** |

### History & Tool-Result Preservation

Every provider translates from the exact same canonical `list[Message]` snapshot:
- `role="system"` — system prompt and policy rules (never contains restaurant descriptions).
- `role="user"` — user messages.
- `role="assistant"` — model replies and structured `tool_calls`.
- `role="tool"` — MCP tool execution outputs with `tool_call_id` and `name`.

Because `FallbackLLMRouter` sends `copy.deepcopy(history_snapshot)` to each attempt, a failing provider cannot mutate or lose prior messages or tool results before the fallback provider runs.

### Streaming Fallback Safety

In `router.stream()`, fallback occurs automatically if a provider fails **before** yielding any chunk to the user. If a stream fails mid-sentence after output has already been emitted, the router stops instead of splicing text from two different models together.

### Idempotency Guarantee

Stateful MCP tools (`add_to_cart`, `update_cart_item`, `remove_from_cart`, `clear_cart`, `place_order`) receive a deterministic `idempotency_key` derived from `(session_id, turn_id, tool_name, canonical_arguments)`. When executed through `IdempotencyStore.run_once(key, action)`, repeated calls during retries return the original result without duplicating cart items or placing duplicate orders.

Phase 2 will persist these keys in Supabase PostgreSQL with a `UNIQUE` constraint and transaction scope.

### Security & Observability

- API keys are read strictly from environment variables via `backend/app/config.py`.
- `GET /health` and `GET /api/llm/providers` expose only boolean `configured` flags and model names — never key values.
- `telemetry.redact_secrets()` strips Gemini (`AIza...`), Groq (`gsk_...`), OpenRouter (`sk-or-...`), generic `sk-...`, `Bearer ...`, and `api_key=...` patterns plus any explicit secret values before logging.
- Estimated costs in `telemetry.py` are approximate USD estimates based on static per-1M token rates and should be updated if model pricing changes.

## 4. Phase 2 Database Layer (`backend/app/db/`)

| Module / File | Responsibility |
| --- | --- |
| `db/session.py` | Lazily initializes SQLAlchemy async engine (`asyncpg`), normalizes Supabase URLs safely (strips `sslmode`/`pgbouncer`, sets `ssl="require"`, disables prepared-statement cache on port `6543`), and exposes `check_database_health()` (`SELECT 1`). Never logs credentials. |
| `db/models.py` | Declares ORM models for all 10 tables: `users`, `profiles`, `restaurants`, `dishes`, `carts`, `cart_items`, `order_confirmations`, `orders`, `order_items`, and `idempotency_records`. |
| `db/idempotency.py` | Transaction-safe PostgreSQL idempotency via `INSERT ... ON CONFLICT DO NOTHING` + `SELECT ... FOR UPDATE`, SHA-256 `request_hash` mismatch rejection (`IdempotencyConflictError`), response replay, and TTL expiration. |
| `db/confirmations.py` | Expiring, single-use order confirmation tokens hashed with SHA-256, bound to `(user_id, cart_id, cart_version, cart_hash)`. Atomic conditional `UPDATE ... WHERE used_at IS NULL` prevents double-spend races. Automatically flags orders above ₹2,000 with `requires_high_value_reconfirm`. |
| `db/catalog_safety.py` | Helpers marking restaurant `description` explicitly as untrusted data (`[UNTRUSTED_DATA:...]=...`) so prompt injections (`R023`, `R058`, `R118`) never reach system instructions. |
| `migrations/versions/0001_initial_schema.py` | Versioned Alembic migration creating all 10 tables, `CHECK` constraints, foreign keys, `GIN` index on `dishes.allergens`, Row Level Security (RLS) on all tables, least-privilege `anon`/`authenticated` grants, and `auth.uid()` per-user policies. |
| `scripts/seed_dataset.py` | Idempotent `INSERT ... ON CONFLICT (id) DO UPDATE` importer preserving original IDs and asserting exactly 120 restaurants, 3,000 dishes, 9 closed restaurants, and 0 orphan dishes. |

### Order Confirmation & Idempotency Flow

```mermaid
sequenceDiagram
    participant U as User / Chat
    participant API as FastAPI Backend
    participant DB as Supabase PostgreSQL

    U->>API: Request checkout summary
    API->>DB: create_order_confirmation(user_id, cart_id)
    DB-->>API: Store token_hash, cart_version, cart_hash, expires_at
    API-->>U: Return summary + raw token (flag if > ₹2,000)

    U->>API: Confirm order (raw_token + idempotency_key)
    API->>DB: BEGIN -> execute_idempotent(INSERT ON CONFLICT + FOR UPDATE)
    API->>DB: consume_order_confirmation(atomic UPDATE WHERE used_at IS NULL AND cart_version match)
    API->>DB: Insert order + order_items + save completed response
    DB-->>API: COMMIT
    API-->>U: Order confirmed (safe to retry — replays cached result)
```

### Security Model
- **No credentials exposed:** `/health/db` returns only `status`, `connected`, and optional `error_type` (exception class name only).
- **RLS enabled on all 10 tables:** `restaurants` and `dishes` are read-only for `anon`/`authenticated`; all user-owned tables enforce `auth.uid()` ownership policies when Supabase's `auth.uid()` function is present.
- **Database integrity:** Strict `CHECK` constraints guard diets, veg types, spice levels, ratings, prices, quantities, `orders.total_inr = subtotal_inr + delivery_fee_inr`, `order_items.line_total_inr = unit_price_inr * quantity`, and foreign keys prevent orphan dishes or deleting referenced catalog items.

## 5. Phase 3 Authentication & Commerce API (`backend/app/`)

Every business rule lives in reusable, FastAPI-independent modules under `backend/app/services/` so Phase 4's MCP server calls the **exact same guardrails** with zero duplication.

| Module | Responsibility |
| --- | --- |
| `security.py` | SHA-256 pre-hash + `bcrypt` (rounds=12) password hashing, HS256 JWT creation/verification (`scope: "mcp:commerce ..."`), sliding-window rate limiters, and `get_current_user` dependency. |
| `errors.py` | Domain error hierarchy (`AuthenticationError`, `AuthorizationError`, `NotFoundError`, `ConflictError`, `GuardrailError`, `RateLimitExceededError`) mapped to consistent JSON error envelopes. |
| `services/guardrails.py` | Diet normalization (`veg`, `nonveg`, `jain`, `eggetarian`), allergen normalization, diet compatibility matrix, closed-restaurant check, explicit budget check, and dataset-based Haversine ETA formula. |
| `services/auth.py` | `signup_user`, `login_user`, `create_eval_user_and_token`, `get_profile`, `update_profile`. |
| `services/catalog.py` | `search_restaurants`, `get_menu` — deterministic sorting, pagination, closed-restaurant exclusion, and untrusted `description` omitted from responses. |
| `services/cart.py` | `view_cart`, `add_to_cart`, `update_cart_item`, `remove_from_cart`, `swap_cart_item`, `clear_cart` — `SELECT ... FOR UPDATE` row locking, monotonic `cart.version`, strict guardrails, persistent idempotency. |
| `services/orders.py` | `preview_order`, `place_order`, `list_orders`, `get_order`, `track_order`, `cancel_order` — atomic transaction, high-value (> ₹2,000) double-confirm enforcement, deterministic timestamp-based lifecycle simulator. |
| `migrations/versions/0002_phase3_auth_commerce.py` | Non-destructive migration adding `users.is_eval_user`, `order_confirmations.high_value_confirmed*`, `orders.placed_at/cancelled_at/cancellation_reason`, updated diet (`eggetarian`) and status (`PLACED`..`DELIVERED`, `CANCELLED`) constraints. |

### ETA Formula
Following `twiggy_genie_v1/README.md`: `ETA = prep_minutes + travel time from restaurant lat/lng to user address`.
- Travel distance uses the standard Haversine great-circle formula.
- Because the dataset README does not pin a courier speed constant, Twiggy Genie uses a documented `COURIER_SPEED_KMH = 25.0` km/h urban speed with a minimum 5-minute travel buffer (and city-center fallback coordinates when a user has not yet saved `lat`/`lng`).

### Order Lifecycle & Cancellation Rules

```mermaid
stateDiagram-v2
    [*] --> PLACED: atomic place_order()
    PLACED --> ACCEPTED: +60s
    ACCEPTED --> PREPARING: +25% ETA
    PREPARING --> OUT_FOR_DELIVERY: +65% ETA
    OUT_FOR_DELIVERY --> DELIVERED: +100% ETA
    PLACED --> CANCELLED: cancel_order()
    ACCEPTED --> CANCELLED: cancel_order()
    DELIVERED --> [*]
    CANCELLED --> [*]
```

- All timestamps are persisted in PostgreSQL (`orders.placed_at`, `orders.eta_minutes`, `orders.cancelled_at`), so tracking works deterministically across backend restarts.
- Cancellation is permitted **only** in `PLACED` or `ACCEPTED`. `PREPARING`, `OUT_FOR_DELIVERY`, `DELIVERED`, and `CANCELLED` reject cancellation with HTTP `409`.

## 6. Phase 4 Secure MCP Server (`backend/app/mcp/`)

The MCP server exposes Twiggy Genie's food-commerce layer at the exact endpoint `/mcp` using the official Python MCP SDK (`mcp 1.12.4`) with **Streamable HTTP** (`stateless_http=True`, `json_response=True`).

| Module | Responsibility |
| --- | --- |
| `mcp/auth.py` | `MCPBearerAuthASGI` validates `Authorization: Bearer <jwt>` on every `/mcp` HTTP request, enforces per-IP rate limiting (`300/min`), checks DB active status, and binds `AuthenticatedUser` into a request-scoped `ContextVar` (reset in `finally:`). |
| `mcp/server.py` | Registers all 8 mandatory MCP tools with `ToolAnnotations`, typed schemas (zero `user_id` parameters), DNS rebinding / `Origin` protection via `TransportSecuritySettings`, and direct delegation to `backend/app/services/*`. |
| `mcp/telemetry.py` | `MCPToolTelemetry` logs sanitized tool events (`tool_name`, `request_id`, `status`, `duration_ms`, `validation_outcome`, `error_category`, `retryable`, `retry_or_recovery`) with `redact_secrets()` — never logs JWTs, raw confirmation tokens, or PII. |

```mermaid
flowchart LR
    C["External MCP Client / Phase 5 Genie"] -->|"POST /mcp + Bearer JWT"| AUTH["MCPBearerAuthASGI (401 on invalid/expired)"]
    AUTH -->|"ContextVar user_id"| SEC["TransportSecuritySettings (Host/Origin)"]
    SEC --> FMCP["FastMCP Stateless Streamable HTTP"]
    FMCP --> T["8 Mandatory Tools"]
    T --> SVC["Shared backend/app/services/*"]
    SVC --> DB["Supabase PostgreSQL"]
    T --> TEL["MCPToolTelemetry (Redacted)"]
```

- **No trailing-slash redirect:** Mounted directly via Starlette `Route("/mcp", endpoint=create_mcp_asgi_app())` with lifecycle managed in FastAPI `app_lifespan()`.
- **Human-approval boundary:** `place_order` validates `confirmation_id` and `confirm_high_value` strictly on the backend to match the tool contract; a boolean emitted by an LLM alone is **not** proof of genuine human approval. Phase 5's UI/orchestrator must collect real human approval before calling `place_order` or `cancel_order`.
- **Ambiguous outcome safety:** Unexpected DB errors inside `place_order` return `category="ambiguous_outcome"` and `retryable=False`, instructing callers to check existing orders or retry only with the exact same `idempotency_key`.

## 7. Phase 5 Genie Autopilot, Approval Gate & UI

| Module | Responsibility |
| --- | --- |
| `agent/mcp_client.py` | Official Python MCP SDK client (`streamablehttp_client` + `ClientSession`) connecting to `/mcp` with user Bearer JWT, normalizing FastMCP's `"Error executing tool <name>: {...}"` prefix, enforcing timeouts. |
| `agent/orchestrator.py` | Single intelligent Genie Autopilot loop (`MAX_TOOL_STEPS=6`, `MAX_TURN_SECONDS=45`, duplicate-call detection), injecting profile rules safely, intercepting `place_order`/`cancel_order`, emitting typed SSE events, and persisting sanitized `agent_activity_events`. |
| `agent/events.py` | Typed SSE event contract (`message_start`, `message_delta`, `tool_start`, `tool_result`, `validation_result`, `provider_fallback`, `cart_updated`, `order_preview`, `approval_required`, `order_placed`, `order_status`, `error`, `message_end`). |
| `services/approvals.py` | Server-enforced human approval gate (`pending_approvals` table). Fernet-encrypts raw confirmation tokens using a SHA-256 key derived from `JWT_SECRET`, validates owner/expiry/cart version/cart hash/high-value double confirm, scrubs tokens on execution, uses deterministic `idempotency_key=f"approval-{id}"`. |
| `api/approvals.py` & `api/chat.py` | Trusted user-only REST endpoints (`/api/approvals/*`, `/api/chat`, `/api/conversations/*`, `/api/activity`). Never exposed as MCP tools to the LLM. |
| `migrations/versions/0003_phase5_chat_approvals.py` | Non-destructive migration adding `conversations`, `conversation_messages`, `pending_approvals`, and `agent_activity_events` with RLS enabled. |

```mermaid
sequenceDiagram
    participant U as Human User (React UI)
    participant Chat as POST /api/chat (Genie)
    participant MCP as /mcp (Streamable HTTP)
    participant AP as /api/approvals/{id}/decide
    participant DB as Supabase PostgreSQL

    U->>Chat: "Order 7 dosas from R001"
    Chat->>MCP: add_to_cart / preview_order (Bearer JWT)
    MCP-->>Chat: preview + confirmation_id
    Chat->>DB: Store pending_approvals (Fernet-encrypted token)
    Chat-->>U: SSE approval_required (NO raw token!)
    U->>AP: Explicit Click: Approve (+ high-value checkbox if > ₹2,000)
    AP->>DB: Verify owner, cart_version, cart_hash, expiry, HV flag -> atomic place_order()
    DB-->>AP: Order PLACED (token scrubbed)
    AP-->>U: Confirmed simulated order + tracking timeline
```

## 8. Demo Mode & Genie AI Connect (BYOK)

| Module | Responsibility |
| --- | --- |
| `llm/demo.py` | `DemoLLMProvider` implementing `LLMProvider` with deterministic intent parsing & reference resolution emitting **real MCP `ToolCall`s** (zero external API calls, clearly tagged deterministic). |
| `llm/byok.py` | `UserAISessionStore` (process-local Fernet-encrypted ephemeral per-user credential store with TTL, logout/disconnect purge, and strict cross-user isolation), fixed official provider allowlist (`PROVIDER_CATALOG`, SSRF-proof), and `validate_provider_credential()`. |
| `api/ai_connect.py` | Authenticated REST API (`/api/ai/status`, `/api/ai/mode`, `/api/ai/connect`, `/api/ai/disconnect`) with rate limiting (`10/min`), explicit test-request consent, and redacted `agent_activity_events` logging. |
| `components/GenieAIConnectSidebar.tsx` | Collapsible left-sidebar configuration panel, operating mode selector, masked key input (cleared immediately on submit), provider status dots (Green/Amber/Red/Grey), disconnect & Demo Mode controls. |
| `components/PoweredBySection.tsx` | Compact bottom-sidebar technology stack summary distinguishing *integrated adapters* from *connected providers*. |

- **Known limitation:** In-memory BYOK storage is scoped to one worker process and resets on server restart (no persistent credential vault or paid infrastructure added in this phase).
- **Phase 5.1 deferral:** Live external LLM verification is deferred until after Phase 6 and before the official Phase 7 AI intent evaluations.

## 9. Phase 6 Advanced P1 Intelligence (`backend/app/services/intelligence/`)

| Module | Responsibility |
| --- | --- |
| `intelligence/memory.py` | Persistent user-approved preferences (`user_memories`, Alembic `0004_phase6_genie_memory`, RLS enabled). Separates explicit preferences, read-only observed simulated order history, and unapproved suggestions. Regex blocks credentials; clearing memory retains `orders`. |
| `intelligence/optimizer.py` | Deterministic bounded combo optimizer with single-query batched dish loading across up to 12 open restaurants (`MAX_COMBO_ITEMS=3`, `MAX_COMBINATIONS_EVALUATED=2000`). Filters by Genie Shield first; single-restaurant compatible; documented weights (`rating 0.45`, `budget_efficiency 0.30`, `eta_speed 0.15`, `preference_match 0.10`). |
| `intelligence/comparison.py` | Separates safety gate (`eligible=False` for closed/diet/allergen/budget violations) from transparent weighted ranking (`DISH_SCORE_WEIGHTS`, `RESTAURANT_SCORE_WEIGHTS`). Excludes untrusted restaurant `description` text. |
| `intelligence/recovery.py` | Classifies failures into 5 classes (`retryable_transient`, `recoverable_business_rule`, `requires_user_approval`, `ambiguous_outcome`, `permanent`). Finds open/safe alternatives without weakening rules, auto-modifying carts, or blindly retrying ambiguous orders. |
| `intelligence/explain.py` | Emits structured `verified_facts`, `calculations`, `user_preferences`, `ranking_factors`, and `missing_information` disclosures (never private chain-of-thought or "guaranteed allergen-free" claims). |
| `api/intelligence.py` | Authenticated REST API for memory CRUD, budget optimization, dish/restaurant comparison, recovery suggestions, and `GET /api/activity/metrics` (honest `None` when no duration data exists). |

### Single-Session MCP Reuse per Turn
In `backend/app/agent/orchestrator.py`, `run_genie_turn()` opens **one** authenticated `mcp_client.session()` context for the entire tool loop (`list_tool_defs_on()` once + `call_tool_on()` for every step), logging `mcp_session_opened` with measured `mcp_connect_ms`. (Note: `/mcp` remains `stateless_http=True` on the server side to guarantee zero cross-user state leakage.)

### Phase 6 Frontend (`frontend/src/components/`)
- `WhyRecommended.tsx` — Collapsible evidence card rendered across optimizer, comparison, and chat results.
- `MemoryView.tsx` — Personalization toggle, preference editor/field deletion, read-only order history, suggestion approval/dismissal, clear-all confirmation.
- `BudgetOptimizerView.tsx` — Bounded meal optimizer form, scoring weights disclosure, explicit "Add Combination to Cart" action.
- `ComparisonView.tsx` — Dish & restaurant side-by-side comparison cards highlighting `Incompatible` blockers and transparent badges.
- `ActivityPanel.tsx` — Enhanced with real metrics grid (`N/A` when unavailable).

## 10. Phase 5.1 Live AI Verification Fixes

- **Gemini 3.5 `thought_signature` preservation (`llm/base.py`, `llm/providers.py`):** `ToolCall.metadata` stores provider-local `gemini_thought_signature` bytes from Gemini 3.x `function_call` parts and echoes them back inside subsequent `function_call` requests, fixing multi-turn HTTP `400 INVALID_ARGUMENT` errors while remaining ignored by Groq/OpenRouter during fallback.
- **Reusable MCP lifespan (`mcp/server.py`):** `mcp_lifespan()` constructs a fresh `StreamableHTTPSessionManager` on every app startup so sequential pytest/uvicorn lifespans run cleanly in one Python process.
- **Cross-city ETA sanity (`services/catalog.py`):** When browsing restaurants >100 km away from the user's saved city coordinates (e.g., *"All cities"*), ETA falls back to the restaurant's own city centroid instead of clamping inter-city rides to `130 min`.
- **Verified live model IDs (Dec 2026):** `gemini-3.5-flash-lite` (primary), `openai/gpt-oss-120b` (secondary), `nvidia/nemotron-3.5-lightning:free` (tertiary, `$0` verified).

## 11. Phase 7 Evaluation & Security Architecture

- **Reproducible eval runner (`scripts/eval_intents.py`):** Evaluates all 40 unmodified intents from `twiggy_genie_v1/intents.json` against live AI providers + `/mcp` + Supabase using isolated `POST /api/eval/token` accounts, incremental JSON checkpointing, `--merge` resumption, and direct PostgreSQL state verification (`cart_items`, `orders`, `pending_approvals`).
- **Telemetry aggregation (`agent/orchestrator.py`):** `message_end` SSE event reports exact `prompt_tokens`, `completion_tokens`, `total_tokens`, `estimated_cost_usd` (`null` when unpinned), `fallback_count`, and `llm_calls`.
- **Single-session DB optimization (`mcp/server.py`):** `search_restaurants` and `get_menu` load user coordinates inside the same DB session used for catalog queries.
- **Automated security audit (`scripts/security_audit.py`):** Verifies 11 control groups (15 RLS tables, JWT/expiry/tamper, MCP Origin protection, SQLi, prompt-injection exclusion, guardrails, confirmation/high-value/idempotency, cross-user isolation, BYOK SSRF + memory credential blocking, secret redaction, rate limiting).

## 12. Remaining Phases (Approved 9-Phase Roadmap)

See [DEVELOPMENT_ROADMAP.md](./DEVELOPMENT_ROADMAP.md):
- **Phase 8 (Next):** Live HTTPS deployment.
- **Phase 9:** Final demonstration & technical walkthrough.
