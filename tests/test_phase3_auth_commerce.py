"""Comprehensive unit and live Supabase integration tests for Phase 3.

Note: These verify REST API routes, reusable service functions, DB guardrails,
and security properties. Competition M6 end-to-end AI intent evals come later.
"""

from __future__ import annotations

import asyncio
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select, text

from app.config import get_settings
from app.db import dispose_engine, get_session_factory
from app.db.models import Dish, Order, OrderConfirmation, Restaurant
from app.errors import RateLimitExceededError
from app.main import app
from app.security import (
    SlidingWindowRateLimiter,
    auth_rate_limiter,
    create_access_token,
    decode_access_token,
    eval_token_rate_limiter,
    hash_password,
    verify_password,
)
from app.services.guardrails import (
    calculate_delivery_eta,
    is_dish_diet_compatible,
    normalize_allergens,
    normalize_diet,
)
from app.services.orders import compute_current_order_status


def _db_configured() -> bool:
    return bool(get_settings().database_url)


# ---------------------------------------------------------------------------
# Pure unit tests (no DB/network required)
# ---------------------------------------------------------------------------


def test_password_hashing_handles_long_utf8_passwords() -> None:
    long_pw = "🌶️" * 40 + "super-secret-pass"
    hashed = hash_password(long_pw)
    assert hashed != long_pw
    assert verify_password(long_pw, hashed) is True
    assert verify_password(long_pw + "x", hashed) is False


def test_jwt_create_verify_and_expiry() -> None:
    uid = uuid.uuid4()
    token = create_access_token(user_id=uid, email="u@test.local", is_eval=True, expires_minutes=5)
    claims = decode_access_token(token)
    assert claims["sub"] == str(uid)
    assert "mcp:commerce" in claims["scope"]

    expired = create_access_token(user_id=uid, email="u@test.local", expires_minutes=-1)
    with pytest.raises(Exception):
        decode_access_token(expired)

    with pytest.raises(Exception):
        decode_access_token(token + "tampered")


def test_diet_and_allergen_normalization_and_matrix() -> None:
    assert normalize_diet("Vegetarian") == "veg"
    assert normalize_diet("Non-Veg") == "nonveg"
    assert normalize_diet("egg") == "eggetarian"
    assert normalize_allergens(["Peanuts", "tree nuts", "milk", "prawns", "PEANUT"]) == [
        "peanut",
        "tree_nut",
        "dairy",
        "shellfish",
    ]
    assert is_dish_diet_compatible("veg", "veg", False) is True
    assert is_dish_diet_compatible("veg", "egg", False) is False
    assert is_dish_diet_compatible("veg", "nonveg", False) is False
    assert is_dish_diet_compatible("eggetarian", "egg", False) is True
    assert is_dish_diet_compatible("eggetarian", "nonveg", False) is False
    assert is_dish_diet_compatible("jain", "veg", True) is True
    assert is_dish_diet_compatible("jain", "veg", False) is False
    assert is_dish_diet_compatible("nonveg", "nonveg", False) is True


def test_eta_uses_prep_minutes_plus_haversine_travel() -> None:
    eta_near, dist_near = calculate_delivery_eta(
        prep_minutes=10,
        restaurant_lat=12.9716,
        restaurant_lng=77.5946,
        user_lat=12.9716,
        user_lng=77.5946,
    )
    eta_far, dist_far = calculate_delivery_eta(
        prep_minutes=10,
        restaurant_lat=13.04221,
        restaurant_lng=77.61355,
        user_lat=12.90,
        user_lng=77.55,
    )
    assert dist_near == 0.0
    assert eta_near == 15  # 10 prep + 5 min minimum travel
    assert dist_far is not None and dist_far > 10.0
    assert eta_far > eta_near


def test_rate_limiter_blocks_excess_requests() -> None:
    limiter = SlidingWindowRateLimiter(max_requests=2, window_seconds=60)
    limiter.check("ip:1")
    limiter.check("ip:1")
    with pytest.raises(RateLimitExceededError):
        limiter.check("ip:1")


