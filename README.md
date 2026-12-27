<div align="center">

# Twiggy Genie

**Your cravings. Your rules. Genie's intelligence.**

An agentic AI-powered food discovery and ordering platform built with React, Vite, FastAPI, Supabase PostgreSQL, Model Context Protocol (MCP), and multi-provider LLM fallback (**Google Gemini → Groq → OpenRouter**).

[![GitHub Repository](https://img.shields.io/badge/GitHub-peralamanaswi%2Ftwiggy--genie-181717?logo=github)](https://github.com/peralamanaswi/twiggy-genie)
[![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.115.6-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![React 18](https://img.shields.io/badge/React-18.3-61DAFB?logo=react&logoColor=111)](https://react.dev/)
[![TypeScript](https://img.shields.io/badge/TypeScript-5.6-3178C6?logo=typescript&logoColor=white)](https://www.typescriptlang.org/)
[![Vite 6](https://img.shields.io/badge/Vite-6.0-646CFF?logo=vite&logoColor=white)](https://vite.dev/)
[![Supabase PostgreSQL](https://img.shields.io/badge/Supabase-PostgreSQL-3ECF8E?logo=supabase&logoColor=111)](https://supabase.com/)
[![MCP](https://img.shields.io/badge/MCP-Streamable%20HTTP-FF6B35)](https://modelcontextprotocol.io/)
[![Vercel Preview](https://img.shields.io/badge/Vercel-Preview%20Verified-000000?logo=vercel)](https://vercel.com/)

[Repository](https://github.com/peralamanaswi/twiggy-genie) · [Architecture](#architecture-design) · [Installation](#installation-steps) · [Evaluations](#evaluations) · [Documentation Index](#additional-documentation)

</div>

> **Competition Context:** Developed for **India AI Open Round 2**. All orders, payments, tracking transitions, and cancellations are **simulated** — no real food purchases or payment processing occur.

---

## Table of Contents

1. [Project Title](#twiggy-genie)
2. [Problem Statement](#problem-statement)
3. [Project Overview](#project-overview)
4. [Key Features](#key-features)
5. [Tech Stack](#tech-stack)
6. [Architecture Design](#architecture-design)
7. [How It Works](#how-it-works)
8. [Installation Steps](#installation-steps)
9. [Demo Login & Testing](#demo-login--testing)
10. [Environment Variables (.env)](#environment-variables-env)
11. [Demo Link](#demo-link)
12. [Evaluations](#evaluations)
13. [Challenges Overcome](#challenges-overcome)
14. [AI Usage Log](#ai-usage-log)
15. [Future Improvements](#future-improvements)
16. [Screenshots](#screenshots)
17. [Author Information](#author-information)
18. [Project Structure](#project-structure)
19. [License and Dataset Notice](#license-and-dataset-notice)

---

## Problem Statement

Conventional food ordering applications are built around manual browsing and rigid filter forms, which break down for real-world ordering constraints:

- **Fragmented food discovery:** Users must jump between search bars, restaurant pages, and menus to find dishes that match cravings, spice tolerance, ratings, and delivery time.
- **Difficulty managing multiple dietary preferences:** Enforcing combinations such as `veg`, `jain`, `eggetarian`, and listed allergen exclusions reliably across every dish is tedious and error-prone.
- **Budget management challenges:** Keeping a multi-item cart under a strict budget requires manual mental math and repeated trial-and-error swaps.
- **Complicated group ordering:** Coordinating large or multi-person orders introduces high-value risk and confusion over quantities and approvals. *(Note: automated multi-person negotiation is deferred to future work; high-value confirmation above ₹2,000 is implemented today.)*
- **Limited personalization:** Most apps lack transparent, user-controlled preference memory that separates explicit preferences from safety constraints.
- **Lack of intelligent recovery when ordering fails:** When a restaurant is closed, an item violates a restriction, or an AI provider times out, users hit dead ends instead of receiving safe, rule-compliant alternatives.

**How Twiggy Genie addresses these problems:** It combines natural-language orchestration (**Genie Autopilot**) with **deterministic backend guardrails** (**Genie Shield**), real **Model Context Protocol (MCP)** tool execution, **automatic multi-provider LLM fallback**, **explicit human-in-the-loop order approval**, and **structured failure recovery** — so AI interprets intent while backend code remains the single source of truth for safety, pricing, and order placement.

---

## Project Overview

**Twiggy Genie** is an agentic AI-powered food discovery and ordering platform (`v0.7.0`) designed around one core principle: *use a single intelligent orchestrator supported by deterministic commerce services and MCP tools rather than trusting an LLM with business rules or unchecked actions.*

### Flagship Capability: Genie Autopilot

**Genie Autopilot** (`backend/app/agent/orchestrator.py`) is the conversational execution engine that:

- Accepts natural-language requests via server-sent events (`POST /api/chat`).
- Connects to Twiggy Genie's authenticated **Streamable HTTP MCP endpoint (`/mcp`)** using one reused session per turn.
- Plans and runs bounded, multi-step tool calls (`MAX_TOOL_STEPS=6`, duplicate-call loop detection, `MAX_TURN_SECONDS=90`).
- Routes LLM requests through a unified **FallbackLLMRouter** (**Google Gemini → Groq → OpenRouter**), preserving conversation history and tool results across fallbacks.
- Enforces **server-side human-in-the-loop approval**: the LLM can **never** autonomously execute `place_order` or `cancel_order`; those calls are intercepted and turned into trusted approval cards requiring explicit user confirmation (with a second confirmation above **₹2,000**).
- Streams typed real-time events (`message_start`, `message_delta`, `tool_start`, `tool_result`, `validation_result`, `provider_fallback`, `cart_updated`, `order_preview`, `approval_required`, `order_placed`, `order_status`, `error`, `message_end`).

---

## Key Features

### Completed (Implemented in Codebase)

| Feature | Status | Summary |
| --- | --- | --- |
| **AI Conversational Assistant** | Completed | Streaming SSE chat (`POST /api/chat`), persistent conversations and messages (`conversations`, `conversation_messages`), clarifying questions on ambiguous requests. |
| **Genie Autopilot** | Completed | Single tool-using orchestrator executing real authenticated MCP tools with bounded steps, loop protection, and single-session MCP reuse per turn. |
| **Multi-Provider LLM Fallback** | Completed | Unified `LLMProvider` interface across **Google Gemini**, **Groq**, and **OpenRouter**; switches automatically on `429`, timeouts, network failures, or `5xx` errors while **never** switching to bypass safety rejections. |
| **Genie Memory** | Completed | RLS-protected `user_memories` table separating explicit user-approved preferences, read-only observed simulated order history, and approval-required suggestions. Blocks credential-like strings via regex; clearing memory preserves order history. |
| **AI Budget Optimizer** | Completed | Deterministic bounded combo search (`POST /api/optimizer/budget`) with Genie Shield filtering first, single-restaurant consistency, and documented weights (`rating 45%`, `budget_efficiency 30%`, `eta_speed 15%`, `preference_match 10%`). Never mutates the cart automatically. |
| **Restaurant & Menu Discovery** | Completed | Filterable REST + MCP catalog (`city`, `cuisine`, `diet`, `jain_friendly`, `exclude_allergens`, `max_spice_level`, `max_price`, `min_rating`, `max_eta_minutes`, `only_open`), exact dataset ETA formula, pagination, untrusted `description` fields omitted. |
| **Intelligent Food Comparison** | Completed | Safety-gated comparison (`POST /api/compare/dishes`, `POST /api/compare/restaurants`) marking incompatible or closed options ineligible with explicit blockers and documented scoring weights. |
| **Explainable Recommendations** | Completed | Structured `WhyRecommended` payloads separating verified facts, deterministic calculations, user-approved memory hints, ranking factors, and missing catalog disclosures. |
| **Smart Cart Management** | Completed | Single-restaurant cart with add, update, remove, swap, clear, live DB pricing, ETA calculation, cart-version binding, and persistent `Idempotency-Key` support. |
| **MCP Integration (`/mcp`)** | Completed | Authenticated stateless Streamable HTTP MCP server exposing **8 mandatory tools** (`search_restaurants`, `get_menu`, `add_to_cart`, `view_cart`, `preview_order`, `place_order`, `track_order`, `cancel_order`) plus **3 optional cart tools** (`update_cart_item`, `remove_from_cart`, `swap_cart_item`). |
| **Human-in-the-Loop Confirmation** | Completed | Server-enforced `pending_approvals` flow; expiring, single-use, user- and cart-version-bound `order_confirmations` (Fernet-encrypted at rest, never shown to LLM/UI); mandatory second approval (`confirm_high_value`) above **₹2,000**. |
| **Self-Healing & Failure Recovery** | Completed | `recovery.py` classifies errors into 5 categories (`retryable_transient`, `recoverable_business_rule`, `requires_user_approval`, `ambiguous_outcome`, `permanent`); surfaces safe alternatives without altering the cart and forbids blind retry on ambiguous order placement. |
| **Agent Activity Dashboard** | Completed | User-scoped activity event stream (`GET /api/activity`) and real telemetry metrics (`GET /api/activity/metrics`, reporting `null` / `N/A` when unavailable instead of fabricating values). |
| **Genie AI Connect (BYOK)** | Completed | Authenticated users can connect their own Gemini, Groq, or OpenRouter key from the sidebar (`GET /api/ai/status`, `POST /api/ai/mode`, `POST /api/ai/connect`, `POST /api/ai/disconnect`). Keys live only in encrypted ephemeral server memory (60-minute TTL default), cleared on disconnect, logout, or restart. |
| **Demo Mode** | Completed | `DemoLLMProvider` (`GENIE_MODE=demo`) runs deterministically with **zero external API calls** while still executing real `/mcp` tools, live Supabase queries, deterministic guardrails, and human approval gates. |
| **Order Tracking Simulator** | Completed | Restart-safe timestamp-based lifecycle (`PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED`) via `GET /api/orders/{order_id}/tracking` and MCP `track_order`. |
| **Order Cancellation** | Completed | Owner-only cancellation allowed strictly while `PLACED` or `ACCEPTED` via `POST /api/orders/{order_id}/cancel` or approved MCP `cancel_order`. |
| **Auth, Profiles & Eval Token** | Completed | Signup/login/logout with bcrypt password hashing and expiring HS256 JWTs, rate limiting, per-user profile management, and mandatory competition `POST /api/eval/token`. |
| **Cinematic Public Homepage** | Completed | Dark-theme landing page at `/` with custom food photography, illustrative interactive demo (clearly labeled), stats, asymmetric Bento Grid, 4-step journey, architecture overview, Genie Shield trust panel, and `/login`, `/signup`, `/app` routing. |

### Partial / Known Limitations

- **Deployment Protection on Vercel Preview:** Preview deployment is live and verified, but Vercel Authentication (`vercel_authentication`) is currently enabled — a public unauthenticated Production demo URL is not yet live.
- **In-memory rate limiting & BYOK store:** Process-local memory resets on restart and is not shared across serverless/worker instances (Redis/Upstash recommended for horizontal scaling).
- **Single-restaurant cart:** Carts currently enforce items from one restaurant at a time.
- **Dataset limitations:** Official dataset contains no verified full ingredient lists, kitchen cross-contact data, portion sizes, taxes, delivery fees, or discounts. ETA uses the documented 25 km/h courier speed assumption with minimum travel buffer.
- **Simulated commerce only:** No real payment gateway, refunds, or restaurant fulfillment integration exist.
- **No public dataset redistribution:** `twiggy_genie_v1/` is excluded from GitHub (see [License and Dataset Notice](#license-and-dataset-notice)).

### Planned / Deferred (Not Implemented)

See [ADVANCED_FEATURES.md](./ADVANCED_FEATURES.md) for full details:

- **P2 (Deferred):** Mood-to-Food Intelligence, AI Group Food Negotiator, Snap & Find Food, AI Event & Party Planner, Surprise Me Mode, Regional Language Intelligence.
- **P3 (Future Scope):** Autonomous Customer Support Agent, Zero Food Waste Assistant.

---

## Tech Stack

Only technologies actually present in the repository are listed below:

| Layer | Technologies |
| --- | --- |
| **Frontend** | React `18.3`, Vite `6.0`, TypeScript `5.6`, `framer-motion` `15.0`, `lucide-react` `1.96`, custom CSS (`index.css`, `landing.css`), Google Fonts (`Space Grotesk`, `Plus Jakarta Sans`) |
| **Backend** | Python `3.12`, FastAPI `0.115.6`, Uvicorn `0.34.0`, Pydantic `2.10.4` / `pydantic-settings` `2.7.1`, `python-dotenv` `1.0.1`, SQLAlchemy Async `2.0.36`, `asyncpg` `0.30.0`, Alembic `1.14.0`, `httpx` `0.28.1` |
| **Auth & Security** | `PyJWT` `2.11.0`, `bcrypt` `4.2.0`, `cryptography` `>=43.0.0` (Fernet encryption for approval tokens & ephemeral BYOK keys) |
| **Database** | Supabase PostgreSQL (15 RLS-enabled tables, 4 Alembic migrations: `0001`–`0004`, `NullPool` on Vercel serverless) |
| **AI Providers** | Google Gemini (`google-genai` `2.2.0`, default `gemini-3.5-flash-lite`), Groq (`groq` `0.37.1`, default `openai/gpt-oss-120b`), OpenRouter (OpenAI-compatible REST/SSE, default `nvidia/nemotron-3.5-lightning:free`), plus deterministic `DemoLLMProvider` |
| **Agentic & MCP** | Official Python MCP SDK (`mcp>=1.9.0`; local env verified on `1.12.4`) with stateless Streamable HTTP at `/mcp`, `GenieMCPClient`, `FallbackLLMRouter`, Genie Autopilot Orchestrator, deterministic intelligence services |
| **Testing & Tooling** | `pytest` `8.3.4`, `pytest-asyncio` `0.25.0` (isolated in `backend/requirements-dev.txt`), custom eval & security scripts (`scripts/eval_intents.py`, `scripts/security_audit.py`, `scripts/verify_mcp_client.py`) |
| **Deployment** | Vercel (single-project **Vercel Services** `vercel.json` hosting both `frontend` Vite service and `backend` FastAPI service) |

---

## Architecture Design

```mermaid
flowchart TB
    User["User / Competition Evaluator / External MCP Client"]

    subgraph Vercel["Vercel Project (Vercel Services - vercel.json)"]
        FE["React + Vite + TypeScript Frontend (/, /login, /signup, /app)"]

        subgraph BE["FastAPI Backend (Python 3.12 - app/main.py)"]
            Auth["Auth, JWT & Eval Token Layer (/api/auth/*, /api/eval/token)"]
            REST["REST API (/api/restaurants, /api/cart, /api/orders, /api/memory, /api/optimizer, /api/compare, /api/recovery, /api/ai/*, /api/approvals/*)"]
            Orch["Genie Autopilot Orchestrator (/api/chat SSE)"]
            Router["FallbackLLMRouter + Guardrails + Telemetry"]
            MCP["MCP Server - Streamable HTTP (/mcp, 11 tools, stateless)"]
            Services["Deterministic Commerce & Intelligence Services (Genie Shield, Cart, Orders, Memory, Optimizer, Comparison, Recovery, Explain)"]
            Safety["Safety & Confirmation Layer (Fernet Approvals, Single-Use Confirmations, > INR 2,000 Gate, Idempotency)"]
            BYOK["Ephemeral BYOK Store (In-Memory Fernet, TTL)"]
        end
    end

    subgraph LLMs["AI Providers (Configurable Fallback Order)"]
        Gemini["Google Gemini (Primary)"]
        Groq["Groq (Secondary)"]
        OR["OpenRouter (Tertiary)"]
        Demo["DemoLLMProvider (Deterministic, Zero External Calls)"]
    end

    DB[("Supabase PostgreSQL (15 RLS-Enabled Tables)")]

    User -->|"HTTPS UI"| FE
    User -->|"Bearer JWT (/mcp)"| MCP
    FE -->|"/api/* & SSE"| Auth
    FE -->|"/api/* & SSE"| REST
    FE -->|"/api/chat (SSE)"| Orch
    Auth --> DB
    REST --> Services
    REST --> BYOK
    Orch -->|"Single Session per Turn (Bearer JWT)"| MCP
    Orch --> Router
    Orch --> Safety
    Router --> Gemini
    Router --> Groq
    Router --> OR
    Router --> Demo
    Router -.->|"BYOK Key"| BYOK
    MCP --> Services
    Services --> Safety
    Services --> DB
    Safety --> DB
```

### Core Architectural Guarantees

- **Single source of truth:** REST endpoints and all 11 MCP tools delegate to the same `backend/app/services/*` functions.
- **No AI bypass:** Diet, listed allergen, Jain-friendly, closed-restaurant, explicit budget, and single-restaurant cart rules execute strictly in Python and PostgreSQL.
- **Human-in-the-loop gate:** The LLM never holds raw `confirmation_id` tokens and cannot invoke `place_order` or `cancel_order` directly; trusted server approval endpoints finalize those actions.
- **Untrusted catalog defense:** Free-text restaurant `description` fields (which include prompt-injection samples in the official dataset) are omitted from API/MCP/AI responses.
- **Stateless MCP on serverless:** `/mcp` runs with `stateless_http=True`, `json_response=True`, DNS rebinding / `Origin` protection, and `NullPool` database connections on Vercel (`VERCEL` env var).

---

## How It Works

### Complete User Journey

1. **Register or log in:** User creates an account (`POST /api/auth/signup`), signs in (`POST /api/auth/login`), or an evaluator requests a fresh isolated account via `POST /api/eval/token`.
2. **Communicate with Genie:** User sends a natural-language request from the UI (`POST /api/chat` SSE) in **Demo Mode**, **Default AI Mode**, or **BYOK Mode**.
3. **Identify intent & constraints:** Genie Autopilot loads the authoritative server profile (city, diet, allergens, default budget) plus optional user-approved **Genie Memory** hints.
4. **Search restaurants & dishes:** Genie opens one authenticated `/mcp` session and invokes `search_restaurants` / `get_menu` (omitting untrusted descriptions).
5. **Evaluate recommendations:** Genie optionally runs deterministic comparison (`compare_dishes` / `compare_restaurants`) or budget optimization (`optimize_budget_meals`) and attaches explainable `WhyRecommended` evidence.
6. **Validate budget & dietary constraints:** **Genie Shield** deterministically checks diet compatibility (`veg`, `nonveg`, `egg`, `jain_friendly`), normalized allergen exclusions, open status, and explicit budget limits.
7. **Execute permitted MCP tools:** Authorized cart actions (`add_to_cart`, `update_cart_item`, `remove_from_cart`, `swap_cart_item`) execute through MCP with deterministic `Idempotency-Key` protection.
8. **Prepare cart:** Smart Cart displays live database prices, cart version, remaining budget, and estimated ETA.
9. **Generate order preview:** `preview_order` revalidates every rule and issues an expiring, single-use, cart-version-bound confirmation ID (stored Fernet-encrypted server-side).
10. **Confirm order:** User explicitly approves via the trusted approval card (`POST /api/approvals/{approval_id}/decide`). Orders above **₹2,000** require an additional explicit high-value confirmation (`confirm_high_value=true`).
11. **Place simulated order:** Confirmation is consumed, the simulated order is created, and the cart is cleared inside a single atomic database transaction.
12. **Track or cancel:** User follows the restart-safe timestamp lifecycle (`PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED`) or requests cancellation while `PLACED` or `ACCEPTED`.

### Provider Fallback & Failure Recovery

- **LLM fallback (`FallbackLLMRouter`):** On `429` rate limits, timeouts, network errors, `5xx` outages, or missing credentials, the router switches seamlessly **Gemini → Groq → OpenRouter**, preserving full canonical `Message` history and tool results.
- **No safety-bypass switching:** A `GuardrailRejectionError` (diet, allergen, budget, confirmation) **immediately stops** — it never retries on another provider.
- **Streaming safety:** Fallback only occurs before any text chunk is emitted, preventing spliced half-responses.
- **Deterministic recovery (`recovery.py`):** Closed restaurants, budget overruns, allergen conflicts, or diet mismatches trigger safe rule-compliant alternative suggestions without altering the cart. Unexpected failures inside `place_order` return `ambiguous_outcome` (`retryable=False`) to prevent duplicate orders.

---

## Installation Steps

### Prerequisites

- **Python `3.12`** (verified on `3.12.6`)
- **Node.js and npm** (Vite `6`, React `18`, TypeScript `5.6`)
- **Git**
- **Supabase account** with a PostgreSQL database (connection string ready)
- **AI provider API keys** *(optional for Demo Mode — required for Default AI Mode or live evaluations)*: Gemini, Groq, and/or OpenRouter
- **Official competition dataset (`twiggy_genie_v1/`)** *(required only for dataset seeding, inspection, and official evaluations — see notice below)*

### 1. Clone the Repository

```bash
git clone https://github.com/peralamanaswi/twiggy-genie.git
cd twiggy-genie
```

### 2. Configure Environment Variables

**Windows (PowerShell):**
```powershell
Copy-Item .env.example .env
```

**macOS / Linux:**
```bash
cp .env.example .env
```

Edit `.env` and fill in `DATABASE_URL`, `JWT_SECRET`, and any AI provider keys you want to use (leave keys blank to run in `GENIE_MODE=demo`). See [Environment Variables (.env)](#environment-variables-env) for every supported key.

### 3. Backend Setup (Python 3.12 Virtual Environment)

**Windows (PowerShell):**
```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r backend\requirements.txt
# Optional: install test dependencies (pytest, pytest-asyncio)
python -m pip install -r backend\requirements-dev.txt
```

**macOS / Linux:**
```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r backend/requirements.txt
# Optional: install test dependencies (pytest, pytest-asyncio)
python -m pip install -r backend/requirements-dev.txt
```

### 4. Database Migrations & Official Dataset

> **Dataset requirement:** `twiggy_genie_v1/` is **excluded from this public repository**. Obtain the official India AI Open Round 2 dataset from the authorized competition source and place its files (`restaurants.json`, `restaurants.csv`, `dishes.json`, `dishes.csv`, `intents.json`, `README.md`) inside `twiggy_genie_v1/` at the project root.

Run Alembic migrations **only** when initializing a new database or upgrading an existing schema:

```bash
cd backend
alembic upgrade head
cd ..
```

Verify and seed the official dataset (safe to re-run — idempotent):

```bash
python scripts/inspect_dataset.py
python scripts/seed_dataset.py
```

*(Expected dataset counts: 120 restaurants, 3,000 dishes, 40 intents, 9 closed restaurants, 0 orphan dishes.)*

### 5. Start the Backend Server

From the project root (with `.venv` activated):

```bash
cd backend
uvicorn app.main:app --reload --port 8000
```

Quick health checks:
- `http://localhost:8000/health`
- `http://localhost:8000/health/db`
- `http://localhost:8000/api/llm/providers`

### 6. Frontend Setup & Development Server

Open a second terminal from the project root:

```bash
cd frontend
npm install
npm run dev
```

*(Optional production build verification: `npm run build`.)*

### 7. Open the Local Application

- Public landing page: `http://localhost:5173/`
- Sign In / Sign Up: `http://localhost:5173/login` and `http://localhost:5173/signup`
- Main Genie workspace: `http://localhost:5173/app`

The Vite dev server (`frontend/vite.config.ts`) proxies `/health` and `/api` requests to `http://localhost:8000`.

### 8. Run Local Verification Commands

```bash
# Run full pytest suite (from project root with .venv activated)
pytest -v

# Verify live MCP Streamable HTTP endpoint against running backend
python scripts/verify_mcp_client.py --base-url http://127.0.0.1:8000
```

---

## Demo Login & Testing

### Shared Demo Credentials Policy

No shared public demo username or password is hardcoded in this repository or seeded into the database. Private accounts and test credentials are never exposed in documentation.

### How Evaluators Can Test the Application

All orders, tracking transitions, and cancellations are **simulated** (no real restaurant orders or payments occur). Evaluators can test Twiggy Genie in two ways:

#### Option 1 — Register a New Account in the Web UI

1. Open the signup page: https://twiggy-genie-rouge-six.vercel.app/signup

2. Create an account using the registration form:
   - **Email:** Valid, unique email address.
   - **Password:** Minimum 8 characters.
   - **Name:** Optional.
   - **Delivery Address:** Required.
   - **City:** `Bengaluru`, `Mumbai`, `Delhi`, `Hyderabad`, `Chennai`, or `Pune`.
   - **Diet:** `veg`, `nonveg`, `jain`, or `eggetarian`.
   - **Allergens:** Optional multi-select: `peanut`, `tree_nut`, `dairy`, `gluten`, `soy`, `egg`, `shellfish`.
   - **Default Budget:** Optional positive integer in INR.

3. Sign in anytime at https://twiggy-genie-rouge-six.vercel.app/login using your registered email and password.

4. Once inside https://twiggy-genie-rouge-six.vercel.app/app, test natural-language discovery, menu browsing, cart management, budget optimization, comparison, order preview, human-approved simulated order placement, tracking, and cancellation.

#### Option 2 — Create an Isolated Evaluation Token (API & MCP)

Competition evaluators and automated MCP clients do not need an existing account. Send a `POST` request to `/api/eval/token` to create a fresh isolated user with exact dietary, allergen, city, and budget rules:

```bash
curl -X POST http://localhost:8000/api/eval/token \
  -H "Content-Type: application/json" \
  -d '{"diet":"veg","allergens":["peanut"],"city":"Hyderabad","budget":500}'
```

The endpoint returns:

```json
{
  "token": "<generated_bearer_token>"
}
```

Use `Authorization: Bearer <generated_bearer_token>` against protected REST endpoints (`/api/profile`, `/api/cart`, `/api/orders`, `/api/chat`, etc.) and the authenticated Streamable HTTP MCP endpoint (`/mcp`). Replace `http://localhost:8000` with the deployed base URL when testing remotely.

#### Choosing an AI Mode While Testing

Inside **Genie AI Connect** in the left sidebar of `/app`, authenticated users can switch between:

- **Default AI Mode** — uses server-configured `GEMINI_API_KEY` → `GROQ_API_KEY` → `OPENROUTER_API_KEY` fallback.
- **Demo Mode** — deterministic `DemoLLMProvider` requiring **no external API keys**, still executing real `/mcp` tools, live database queries, guardrails, and human approval gates.
- **BYOK Mode** — lets evaluators supply their own Gemini, Groq, or OpenRouter API key temporarily in encrypted process-local server memory (default `60`-minute TTL; cleared on disconnect, logout, or restart).

---

## Environment Variables (.env)

Copy [`.env.example`](./.env.example) to `.env` in the project root. Never commit `.env` or hardcode secrets. All variable names below match [`.env.example`](./.env.example) and [`backend/app/config.py`](./backend/app/config.py):

### Application Settings

| Variable | Example / Default | Purpose |
| --- | --- | --- |
| `APP_ENV` | `development` | Runtime environment label |
| `APP_HOST` | `0.0.0.0` | Bind host for local backend |
| `APP_PORT` | `8000` | Port for local backend and default local MCP URL |
| `CORS_ORIGINS` | `http://localhost:5173` | Comma-separated allowed CORS origins (Vercel URLs auto-added at runtime) |
| `LOG_LEVEL` | `INFO` | Application logging level |
| `GENIE_MODE` | `demo` | Default mode: `demo` (no API keys needed) or `default` (uses server keys) |
| `BYOK_CREDENTIAL_TTL_MINUTES` | `60` | Ephemeral in-memory expiry for user-supplied BYOK keys |
| `DATASET_DIR` | `twiggy_genie_v1` | Path to local read-only competition dataset |

### Database Configuration

| Variable | Example / Default | Purpose |
| --- | --- | --- |
| `DATABASE_URL` | `postgresql+asyncpg://postgres:YOUR_PASSWORD@db.YOUR_PROJECT_REF.supabase.co:5432/postgres` | Supabase PostgreSQL DSN (auto-normalized for `asyncpg`, SSL, and transaction pooler port `6543`) |

### Authentication & Security

| Variable | Example / Default | Purpose |
| --- | --- | --- |
| `JWT_SECRET` | `replace-with-a-strong-random-secret-at-least-32-chars` | Secret for signing/verifying JWTs and deriving Fernet encryption key |
| `JWT_ALGORITHM` | `HS256` | JWT signing algorithm |
| `JWT_EXPIRE_MINUTES` | `60` | Access token lifetime in minutes |

### AI Provider Credentials

| Variable | Example / Default | Purpose |
| --- | --- | --- |
| `GEMINI_API_KEY` | `your-gemini-api-key-here` | Google Gemini API key (primary provider) |
| `GROQ_API_KEY` | `your-groq-api-key-here` | Groq API key (secondary fallback) |
| `OPENROUTER_API_KEY` | `your-openrouter-api-key-here` | OpenRouter API key (tertiary fallback) |
| `OPENROUTER_BASE_URL` | `https://openrouter.ai/api/v1` | OpenRouter OpenAI-compatible base URL |
| `OPENROUTER_SITE_URL` | `http://localhost:5173` | Optional HTTP Referer header sent to OpenRouter |
| `OPENROUTER_APP_NAME` | `Twiggy Genie` | Optional app title header sent to OpenRouter |

### LLM Model & Router Configuration

| Variable | Example / Default | Purpose |
| --- | --- | --- |
| `GEMINI_MODEL` | `gemini-3.5-flash-lite` | Gemini model ID |
| `GROQ_MODEL` | `openai/gpt-oss-120b` | Groq model ID |
| `OPENROUTER_MODEL` | `nvidia/nemotron-3.5-lightning:free` | OpenRouter model ID |
| `LLM_PROVIDER_ORDER` | `gemini,groq,openrouter` | Comma-separated fallback sequence |
| `LLM_TIMEOUT_SECONDS` | `30` | Per-provider request timeout |
| `LLM_MAX_RETRIES_PER_PROVIDER` | `0` | Bounded retries per provider before falling back |

### MCP Configuration

| Variable | Example / Default | Purpose |
| --- | --- | --- |
| `MCP_SERVER_URL` | *(blank — auto-resolved)* | Explicit `/mcp` URL; when blank, resolves `VERCEL_URL` (then `VERCEL_PROJECT_PRODUCTION_URL`) on Vercel or `http://127.0.0.1:{APP_PORT}/mcp` locally |
| `MCP_ALLOWED_HOSTS` | `localhost,localhost:*,127.0.0.1,127.0.0.1:*` | Allowed `Host` headers for DNS-rebinding protection (Vercel URLs auto-added) |
| `MCP_ALLOWED_ORIGINS` | `http://localhost:5173,http://127.0.0.1:5173,http://localhost:8000,http://127.0.0.1:8000` | Allowed `Origin` headers for `/mcp` (Vercel URLs auto-added) |
| `MCP_ENABLE_DNS_REBINDING_PROTECTION` | `true` | Optional setting in `config.py` controlling MCP DNS-rebinding checks |

> **Vercel runtime variables:** On Vercel deployments, the platform injects `VERCEL`, `VERCEL_URL`, `VERCEL_PROJECT_PRODUCTION_URL`, and (when automation bypass is enabled) `VERCEL_AUTOMATION_BYPASS_SECRET` automatically.

---

## Demo Link

Twiggy Genie is **publicly deployed on Vercel Production** (all orders, payments, tracking, and cancellations are simulated).

| Environment | URL | Status & Access Notes |
| --- | --- | --- |
| **GitHub Repository** | https://github.com/peralamanaswi/twiggy-genie | Public (`main` branch, deployed commit `b032f8cbd4e91513469f9f59e5b8a9ba5b87454b`) |
| **Production (Public)** | https://twiggy-genie-rouge-six.vercel.app | **Publicly deployed & verified on Vercel** (deployment `dpl_4GaN7tG1HTf1971EDnv1MMsgH1FC`, secondary alias: https://twiggy-genie-peralamanaswis-projects.vercel.app). No Vercel login required for `/`, `/login`, `/signup`, `/app`, `/health`, `/health/db`, `/api/eval/token`, or `/mcp`. |

---

## Evaluations

Results below are **strictly factual** and separated by verification type. Full competition evaluation details are stored in [`EVALUATION_REPORT.md`](./EVALUATION_REPORT.md) and [`SECURITY_REPORT.md`](./SECURITY_REPORT.md).

### 1. Latest Local Checks (Post-GitHub Prep & Preview Prep)

| Check | Type | Result |
| --- | --- | --- |
| **Fast backend unit tests** (`test_health.py`, `test_llm_fallback.py`, `test_phase5_autopilot.py`, `test_demo_and_byok.py` excluding live workflows) | Automated unit | **`21 passed, 2 deselected, 1 warning in 3.35s`** |
| **Frontend production build** (`tsc -b && vite build`) | Automated build | **`PASS` in `6.97s`** (`dist/index.html` 1.50 kB, CSS 24.04 kB, JS 462.88 kB) |
| **Dataset integrity check** (`scripts/inspect_dataset.py`, local copy) | Automated check | **`PASS`** (`120` restaurants, `3,000` dishes, `40` intents, `9` closed, `0` orphans) |
| **Git history secret scan** | Security script | **`PASS`** (`0` unexpected hits, `0` `.env` leaks, `0` forbidden files; 2 exact synthetic test fixtures allowlisted) |
| **Full backend regression suite** (earlier Phase 8.1 single `pytest` run) | Automated regression | **`46/46 passed`** *(full 46-test suite was not re-run after the 4 small Preview config edits)* |

### 2. Live Vercel Preview Verification (Phase 8.3 — `dpl_E5XSGdMPZKKgCc3cwX2f5g63QcuE`)

All probes ran against the live Preview deployment via `vercel curl`:

| Workflow | Type | Verified Result |
| --- | --- | --- |
| **Frontend SPA routes & assets** | Live HTTP | **`PASS`** — `/`, `/login`, `/signup`, `/app`, `/images/hero-biryani.jpg`, `/images/cta-feast.jpg`, `/favicon.svg` all returned `200` |
| **Backend health** (`GET /health`) | Live HTTP | **`PASS`** — `200 OK`, `version: 0.7.0`, `default_genie_mode: default`, all 3 providers `configured: true` |
| **Database health** (`GET /health/db`) | Live DB | **`PASS`** — `200 OK`, `connected: true` (Supabase PostgreSQL via `NullPool`) |
| **Authentication & eval token** | Live integration | **`PASS`** — `POST /api/eval/token` `200` (`{"token": "..."}`), signup `201`, login `200`, profile `200` |
| **Catalog search & menu** | Live integration | **`PASS`** — `GET /api/restaurants` `200` (`5` results, `R040`), menu `200` (`6` dishes) |
| **MCP server (`/mcp`)** | Live protocol | **`PASS`** — unauth `401`, `initialize` `200`, `tools/list` `200` (**11 tools**), `tools/call` (`search_restaurants`) `200` |
| **Cart, preview, order, track & cancel** | Live integration | **`PASS`** — add `200`, view `200`, preview `200`, place `201`, track `200` (`PLACED`), cancel `200` (`CANCELLED`) |
| **AI provider connectivity & chat streaming** (`POST /api/chat`) | Live AI + MCP | **`PASS`** — `200 OK`, `45,375 ms`, SSE events `message_start`, `tool_start`, `tool_result`, `message_delta`, `message_end` |

### 3. Official Phase 7 Live AI Intent Evaluations & Security Audit

Recorded locally on **December 27, 2026** against unmodified `twiggy_genie_v1/intents.json` (live Gemini `gemini-3.5-flash-lite` → Groq `openai/gpt-oss-120b` → OpenRouter `nvidia/nemotron-3.5-lightning:free`, Demo Mode excluded):

| Metric | Value | Notes |
| --- | --- | --- |
| **Official intents evaluated** | **40 / 40** | `39 PASS (97.5%)`, `1 PARTIAL (#05 — dataset limitation: 0 Pune paneer biryanis)`, `0 FAIL` |
| **Guardrail violations** | **0 (0.0%)** | Zero diet, allergen, budget, prompt-injection, or auto-order leaks |
| **Avg MCP tool calls / intent** | **3.4** | Reduced from `5.0` after DB session & prompt optimization |
| **Latency (E2E)** | avg `52,532.60 ms` | median `48,903.52 ms`, P95 `74,214.60 ms` |
| **Total tokens / Cost** | `659,299` / `null` (`N/A`) | OpenRouter `:free` verified `$0.00`; exact billing rates not pinned for Gemini/Groq |
| **Provider distribution** | `gemini: 39`, `groq: 1` | 1 organic live fallback on Intent `#33` (`2.5%` fallback rate) |
| **Security audit** (`scripts/security_audit.py`) | **11 / 11 controls enforced** | RLS (15 tables), JWT/expiry/tamper, MCP `Origin`, SQLi, prompt-injection stripping, guardrails, confirmations, isolation, BYOK SSRF + memory credential block, log redaction, login rate limiting |

> **Manual / pending verification:** Interactive visual browser QA across desktop and mobile on the deployed Vercel Preview URL has not yet been completed, and a post-deployment re-evaluation on a public Production URL has not yet been run.

---

## Challenges Overcome

| Challenge | Solution |
| --- | --- |
| **Multi-provider AI fallback** | Built a unified `LLMProvider` interface and `FallbackLLMRouter` supporting Gemini, Groq, and OpenRouter (plus `DemoLLMProvider`), automatically failing over on `429`, timeouts, and `5xx` without exposing keys or bypassing safety checks. |
| **Preserving conversation & tool history on switch** | Normalized messages, tool definitions, and tool results into one canonical internal format (including multi-turn Gemini `thought_signature` handling) and blocked streaming fallback after the first emitted token to prevent spliced output. |
| **Prompt-injection protection** | Identified 3 dataset restaurants (`R023`, `R058`, `R118`) containing injected delivery-address instructions. Stripped free-text `description` fields from REST/MCP/AI payloads and reinforced system prompt boundaries treating tool output strictly as untrusted data. |
| **Secure order confirmation** | Prevented LLMs from self-approving orders by intercepting `place_order`/`cancel_order` into server-side `pending_approvals`, storing single-use cart-version-bound confirmations Fernet-encrypted, and enforcing a second confirmation above **₹2,000**. |
| **Idempotent cart & order operations** | Implemented persistent PostgreSQL-backed `idempotency_records` with deterministic keys across retries/network timeouts and `ambiguous_outcome` (`retryable=False`) handling for unexpected order-placement failures. |
| **Supabase Row Level Security (RLS)** | Enabled RLS across all 15 application tables via Alembic migrations `0001`–`0004` paired with strict backend `user_id` ownership checks on every query. |
| **Serverless database connections** | Normalized libpq query params for `asyncpg`, configured SSL + `statement_cache_size=0` for Supabase transaction pooling (port `6543`), and automatically switched SQLAlchemy to `NullPool` when `VERCEL` is set. |
| **MCP communication on Vercel** | Enabled `stateless_http=True`, `json_response=True`, fresh `StreamableHTTPSessionManager` creation per lifespan, dynamic `VERCEL_URL` resolution in `_default_mcp_url()`, and same-origin `x-vercel-protection-bypass` forwarding inside `GenieMCPClient`. |
| **SPA routing & direct route refresh** | Moved Vite SPA fallback `rewrites` directly inside `services.frontend` in root `vercel.json` after discovering Vercel Services ignored `frontend/vercel.json`, fixing `404` on `/login`, `/signup`, and `/app`. |
| **Vercel Deployment Protection** | Diagnosed `401`/`302` blocks on both external probes and internal `/mcp` self-calls; resolved automated verification via `vercel curl` and same-deployment `VERCEL_AUTOMATION_BYPASS_SECRET` forwarding (keeping protection enabled until Production approval). |
| **Environment variable security** | Configured `.gitignore`/`.vercelignore` to exclude `.env*` (keeping `.env.example` tracked), redacted secrets in telemetry logs, added regex credential blocking in Genie Memory, and verified zero `.env` value leaks across full Git history. |
| **Dataset redistribution restrictions** | Excluded `twiggy_genie_v1/` from the public GitHub repo (no explicit redistribution license), preserved the local dataset untouched, updated README instructions, and updated `test_official_dataset_intact` to `pytest.skip` cleanly on fresh clones. |

---

## AI Usage Log

This section transparently documents how AI models and AI-assisted development tools are used in Twiggy Genie, and clearly separates probabilistic AI assistance from deterministic application logic.

### 1. Runtime AI Providers (Live Application)

All runtime providers share one canonical `LLMProvider` interface (`backend/app/llm/base.py`), the same MCP tools, and the same backend safety guardrails through `FallbackLLMRouter` (`backend/app/llm/router.py`):

| Priority | Provider | SDK / Integration | Default Model (`config.py`) | Runtime Role |
| --- | --- | --- | --- | --- |
| **1 (Primary)** | **Google Gemini** | `google-genai` (`2.2.0`) | `gemini-3.5-flash-lite` | Primary conversational reasoning, intent extraction, tool selection, and response generation |
| **2 (Secondary Fallback)** | **Groq** | `groq` (`0.37.1`) | `openai/gpt-oss-120b` | Automatic failover on Gemini rate limits (`429`), timeouts, network errors, or provider outages |
| **3 (Tertiary Fallback)** | **OpenRouter** | OpenAI-compatible REST/SSE (`httpx`) | `nvidia/nemotron-3.5-lightning:free` | Final fallback provider if both Gemini and Groq are unavailable |
| **Optional Local Mode** | **`DemoLLMProvider`** | Deterministic local adapter (`backend/app/llm/demo.py`) | Deterministic (non-LLM) | Keyless demonstration mode (`GENIE_MODE=demo`) executing real `/mcp` tools and DB checks without external LLM API calls |

Users can also connect their own Gemini, Groq, or OpenRouter key through **Genie AI Connect (BYOK)** using encrypted ephemeral in-memory storage (never persisted to PostgreSQL, `.env`, browser storage, or logs).

Telemetry logs record provider name, model ID, fallback reason, latency, token usage, and cost when known (`null` / `N/A` when pricing is unpinned) with credential redaction enabled (`backend/app/llm/telemetry.py`).

### 2. AI-Assisted Development Tools

- **Google Antigravity:** Used as the AI-assisted development environment for codebase exploration, incremental implementation, automated test execution, security/config auditing, documentation updates, and deployment verification.
- **ChatGPT:** Used for architectural brainstorming, requirements refinement, documentation structure, and review assistance during development.

All generated suggestions, configurations, and documentation edits were reviewed against the actual repository, official dataset specifications, and live runtime behavior before being accepted.

### 3. MCP Integration, Agent Orchestration & Human Verification

- **MCP integration:** Exposes Twiggy Genie's food commerce tools through the official Python MCP SDK (`mcp`) over authenticated stateless Streamable HTTP at `/mcp` (`8` mandatory tools + `3` optional cart tools). User identity is derived exclusively from the verified Bearer JWT — no tool accepts a client-provided `user_id`.
- **Single-orchestrator execution:** **Genie Autopilot** (`backend/app/agent/orchestrator.py`) opens one authenticated `/mcp` session per turn, enforces bounded tool execution (`MAX_TOOL_STEPS=6`, duplicate-call loop detection, `MAX_TURN_SECONDS=90`), and preserves full conversation history and tool results across provider fallbacks.
- **Human-in-the-loop verification:**
  - *At runtime:* The LLM can **never** directly execute `place_order` or `cancel_order`; both are intercepted into server-side `pending_approvals` requiring explicit user approval via the trusted UI/API. Orders above **₹2,000** require an additional explicit confirmation (`confirm_high_value=true`).
  - *During development:* Automated `pytest` suites, `scripts/eval_intents.py` (40/40 official live intents), `scripts/security_audit.py` (11/11 security controls), secret scanning, and explicit user review gates were required before committing, pushing, or deploying.

### 4. AI Assistance vs. Deterministic Application Logic

| Layer | Handled by LLM (Probabilistic) | Enforced by Application Code (Deterministic) |
| --- | --- | --- |
| **Understanding & UX** | Natural-language intent recognition, clarifying questions, phrasing explanations | Input schema validation (Pydantic), strict route/auth checks, SSE event framing |
| **Discovery & Ranking** | Choosing search filters and summarizing options | Exact SQL filtering, dataset ETA formula, untrusted `description` stripping, documented comparison & optimizer weights |
| **Safety & Guardrails** | Disclosing missing ingredient/cross-contact data in replies | **Genie Shield**: diet (`veg`, `nonveg`, `egg`, `jain_friendly`), normalized allergen exclusions, closed-restaurant blocking (`409`), explicit budget checks (`422`) |
| **Cart & Orders** | Suggesting swaps and calling `preview_order` when ready | Live DB prices, single-restaurant rule, cart-version binding, persistent `idempotency_records`, atomic order transactions, restart-safe status simulator |
| **Auth, Approval & Fallback** | Never involved in credential or approval verification | SHA-256 + bcrypt hashing, HS256 JWT validation, PostgreSQL RLS (`15` tables), Fernet-encrypted confirmations, `> ₹2,000` gate, `GuardrailRejectionError` (never switches providers to bypass safety) |

---

## Future Improvements

The items below are **planned or deferred enhancements** — they are **not** currently implemented:

- **Multimodal food recognition** *(Snap & Find Food)* — identify dishes from uploaded photos and match compatible menu items.
- **Voice-based food ordering** — speech-to-text input and spoken responses for hands-free ordering.
- **Regional language intelligence** — multilingual prompts and localized dish discovery across Indian languages.
- **Advanced group food ordering** — shared sessions and preference reconciliation across multiple diners.
- **Event and party planning** — multi-item bundle planning for larger gatherings and office orders.
- **Expanded personalization** — richer taste profiling (strictly opt-in and isolated from safety rules).
- **Real delivery service integrations** — live partner menus, verified allergen/cross-contact data, taxes, delivery fees, and payment gateways.
- **Enhanced analytics** — deeper conversion, fallback, and latency visualizations backed by persistent telemetry.
- **Production monitoring & distributed state** — Redis/Upstash-backed rate limiting and BYOK storage, structured alerts, and uptime checks.
- **Further agent capabilities** — autonomous customer support assistant and zero food waste recommendations (P3 roadmap).

---

## Screenshots

No genuine UI screenshots have been captured and committed yet. Place real captures of the running application inside [`screenshots/`](./screenshots/) using the filenames below (see [`screenshots/README.md`](./screenshots/README.md)). Decorative landing-page food photography exists separately at `frontend/public/images/hero-biryani.jpg` and `frontend/public/images/cta-feast.jpg`.

| Section | Placeholder / Expected File |
| --- | --- |
| **Homepage** | `screenshots/01-homepage.png` *(<!-- Add real screenshot: public landing page at / -->)* |
| **Login & Registration** | `screenshots/02-auth-login-signup.png` *(<!-- Add real screenshot: /login and /signup -->)* |
| **AI Chat Interface** | `screenshots/03-ai-chat-interface.png` *(<!-- Add real screenshot: Genie Autopilot chat in /app -->)* |
| **Genie Autopilot** | `screenshots/04-genie-autopilot-tool-flow.png` *(<!-- Add real screenshot: live tool execution steps -->)* |
| **Restaurant Discovery** | `screenshots/05-restaurant-discovery.png` *(<!-- Add real screenshot: Explore Food view -->)* |
| **Food Recommendations** | `screenshots/06-food-recommendations.png` *(<!-- Add real screenshot: menu modal & WhyRecommended -->)* |
| **Smart Cart** | `screenshots/07-smart-cart-budget-shield.png` *(<!-- Add real screenshot: Smart Cart, Budget Monitor & Genie Shield -->)* |
| **Agent Activity Dashboard** | `screenshots/08-agent-activity-dashboard.png` *(<!-- Add real screenshot: Activity panel & metrics -->)* |
| **Order Confirmation** | `screenshots/09-order-confirmation.png` *(<!-- Add real screenshot: approval modal & > INR 2,000 gate -->)* |
| **Order Tracking** | `screenshots/10-order-tracking.png` *(<!-- Add real screenshot: lifecycle timeline & cancellation -->)* |
| **Settings & API Key Config** | `screenshots/11-settings-genie-ai-connect.png` *(<!-- Add real screenshot: Genie AI Connect sidebar -->)* |

---

## Author Information

- **Author:** `peralamanaswi`
- **GitHub:** https://github.com/peralamanaswi
- **Project Repository:** https://github.com/peralamanaswi/twiggy-genie

---

## Project Structure

```text
twiggy-genie/
├── backend/
│   ├── alembic.ini                  # Alembic migration configuration
│   ├── requirements.txt             # Runtime Python dependencies (Vercel bundle)
│   ├── requirements-dev.txt         # Test-only dependencies (pytest, pytest-asyncio)
│   ├── migrations/
│   │   ├── env.py
│   │   └── versions/                # 0001..0004 (15 RLS-enabled PostgreSQL tables)
│   └── app/
│       ├── main.py                  # FastAPI entrypoint, /health, /health/db, /mcp mount
│       ├── config.py                # Env-based settings & Vercel URL auto-allowlisting
│       ├── security.py              # JWT creation/verification & bcrypt hashing
│       ├── errors.py                # Structured domain error classes
│       ├── agent/                   # Genie Autopilot orchestrator, SSE events, MCP client
│       ├── api/                     # auth, commerce, chat, approvals, ai_connect, intelligence
│       ├── db/                      # SQLAlchemy models, session (NullPool on Vercel), confirmations, idempotency, catalog_safety
│       ├── llm/                     # base, providers (Gemini/Groq/OpenRouter), router, demo, byok, idempotency, telemetry
│       ├── mcp/                     # Streamable HTTP MCP server (11 tools), auth middleware, telemetry
│       ├── schemas/                 # Pydantic request/response schemas
│       └── services/                # Shared auth, guardrails, catalog, cart, orders, approvals
│           └── intelligence/        # memory, optimizer, comparison, recovery, explain
├── frontend/
│   ├── index.html                   # App shell & Google Fonts
│   ├── package.json                 # React 18, Vite 6, TypeScript, framer-motion, lucide-react
│   ├── vite.config.ts               # Dev server & /api, /health proxy
│   ├── vercel.json                  # Standalone frontend SPA rewrite config
│   ├── public/
│   │   ├── favicon.svg
│   │   └── images/                  # hero-biryani.jpg, cta-feast.jpg
│   └── src/
│       ├── App.tsx                  # Authenticated app workspace & SSE handler
│       ├── api.ts                   # Relative API client
│       ├── router.ts                # Client router (/, /login, /signup, /app)
│       ├── types.ts                 # Shared TypeScript interfaces
│       ├── index.css                # Core app styles (light/dark themes)
│       └── components/              # Auth, Explore, SmartCart, Approvals, Orders, Memory, Optimizer, Comparison, Activity, Profile, GenieAIConnect, WhyRecommended, PoweredBy
│           └── landing/             # 11 modular landing-page components + landing.css
├── scripts/
│   ├── inspect_dataset.py           # Read-only dataset verifier
│   ├── seed_dataset.py              # Idempotent dataset importer to Supabase
│   ├── verify_mcp_client.py         # Real official MCP Python client smoke verifier
│   ├── eval_intents.py              # Live 40-intent evaluation runner
│   └── security_audit.py            # 11-control security audit runner
├── tests/                           # pytest suite (health, fallback, db, commerce, mcp, autopilot, byok, intelligence)
├── evaluation/                      # Verified Phase 7 evaluation & security audit JSON/CSV artifacts
├── screenshots/                     # Placeholder directory for genuine UI screenshots
├── twiggy_genie_v1/                 # Local-only official competition dataset (gitignored)
├── vercel.json                      # Single-project Vercel Services config (frontend + backend)
├── .vercelignore                    # Excludes secrets, venv, tests, scripts, dataset from uploads
├── .env.example                     # Safe environment variable placeholders
├── .gitignore                       # Excludes .env*, .vercel, .venv, node_modules, twiggy_genie_v1/
└── *.md                             # Requirements, roadmap, architecture, evaluation & security docs
```

### Additional Documentation

- [`PROJECT_REQUIREMENTS.md`](./PROJECT_REQUIREMENTS.md) — Official competition requirements, engineering decisions, and acceptance criteria.
- [`ADVANCED_FEATURES.md`](./ADVANCED_FEATURES.md) — Approved P0/P1 scope, deferred P2/P3 scope, and dataset limitations.
- [`DEVELOPMENT_ROADMAP.md`](./DEVELOPMENT_ROADMAP.md) — Nine-phase development roadmap and known limitations.
- [`ARCHITECTURE.md`](./ARCHITECTURE.md) — Detailed system architecture, schema, fallback router, and security design.
- [`EVALUATION_REPORT.md`](./EVALUATION_REPORT.md) — Phase 7 official 40/40 live AI intent evaluation report.
- [`SECURITY_REPORT.md`](./SECURITY_REPORT.md) — Phase 7 security audit report (11/11 controls enforced).

---

## License and Dataset Notice

### Project License

No `LICENSE` file is currently present in this repository. All rights remain reserved by the author unless and until an explicit open-source license is added.

### Official Competition Dataset (`twiggy_genie_v1/`)

The **India AI Open Round 2** dataset (`twiggy_genie_v1/`) is **excluded from this public GitHub repository** because explicit public redistribution permission has not been verified.

- **Local setup:** Obtain the authorized dataset through the official competition distribution channel and place the unmodified files inside `twiggy_genie_v1/` at the project root before running `scripts/inspect_dataset.py`, `scripts/seed_dataset.py`, or `scripts/eval_intents.py`.
- **Fresh clones without dataset:** `tests/test_health.py::test_official_dataset_intact` explicitly calls `pytest.skip(...)` when `twiggy_genie_v1/` is absent rather than reporting a false pass.
- **Database seeding note:** Existing Supabase deployments retain their seeded records independently of GitHub tracking.
