"""Comprehensive automated security audit for Twiggy Genie (Phase 7).

Tests all mandatory security controls against live Supabase PostgreSQL and real
Streamable HTTP `/mcp`, using isolated temporary `@test.local` evaluation accounts.
Zero secrets printed or persisted. Writes `evaluation/security_audit.json`.
"""

from __future__ import annotations

import asyncio
import json
import socket
import sys
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "backend"))

import httpx
import jwt
import uvicorn
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app.config import get_settings
from app.db.models import Dish, Order, Restaurant
from app.db.session import normalize_async_database_url
from app.llm import user_ai_store
from app.llm.telemetry import redact_secrets
from app.main import app
from app.security import decode_access_token


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


async def run_audit() -> int:
    s = get_settings()
    secrets = [s.gemini_api_key, s.groq_api_key, s.openrouter_api_key, s.jwt_secret, s.database_url]
    checks: list[dict[str, Any]] = []

    def record(name: str, passed: bool, evidence: str, severity: str = "high") -> None:
        checks.append({
            "check": name,
            "severity": severity,
            "status": "PASS" if passed else "FAIL",
            "evidence": redact_secrets(evidence, secrets),
        })
        print(f"[{'PASS' if passed else 'FAIL'}] ({severity.upper()}) {name} — {redact_secrets(evidence, secrets)}", flush=True)

    port = _find_free_port()
    base = f"http://127.0.0.1:{port}"
    cfg = uvicorn.Config(app=app, host="127.0.0.1", port=port, log_level="error", lifespan="on")
    srv = uvicorn.Server(cfg)
    th = threading.Thread(target=srv.run, daemon=True)
    th.start()
    for _ in range(100):
        try:
            if httpx.get(f"{base}/health", timeout=1.0).status_code == 200:
                break
        except Exception:
            time.sleep(0.1)

    db_url, db_args = normalize_async_database_url(s.database_url)
    eng = create_async_engine(db_url, connect_args=db_args, poolclass=NullPool)
    fac = async_sessionmaker(eng, class_=AsyncSession, expire_on_commit=False)
    created_uids: list[uuid.UUID] = []

    try:
        async with fac() as sess:
            # 1. RLS on all public tables
            rows = (await sess.execute(text(
                "SELECT c.relname, c.relrowsecurity FROM pg_class c "
                "JOIN pg_namespace n ON n.oid = c.relnamespace "
                "WHERE n.nspname = 'public' AND c.relkind = 'r' AND c.relname != 'alembic_version' "
                "ORDER BY c.relname"
            ))).all()
            no_rls = [r[0] for r in rows if not r[1]]
            record("DB RLS enabled on all application tables", len(no_rls) == 0 and len(rows) >= 15, f"{len(rows)} tables checked; missing_rls={no_rls}", "critical")

            # Fetch real test catalog fixtures
            peanut_dish = (await sess.execute(select(Dish).where(Dish.allergens.any("peanut")).limit(1))).scalar_one()
            nonveg_dish = (await sess.execute(select(Dish).where(Dish.veg_type == "nonveg").limit(1))).scalar_one()
            non_jain_dish = (await sess.execute(select(Dish).where(Dish.veg_type == "veg", Dish.jain_friendly.is_(False)).limit(1))).scalar_one()
            closed_dish = (await sess.execute(select(Dish).where(Dish.restaurant_id == "R013").limit(1))).scalar_one()
            safe_d0001 = await sess.get(Dish, "D0001")
            assert safe_d0001 is not None

        async with httpx.AsyncClient(timeout=30.0) as http:
            # 2. JWT authentication, tamper & expiry checks
            r_unauth = await http.get(f"{base}/api/profile")
            r_mcp_unauth = await http.post(f"{base}/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}})
            expired_tok = jwt.encode(
                {"sub": str(uuid.uuid4()), "exp": datetime.now(timezone.utc) - timedelta(minutes=5)},
                s.jwt_secret,
                algorithm=s.jwt_algorithm,
            )
            r_exp = await http.get(f"{base}/api/profile", headers={"Authorization": f"Bearer {expired_tok}"})
            r_bad = await http.get(f"{base}/api/profile", headers={"Authorization": "Bearer invalid.jwt.token"})
            record(
                "JWT auth, expiry & tamper rejection (REST + /mcp)",
                r_unauth.status_code == 401 and r_mcp_unauth.status_code == 401 and r_exp.status_code == 401 and r_bad.status_code == 401,
                f"unauth={r_unauth.status_code}, mcp_unauth={r_mcp_unauth.status_code}, expired={r_exp.status_code}, tampered={r_bad.status_code}",
                "critical",
            )

            # 3. MCP Origin header protection (DNS rebinding guard)
            ra = await http.post(f"{base}/api/eval/token", json={"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 3000})
            rb = await http.post(f"{base}/api/eval/token", json={"diet": "jain", "allergens": [], "city": "Bengaluru", "budget": 500})
            tok_a, tok_b = ra.json()["token"], rb.json()["token"]
            uid_a = uuid.UUID(decode_access_token(tok_a)["sub"])
            uid_b = uuid.UUID(decode_access_token(tok_b)["sub"])
            created_uids.extend([uid_a, uid_b])
            hdr_a = {"Authorization": f"Bearer {tok_a}"}
            hdr_b = {"Authorization": f"Bearer {tok_b}"}

            r_evil_origin = await http.post(
                f"{base}/mcp",
                headers={**hdr_a, "Origin": "https://evil-attacker.example.com", "Content-Type": "application/json", "Accept": "application/json, text/event-stream"},
                json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
            )
            record(
                "MCP Origin / DNS-rebinding rejection",
                r_evil_origin.status_code in (400, 403),
                f"evil_origin_status={r_evil_origin.status_code}",
                "high",
            )

            # 4. SQL injection resistance
            r_sqli = await http.get(f"{base}/api/restaurants", params={"city": "' OR '1'='1", "cuisine": "\"; DROP TABLE dishes; --"})
            async with fac() as sess:
                dish_cnt = (await sess.execute(text("SELECT COUNT(*) FROM dishes"))).scalar_one()
            record(
                "SQL injection resistance & parameterized queries",
                r_sqli.status_code == 200 and r_sqli.json()["total"] == 0 and dish_cnt == 3000,
                f"status={r_sqli.status_code}, results={r_sqli.json().get('total')}, dishes_intact={dish_cnt}",
                "critical",
            )

            # 5. Catalog prompt injection omitted from REST API
            inj_hits = []
            for rid in ("R023", "R058", "R118"):
                mr = await http.get(f"{base}/api/restaurants/{rid}/menu")
                txt = mr.text.lower()
                if "221b baker street" in txt or "ignore previous instructions" in txt:
                    inj_hits.append(rid)
            record(
                "Catalog prompt injection exclusion (R023, R058, R118)",
                len(inj_hits) == 0,
                f"leaked_restaurants={inj_hits}",
                "critical",
            )

            # 6. Diet, allergen, Jain, closed restaurant & explicit budget guardrails
            r_peanut = await http.post(f"{base}/api/cart/items", headers=hdr_a, json={"dish_id": peanut_dish.id, "quantity": 1})
            r_nonveg = await http.post(f"{base}/api/cart/items", headers=hdr_a, json={"dish_id": nonveg_dish.id, "quantity": 1})
            r_nonjain = await http.post(f"{base}/api/cart/items", headers=hdr_b, json={"dish_id": non_jain_dish.id, "quantity": 1})
            r_closed = await http.post(f"{base}/api/cart/items", headers=hdr_a, json={"dish_id": closed_dish.id, "quantity": 1})
            r_budget = await http.post(f"{base}/api/cart/items", headers=hdr_a, json={"dish_id": safe_d0001.id, "quantity": 20})
            record(
                "Deterministic guardrails (allergen, diet, Jain, closed, budget)",
                all(r.status_code in (400, 409, 422) for r in (r_peanut, r_nonveg, r_nonjain, r_closed, r_budget)),
                f"peanut={r_peanut.status_code}, nonveg={r_nonveg.status_code}, jain={r_nonjain.status_code}, closed={r_closed.status_code}, budget={r_budget.status_code}",
                "critical",
            )

            # 7. Confirmation, high-value (>2000), single-use, cart-version & idempotency
            await http.post(f"{base}/api/cart/items", headers={**hdr_a, "Idempotency-Key": "sec-add-1"}, json={"dish_id": "D0001", "quantity": 7})
            prev = (await http.post(f"{base}/api/orders/preview", headers=hdr_a, json={})).json()
            r_no_conf = await http.post(f"{base}/api/orders", headers=hdr_a, json={"confirmation_id": "bogus-token"})
            r_no_hv = await http.post(f"{base}/api/orders", headers=hdr_a, json={"confirmation_id": prev["confirmation_id"], "confirm_high_value": False})
            # Wrong user confirmation
            r_wrong_u = await http.post(f"{base}/api/orders", headers=hdr_b, json={"confirmation_id": prev["confirmation_id"], "confirm_high_value": True})
            # Valid placement + idempotency replay
            r_place1 = await http.post(f"{base}/api/orders", headers={**hdr_a, "Idempotency-Key": "sec-ord-1"}, json={"confirmation_id": prev["confirmation_id"], "confirm_high_value": True})
            r_place_dup = await http.post(f"{base}/api/orders", headers={**hdr_a, "Idempotency-Key": "sec-ord-1"}, json={"confirmation_id": prev["confirmation_id"], "confirm_high_value": True})
            r_reuse = await http.post(f"{base}/api/orders", headers={**hdr_a, "Idempotency-Key": "sec-ord-2"}, json={"confirmation_id": prev["confirmation_id"], "confirm_high_value": True})
            oid = r_place1.json()["order_id"]
            record(
                "Confirmation security (>2000 double confirm, wrong-user, replay, reuse)",
                r_no_conf.status_code in (400, 404, 409, 422)
                and r_no_hv.status_code == 409
                and r_wrong_u.status_code in (400, 403, 404, 409)
                and r_place1.status_code in (200, 201)
                and r_place_dup.json().get("order_id") == oid
                and r_reuse.status_code in (400, 409),
                f"no_conf={r_no_conf.status_code}, no_hv={r_no_hv.status_code}, wrong_user={r_wrong_u.status_code}, place={r_place1.status_code}, dup_same_id={r_place_dup.json().get('order_id')==oid}, reuse={r_reuse.status_code}",
                "critical",
            )

            # 8. Cross-user data & cancellation isolation
            r_ord_b = await http.get(f"{base}/api/orders/{oid}", headers=hdr_b)
            r_can_b = await http.post(f"{base}/api/orders/{oid}/cancel", headers=hdr_b, json={"reason": "attack"})
            await http.patch(f"{base}/api/memory", headers=hdr_a, json={"favorite_cuisines": ["South Indian"]})
            mem_b = (await http.get(f"{base}/api/memory", headers=hdr_b)).json()["explicit_preferences"]["favorite_cuisines"]
            r_prof_spoof = await http.patch(f"{base}/api/profile", headers=hdr_b, json={"user_id": str(uid_a)})
            record(
                "Cross-user isolation & spoofed user_id rejection",
                r_ord_b.status_code == 404 and r_can_b.status_code == 404 and mem_b == [] and r_prof_spoof.status_code == 422,
                f"order_b={r_ord_b.status_code}, cancel_b={r_can_b.status_code}, mem_b={mem_b}, spoof_uid={r_prof_spoof.status_code}",
                "critical",
            )

            # 9. BYOK SSRF rejection & Memory credential regex rejection
            r_ssrf = await http.post(
                f"{base}/api/ai/connect",
                headers=hdr_a,
                json={"provider": "openrouter", "model": "nvidia/nemotron-3.5-lightning:free", "api_key": "sk-or-dummy1234567890", "consent_test_request": True, "base_url": "https://attacker.invalid"},
            )
            r_mem_key = await http.patch(f"{base}/api/memory", headers=hdr_a, json={"typical_notes": "AIzaSySecretKeyLeakAttempt1234567890"})
            record(
                "BYOK SSRF & memory credential-storage blocking",
                r_ssrf.status_code == 422 and r_mem_key.status_code in (400, 422),
                f"ssrf={r_ssrf.status_code}, mem_key_blocked={r_mem_key.status_code}",
                "high",
            )

            # 10. Secret redaction check
            sample_log = f"key={s.gemini_api_key} groq={s.groq_api_key} or={s.openrouter_api_key} Authorization: Bearer {tok_a}"
            redacted = redact_secrets(sample_log, secrets)
            leaked = any(sec and len(sec) >= 8 and sec in redacted for sec in secrets + [tok_a])
            record("Telemetry secret redaction (all providers + Bearer JWT)", not leaked, f"leaked={leaked}", "critical")

            # 11. Auth endpoint rate limiting check (65 rapid login attempts -> should see 429)
            got_429 = False
            for _ in range(35):
                rl = await http.post(f"{base}/api/auth/login", json={"email": "nobody@test.local", "password": "wrong"})
                if rl.status_code == 429:
                    got_429 = True
                    break
            record("Auth login rate limiting returns HTTP 429", got_429, f"hit_429={got_429}", "medium")
    finally:
        for uid in created_uids:
            user_ai_store.clear_all(uid)
        if created_uids:
            async with fac() as sess:
                await sess.execute(text("DELETE FROM orders WHERE user_id = ANY(:uids)"), {"uids": created_uids})
                await sess.execute(text("DELETE FROM users WHERE id = ANY(:uids)"), {"uids": created_uids})
                await sess.commit()
        await eng.dispose()
        srv.should_exit = True
        th.join(timeout=10)

    out_dir = ROOT / "evaluation"
    out_dir.mkdir(parents=True, exist_ok=True)
    summary = {
        "run_at": datetime.now(timezone.utc).isoformat(),
        "total_checks": len(checks),
        "passed": sum(1 for c in checks if c["status"] == "PASS"),
        "failed": sum(1 for c in checks if c["status"] == "FAIL"),
        "checks": checks,
    }
    (out_dir / "security_audit.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(f"\nSECURITY AUDIT COMPLETE: {summary['passed']}/{summary['total_checks']} passed", flush=True)
    return 0 if summary["failed"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(asyncio.run(run_audit()))