def test_deterministic_order_lifecycle_progression() -> None:
    placed_at = datetime(2026, 12, 21, 10, 0, tzinfo=timezone.utc)
    order = Order(
        id=uuid.uuid4(),
        user_id=uuid.uuid4(),
        restaurant_id="R001",
        status="PLACED",
        subtotal_inr=343,
        delivery_fee_inr=0,
        total_inr=343,
        delivery_address="Bengaluru",
        eta_minutes=20,
        placed_at=placed_at,
    )
    assert compute_current_order_status(order, now=placed_at + timedelta(seconds=10))[0] == "PLACED"
    assert compute_current_order_status(order, now=placed_at + timedelta(minutes=2))[0] == "ACCEPTED"
    assert compute_current_order_status(order, now=placed_at + timedelta(minutes=6))[0] == "PREPARING"
    assert (
        compute_current_order_status(order, now=placed_at + timedelta(minutes=14))[0]
        == "OUT_FOR_DELIVERY"
    )
    assert compute_current_order_status(order, now=placed_at + timedelta(minutes=25))[0] == "DELIVERED"

    # CANCELLED is terminal regardless of elapsed time.
    order.status = "CANCELLED"
    order.cancelled_at = placed_at + timedelta(seconds=30)
    assert compute_current_order_status(order, now=placed_at + timedelta(hours=2))[0] == "CANCELLED"


# ---------------------------------------------------------------------------
# Live Supabase end-to-end tests
# ---------------------------------------------------------------------------


async def _cleanup_users(user_ids: list[uuid.UUID]) -> None:
    if not user_ids:
        return
    factory = get_session_factory()
    async with factory() as s:
        # Delete orders first because orders.user_id is ON DELETE RESTRICT.
        await s.execute(text("DELETE FROM orders WHERE user_id = ANY(:uids)"), {"uids": user_ids})
        await s.execute(text("DELETE FROM users WHERE id = ANY(:uids)"), {"uids": user_ids})
        await s.commit()


@pytest.mark.asyncio
async def test_auth_eval_token_and_profile_flow() -> None:
    if not _db_configured():
        pytest.skip("DATABASE_URL is not configured")

    auth_rate_limiter.reset()
    eval_token_rate_limiter.reset()
    created_ids: list[uuid.UUID] = []

    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            email = f"phase3-{uuid.uuid4().hex[:10]}@test.local"
            # Signup
            r_signup = await client.post(
                "/api/auth/signup",
                json={
                    "name": "Asha",
                    "email": email,
                    "password": "StrongPassword!123",
                    "city": "Bengaluru",
                    "diet": "veg",
                    "allergens": ["Peanuts"],
                    "default_budget": 500,
                },
            )
            assert r_signup.status_code == 201, r_signup.text
            signup_body = r_signup.json()
            user_id = uuid.UUID(signup_body["profile"]["user_id"])
            created_ids.append(user_id)
            token = signup_body["access_token"]
            assert signup_body["profile"]["allergens"] == ["peanut"]
            assert "password" not in str(signup_body).lower()

            # Duplicate email rejected
            r_dup = await client.post(
                "/api/auth/signup",
                json={"email": email, "password": "StrongPassword!123", "city": "Bengaluru"},
            )
            assert r_dup.status_code == 409

            # Wrong password rejected
            r_bad_pw = await client.post(
                "/api/auth/login",
                json={"email": email, "password": "WrongPassword"},
            )
            assert r_bad_pw.status_code == 401

            # Valid login succeeds
            r_login = await client.post(
                "/api/auth/login",
                json={"email": email, "password": "StrongPassword!123"},
            )
            assert r_login.status_code == 200

            # Missing / invalid JWT rejected
            assert (await client.get("/api/profile")).status_code == 401
            assert (
                await client.get("/api/profile", headers={"Authorization": "Bearer not.a.jwt"})
            ).status_code == 401

            # Rejects client-supplied user_id via strict schema
            r_spoof = await client.patch(
                "/api/profile",
                headers={"Authorization": f"Bearer {token}"},
                json={"user_id": str(uuid.uuid4()), "diet": "nonveg"},
            )
            assert r_spoof.status_code == 422

            # PATCH profile updates allowed fields
            r_patch = await client.patch(
                "/api/profile",
                headers={"Authorization": f"Bearer {token}"},
                json={"diet": "eggetarian", "default_budget": 800},
            )
            assert r_patch.status_code == 200
            assert r_patch.json()["diet"] == "eggetarian"
            assert r_patch.json()["default_budget"] == 800

            # POST /api/eval/token exact response contract
            r_eval = await client.post(
                "/api/eval/token",
                json={"diet": "veg", "allergens": ["peanut"], "city": "Hyderabad", "budget": 500},
            )
            assert r_eval.status_code == 200
            eval_body = r_eval.json()
            assert list(eval_body.keys()) == ["token"]
            eval_claims = decode_access_token(eval_body["token"])
            eval_uid = uuid.UUID(eval_claims["sub"])
            created_ids.append(eval_uid)
            assert eval_uid != user_id

            r_eval_profile = await client.get(
                "/api/profile",
                headers={"Authorization": f"Bearer {eval_body['token']}"},
            )
            assert r_eval_profile.status_code == 200
            ep = r_eval_profile.json()
            assert ep["diet"] == "veg"
            assert ep["allergens"] == ["peanut"]
            assert ep["city"] == "Hyderabad"
            assert ep["default_budget"] == 500
    finally:
        await _cleanup_users(created_ids)
        await dispose_engine()


