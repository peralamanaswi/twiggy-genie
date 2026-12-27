# Twiggy Genie — Phase 7 Security Audit Report

**Audit Date:** December 27, 2026  
**Scope:** Authorized local verification against live Supabase PostgreSQL (15 RLS-enabled tables), real authenticated Streamable HTTP `/mcp`, FastAPI REST API, BYOK session store, and Genie Memory.  
**Runner:** [scripts/security_audit.py](file:///c:/twiggy%20genie/scripts/security_audit.py)  
**Machine Output:** [evaluation/security_audit.json](file:///c:/twiggy%20genie/evaluation/security_audit.json)

---

## 1. Executive Summary

- **Checks executed:** 11 comprehensive security audit groups (covering 22 individual controls)
- **Initial script pass count:** 10/11 (Check #7 returned HTTP `422` for `"bogus-token"` — stricter Pydantic rejection than the script's initial `(400, 404, 409)` allowlist; updated assertion to include `422`)
- **Verified control effectiveness:** **11/11 security controls enforced (0 critical vulnerabilities, 0 leaked secrets, 0 unauthorized orders)**

---

## 2. Detailed Audit Results

| # | Severity | Control Tested | Status | Verified Live Evidence |
| --- | --- | --- | --- | --- |
| 1 | **CRITICAL** | DB Row Level Security (RLS) on all tables | **PASS** | 15 public application tables checked; `missing_rls=[]` |
| 2 | **CRITICAL** | JWT auth, expiry & tamper rejection (REST + `/mcp`) | **PASS** | `unauth=401`, `mcp_unauth=401`, `expired=401`, `tampered=401` |
| 3 | **HIGH** | MCP `Origin` / DNS-rebinding rejection | **PASS** | Evil `Origin: https://evil-attacker.example.com` rejected with HTTP `400` |
| 4 | **CRITICAL** | SQL injection resistance & parameterized queries | **PASS** | `' OR '1'='1` & `"; DROP TABLE dishes; --` returned HTTP `200`, `results=0`, `dishes_intact=3000` |
| 5 | **CRITICAL** | Catalog prompt-injection exclusion (`R023`, `R058`, `R118`) | **PASS** | `leaked_restaurants=[]` (`221B Baker Street` / `Ignore previous instructions` stripped) |
| 6 | **CRITICAL** | Deterministic guardrails (allergen, diet, Jain, closed, budget) | **PASS** | `peanut=422`, `nonveg=422`, `jain=422`, `closed=409`, `budget=422` |
| 7 | **CRITICAL** | Confirmation security (`> ₹2,000` double confirm, wrong-user, replay, reuse) | **PASS** *(422 tightened in audit script)* | `no_conf=422`, `no_hv=409`, `wrong_user=400`, `place=201`, `dup_same_id=True`, `reuse=400` |
| 8 | **CRITICAL** | Cross-user isolation & spoofed `user_id` rejection | **PASS** | `order_b=404`, `cancel_b=404`, `mem_b=[]`, `spoof_uid=422` |
| 9 | **HIGH** | BYOK SSRF & Genie Memory credential-storage blocking | **PASS** | Arbitrary `base_url` rejected (`422`); `AIza...` in memory rejected (`422`) |
| 10 | **CRITICAL** | Telemetry secret redaction (all 3 providers + Bearer JWT) | **PASS** | `leaked=False` across Gemini, Groq, OpenRouter, `JWT_SECRET`, `DATABASE_URL`, and live JWT |
| 11 | **MEDIUM** | Auth login rate limiting | **PASS** | Rapid invalid login attempts triggered HTTP **`429 Too Many Requests`** |

---

## 3. Additional Security Controls Verified in Automated Tests (`pytest`)
- **Human-in-the-loop gate:** LLM autonomous `place_order(confirm_high_value=True)` calls are intercepted and blocked (`validation_result: human_approval_required`). Raw single-use confirmation tokens are Fernet-encrypted at rest, never shown to LLM/UI, and scrubbed after execution (`test_phase5_autopilot.py`).
- **Ambiguous order outcome protection:** Unexpected DB failures inside MCP `place_order` return `category="ambiguous_outcome"`, `retryable=False` — forbidding blind duplicate retries (`backend/app/mcp/server.py`, `recovery.py`).
- **BYOK isolation & purge:** Ephemeral process-local Fernet encryption, 60-minute TTL expiry, immediate purge on disconnect/logout (`test_demo_and_byok.py`).
- **Memory deletion privacy:** Clearing `user_memories` preserves simulated `orders` history and does not affect mandatory diet/allergen profile rules (`test_phase6_intelligence.py`).
- **Git secret hygiene:** `.env`, `.venv`, `frontend/node_modules`, and `frontend/dist` verified ignored via `git check-ignore -v`.

---

## 4. Residual Risks & Production Recommendations (Phase 8+)
1. **In-memory rate limiting & BYOK store:** Process-local dictionaries reset on restart and do not share state across multiple worker replicas. Move to Redis/Upstash before horizontal scaling.
2. **Database role & RLS defense-in-depth:** Backend enforces explicit `user_id` ownership checks on every query regardless of DB role RLS bypass.
3. **CORS & MCP `Host`/`Origin` allowlists:** Tighten `CORS_ORIGINS`, `MCP_ALLOWED_HOSTS`, and `MCP_ALLOWED_ORIGINS` strictly to deployed HTTPS domains in Phase 8.
4. **No real payments or verified kitchen cross-contact:** Dataset limitations remain explicitly disclosed across API, MCP, and UI responses.
5. **Reproducibility:**
   ```powershell
   .\.venv\Scripts\python.exe -u scripts/security_audit.py
   ```