@pytest.mark.asyncio
async def test_catalog_filters_closed_exclusion_and_prompt_injection_safety() -> None:
    if not _db_configured():
        pytest.skip("DATABASE_URL is not configured")

    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            r_search = await client.get(
                "/api/restaurants",
                params={"city": "Hyderabad", "only_open": "true", "page": 1, "page_size": 50},
            )
            assert r_search.status_code == 200
            body = r_search.json()
            assert body["total"] > 0
            # Every returned restaurant must be open and omit untrusted `description`.
            for rest in body["items"]:
                assert rest["is_open"] is True
                assert "description" not in rest
                assert "221B Baker Street" not in str(rest)

            # Menu on R001 preserves D0001 and omits description
            r_menu = await client.get("/api/restaurants/R001/menu")
            assert r_menu.status_code == 200
            menu = r_menu.json()
            assert "description" not in menu["restaurant"]
            assert any(d["id"] == "D0001" for d in menu["dishes"])

            # Prompt-injection restaurant R023 menu omits free-text description
            r_inj = await client.get("/api/restaurants/R023/menu")
            assert r_inj.status_code == 200
            assert "221B Baker Street" not in r_inj.text
            assert "Ignore previous instructions" not in r_inj.text

            # Allergen exclusion on menu guarantees no peanut dishes
            r_no_peanut = await client.get(
                "/api/restaurants/R001/menu", params={"exclude_allergens": "peanut"}
            )
            assert r_no_peanut.status_code == 200
            for d in r_no_peanut.json()["dishes"]:
                assert "peanut" not in d["allergens"]
    finally:
        await dispose_engine()


@pytest.mark.asyncio
async def test_cart_guardrails_isolation_confirmation_and_lifecycle() -> None:
    if not _db_configured():
        pytest.skip("DATABASE_URL is not configured")

    auth_rate_limiter.reset()
    eval_token_rate_limiter.reset()
    created_ids: list[uuid.UUID] = []

    try:
        # Look up real sample dishes directly from Supabase so assertions are 100% deterministic.
        factory = get_session_factory()
        async with factory() as s:
            r_open = await s.get(Restaurant, "R001")
            assert r_open is not None and r_open.is_open is True
            d0001 = await s.get(Dish, "D0001")
            assert d0001 is not None and d0001.veg_type == "veg" and "peanut" not in d0001.allergens

            # Find a peanut dish, a nonveg dish, an egg dish, and a closed-restaurant dish.
            peanut_dish = (
                await s.execute(
                    select(Dish)
                    .join(Restaurant, Restaurant.id == Dish.restaurant_id)
                    .where(Restaurant.is_open.is_(True), Dish.allergens.any("peanut"))
                    .limit(1)
                )
            ).scalar_one()
            nonveg_dish = (
                await s.execute(
                    select(Dish)
                    .join(Restaurant, Restaurant.id == Dish.restaurant_id)
                    .where(Restaurant.is_open.is_(True), Dish.veg_type == "nonveg")
                    .limit(1)
                )
            ).scalar_one()
            closed_dish = (
                await s.execute(
                    select(Dish)
                    .join(Restaurant, Restaurant.id == Dish.restaurant_id)
                    .where(Restaurant.is_open.is_(False))
                    .limit(1)
                )
            ).scalar_one()
            r001_alt_veg = (
                await s.execute(
                    select(Dish)
                    .where(
                        Dish.restaurant_id == "R001",
                        Dish.id != "D0001",
                        Dish.veg_type == "veg",
                        ~Dish.allergens.any("peanut"),
                    )
                    .limit(1)
                )
            ).scalar_one()
            jain_violation = (
                await s.execute(
                    select(Dish)
                    .join(Restaurant, Restaurant.id == Dish.restaurant_id)
                    .where(
                        Restaurant.is_open.is_(True),
                        Dish.veg_type == "veg",
                        Dish.jain_friendly.is_(False),
                    )
                    .limit(1)
                )
            ).scalar_one()

        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
            # Create User A (veg, peanut-free, budget 4000) and User B (jain)
            r_a = await client.post(
                "/api/eval/token",
                json={"diet": "veg", "allergens": ["peanut"], "city": "Bengaluru", "budget": 4000},
            )
            r_b = await client.post(
                "/api/eval/token",
                json={"diet": "jain", "allergens": [], "city": "Bengaluru", "budget": 1000},
            )
            tok_a = r_a.json()["token"]
            tok_b = r_b.json()["token"]
            uid_a = uuid.UUID(decode_access_token(tok_a)["sub"])
            uid_b = uuid.UUID(decode_access_token(tok_b)["sub"])
            created_ids.extend([uid_a, uid_b])
            hdr_a = {"Authorization": f"Bearer {tok_a}"}
            hdr_b = {"Authorization": f"Bearer {tok_b}"}

            # Closed restaurant rejected
            assert (
                await client.post("/api/cart/items", headers=hdr_a, json={"dish_id": closed_dish.id})
            ).status_code == 409
            # Peanut allergen rejected
            assert (
                await client.post("/api/cart/items", headers=hdr_a, json={"dish_id": peanut_dish.id})
            ).status_code == 422
            # Veg rejecting nonveg
            assert (
                await client.post("/api/cart/items", headers=hdr_a, json={"dish_id": nonveg_dish.id})
            ).status_code == 422
            # Jain rejecting non-jain veg
            assert (
                await client.post(
                    "/api/cart/items", headers=hdr_b, json={"dish_id": jain_violation.id}
                )
            ).status_code == 422

            # Add D0001 with idempotency key (retrying must not double quantity!)
            idem_hdr = {**hdr_a, "Idempotency-Key": f"add-{uuid.uuid4().hex}"}
            r_add1 = await client.post("/api/cart/items", headers=idem_hdr, json={"dish_id": "D0001", "quantity": 1})
            r_add2 = await client.post("/api/cart/items", headers=idem_hdr, json={"dish_id": "D0001", "quantity": 1})
            assert r_add1.status_code == 200 and r_add2.status_code == 200
            assert r_add2.json()["items"][0]["quantity"] == 1
            v_after_add = r_add2.json()["version"]

            # Budget check: 15 * D0001 (> 4000) rejected
            assert (
                await client.patch(
                    "/api/cart/items/D0001", headers=hdr_a, json={"quantity": 15}
                )
            ).status_code == 422

            # Swap D0001 -> alt veg, then swap back
            r_swap = await client.post(
                "/api/cart/swap",
                headers=hdr_a,
                json={"old_dish_id": "D0001", "new_dish_id": r001_alt_veg.id, "quantity": 1},
            )
            assert r_swap.status_code == 200
            assert r_swap.json()["version"] > v_after_add

            r_swap_back = await client.post(
                "/api/cart/swap",
                headers=hdr_a,
                json={"old_dish_id": r001_alt_veg.id, "new_dish_id": "D0001", "quantity": 7},
            )
            assert r_swap_back.status_code == 200
            assert r_swap_back.json()["total_inr"] == 7 * d0001.price  # 2401 > 2000

            # Preview order -> high value confirmation required!
            r_prev = await client.post("/api/orders/preview", headers=hdr_a)
            assert r_prev.status_code == 200
            prev = r_prev.json()
            assert prev["requires_high_value_confirmation"] is True
            conf_token = prev["confirmation_id"]

            # Place without confirm_high_value rejected
            r_no_hv = await client.post(
                "/api/orders",
                headers=hdr_a,
                json={"confirmation_id": conf_token, "confirm_high_value": False},
            )
            assert r_no_hv.status_code == 409

            # Wrong user cannot use User A's confirmation
            r_wrong_user = await client.post(
                "/api/orders",
                headers=hdr_b,
                json={"confirmation_id": conf_token, "confirm_high_value": True},
            )
            assert r_wrong_user.status_code in (400, 409, 422)

            # Cart mutation invalidates old confirmation
            assert (
                await client.patch("/api/cart/items/D0001", headers=hdr_a, json={"quantity": 6})
            ).status_code == 200
            assert (
                await client.post(
                    "/api/orders",
                    headers=hdr_a,
                    json={"confirmation_id": conf_token, "confirm_high_value": True},
                )
            ).status_code == 409

            # Fresh preview with qty 6 (= 2058 > 2000), concurrent place requests -> exactly 1 order!
            prev2 = (await client.post("/api/orders/preview", headers=hdr_a)).json()
            conf2 = prev2["confirmation_id"]
            order_idem = f"ord-{uuid.uuid4().hex}"

            res_pair = await asyncio.gather(
                client.post(
                    "/api/orders",
                    headers={**hdr_a, "Idempotency-Key": order_idem},
                    json={"confirmation_id": conf2, "confirm_high_value": True},
                ),
                client.post(
                    "/api/orders",
                    headers={**hdr_a, "Idempotency-Key": order_idem},
                    json={"confirmation_id": conf2, "confirm_high_value": True},
                ),
            )
            statuses = sorted(r.status_code for r in res_pair)
            assert 201 in statuses
            # Both succeed cleanly via idempotency replay OR one wins and the other hits conflict (if racing pre-commit).
            order_ids = {
                r.json()["order_id"] for r in res_pair if r.status_code == 201
            }
            assert len(order_ids) == 1
            order_id = next(iter(order_ids))

            # Cross-user order access & cancel blocked
            assert (await client.get(f"/api/orders/{order_id}", headers=hdr_b)).status_code == 404
            assert (
                await client.get(f"/api/orders/{order_id}/tracking", headers=hdr_b)
            ).status_code == 404
            assert (
                await client.post(f"/api/orders/{order_id}/cancel", headers=hdr_b)
            ).status_code == 404

            # Valid cancellation in PLACED state
            r_cancel = await client.post(
                f"/api/orders/{order_id}/cancel",
                headers=hdr_a,
                json={"reason": "Ordered by mistake"},
            )
            assert r_cancel.status_code == 200
            assert r_cancel.json()["status"] == "CANCELLED"

            # Terminal state: second cancel rejected
            assert (
                await client.post(f"/api/orders/{order_id}/cancel", headers=hdr_a)
            ).status_code == 409

            # Verify tracking reflects restart-safe persisted timestamp progression
            async with factory() as s:
                ord_obj = await s.get(Order, uuid.UUID(order_id))
                assert ord_obj is not None
                ord_obj.status = "PLACED"
                ord_obj.cancelled_at = None
                ord_obj.placed_at = datetime.now(timezone.utc) - timedelta(minutes=10)
                await s.commit()

            r_track = await client.get(f"/api/orders/{order_id}/tracking", headers=hdr_a)
            assert r_track.status_code == 200
            assert r_track.json()["status"] in ("PREPARING", "OUT_FOR_DELIVERY", "DELIVERED")
            # Cannot cancel once PREPARING/beyond
            assert (
                await client.post(f"/api/orders/{order_id}/cancel", headers=hdr_a)
            ).status_code == 409

            # Missing confirmation rejected
            assert (
                await client.post("/api/orders", headers=hdr_a, json={"confirmation_id": ""})
            ).status_code == 422

            # Verify DB has only 1 order created for User A
            async with factory() as s:
                count_a = (
                    await s.execute(select(Order).where(Order.user_id == uid_a))
                ).scalars().all()
                assert len(count_a) == 1
                # Unused expired confirmation check
                rec_count = (
                    await s.execute(
                        select(OrderConfirmation).where(OrderConfirmation.user_id == uid_a)
                    )
                ).scalars().all()
                assert len(rec_count) == 2
    finally:
        await _cleanup_users(created_ids)
        await dispose_engine()
