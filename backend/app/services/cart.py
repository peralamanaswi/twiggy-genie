"""Reusable cart management service with strict backend guardrails.

Every mutation:
- Locks the user's cart row (`SELECT ... FOR UPDATE`) to prevent races.
- Verifies dish existence, open restaurant, single-restaurant cart, positive
  quantity, diet compatibility, allergen safety, and explicit budget.
- Uses authoritative integer INR prices from the `dishes` table.
- Increments `cart.version` so stale order confirmations are invalidated.
- Optionally executes through PostgreSQL `execute_idempotent` for safe retries.
"""

from __future__ import annotations

import uuid

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.idempotency import IdempotencyConflictError, execute_idempotent
from app.db.models import Cart, CartItem, Dish, Profile, Restaurant
from app.errors import ConflictError, GuardrailError, NotFoundError
from app.schemas.commerce import CartItemOut, CartOut
from app.services.guardrails import (
    calculate_delivery_eta,
    check_budget,
    check_dish_allowed_for_profile,
    check_restaurant_open,
)

FLAT_DELIVERY_FEE_INR = 0


async def _get_or_create_cart_for_update(session: AsyncSession, user_id: uuid.UUID) -> Cart:
    cart = (
        await session.execute(
            select(Cart).where(Cart.user_id == user_id).with_for_update()
        )
    ).scalar_one_or_none()
    if cart is None:
        cart = Cart(id=uuid.uuid4(), user_id=user_id, version=1)
        session.add(cart)
        await session.flush()
    return cart


async def _get_profile(session: AsyncSession, user_id: uuid.UUID) -> Profile:
    profile = (
        await session.execute(select(Profile).where(Profile.user_id == user_id))
    ).scalar_one_or_none()
    if profile is None:
        raise NotFoundError("User profile not found.")
    return profile


def _effective_budget(profile: Profile, budget_override_inr: int | None) -> tuple[int | None, str]:
    if budget_override_inr is not None:
        return budget_override_inr, "explicit"
    if profile.default_budget is not None:
        return profile.default_budget, "default"
    return None, "none"


async def _build_cart_out(
    session: AsyncSession,
    cart: Cart,
    profile: Profile,
) -> CartOut:
    rows = (
        await session.execute(
            select(CartItem, Dish)
            .join(Dish, Dish.id == CartItem.dish_id)
            .where(CartItem.cart_id == cart.id)
            .order_by(Dish.id.asc())
        )
    ).all()

    items_out: list[CartItemOut] = []
    subtotal = 0
    max_prep = 0
    for ci, dish in rows:
        line_total = dish.price * ci.quantity
        subtotal += line_total
        if dish.prep_minutes > max_prep:
            max_prep = dish.prep_minutes
        items_out.append(
            CartItemOut(
                dish_id=dish.id,
                dish_name=dish.name,
                veg_type=dish.veg_type,
                jain_friendly=dish.jain_friendly,
                allergens=list(dish.allergens or []),
                quantity=ci.quantity,
                unit_price_inr=dish.price,
                line_total_inr=line_total,
                prep_minutes=dish.prep_minutes,
            )
        )

    rest_name: str | None = None
    eta: int | None = None
    dist_km: float | None = None
    if cart.restaurant_id and items_out:
        rest = await session.get(Restaurant, cart.restaurant_id)
        if rest is not None:
            rest_name = rest.name
            eta, dist_km = calculate_delivery_eta(
                prep_minutes=max_prep,
                restaurant_lat=rest.lat,
                restaurant_lng=rest.lng,
                user_lat=profile.address_lat,
                user_lng=profile.address_lng,
                city=profile.city,
            )

    delivery_fee = FLAT_DELIVERY_FEE_INR if items_out else 0
    return CartOut(
        cart_id=cart.id,
        restaurant_id=cart.restaurant_id if items_out else None,
        restaurant_name=rest_name,
        version=cart.version,
        items=items_out,
        subtotal_inr=subtotal,
        delivery_fee_inr=delivery_fee,
        total_inr=subtotal + delivery_fee,
        estimated_eta_minutes=eta,
        distance_km=dist_km,
        budget_inr=profile.default_budget,
    )


async def view_cart(session: AsyncSession, user_id: uuid.UUID) -> CartOut:
    """Return the authenticated user's cart with authoritative prices and ETA."""
    profile = await _get_profile(session, user_id)
    cart = await _get_or_create_cart_for_update(session, user_id)
    await session.flush()
    out = await _build_cart_out(session, cart, profile)
    await session.commit()
    return out


async def _load_validated_dish(
    session: AsyncSession, dish_id: str, profile: Profile
) -> tuple[Dish, Restaurant]:
    row = (
        await session.execute(
            select(Dish, Restaurant)
            .join(Restaurant, Restaurant.id == Dish.restaurant_id)
            .where(Dish.id == dish_id)
        )
    ).first()
    if row is None:
        raise NotFoundError(f"Dish '{dish_id}' not found.")
    dish, rest = row
    check_restaurant_open(rest.id, rest.is_open)
    check_dish_allowed_for_profile(
        dish_id=dish.id,
        dish_name=dish.name,
        veg_type=dish.veg_type,
        jain_friendly=dish.jain_friendly,
        dish_allergens=list(dish.allergens or []),
        user_diet=profile.diet,
        user_allergens=list(profile.allergens or []),
    )
    return dish, rest


async def add_to_cart(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    dish_id: str,
    quantity: int = 1,
    budget_override_inr: int | None = None,
    idempotency_key: str | None = None,
) -> CartOut:
    """Add a dish (or increment quantity) with full guardrail and budget checks."""
    if quantity <= 0 or quantity > 50:
        raise GuardrailError("invalid_quantity", "Quantity must be between 1 and 50.")

    async def _do_add(s: AsyncSession) -> tuple[int, dict]:
        profile = await _get_profile(s, user_id)
        cart = await _get_or_create_cart_for_update(s, user_id)
        dish, rest = await _load_validated_dish(s, dish_id, profile)

        existing_items = list(
            (await s.execute(select(CartItem).where(CartItem.cart_id == cart.id))).scalars().all()
        )
        if existing_items and cart.restaurant_id and cart.restaurant_id != rest.id:
            raise ConflictError(
                f"Your cart already contains items from restaurant {cart.restaurant_id}. "
                "Clear your cart before adding dishes from a different restaurant.",
                code="multiple_restaurants",
            )

        existing_item = next((i for i in existing_items if i.dish_id == dish.id), None)
        new_qty = (existing_item.quantity + quantity) if existing_item else quantity
        if new_qty > 50:
            raise GuardrailError("invalid_quantity", "Maximum quantity per dish is 50.")

        # Compute authoritative subtotal across all items including the proposed change.
        projected_subtotal = 0
        for ci in existing_items:
            d_obj = await s.get(Dish, ci.dish_id)
            assert d_obj is not None
            if ci.dish_id == dish.id:
                continue
            projected_subtotal += d_obj.price * ci.quantity
        projected_subtotal += dish.price * new_qty

        budget_inr, budget_source = _effective_budget(profile, budget_override_inr)
        check_budget(
            total_inr=projected_subtotal + FLAT_DELIVERY_FEE_INR,
            budget_inr=budget_inr,
            budget_source=budget_source,
        )

        if existing_item is None:
            s.add(
                CartItem(
                    id=uuid.uuid4(),
                    cart_id=cart.id,
                    dish_id=dish.id,
                    quantity=new_qty,
                    unit_price_snapshot=dish.price,
                )
            )
        else:
            existing_item.quantity = new_qty
            existing_item.unit_price_snapshot = dish.price

        cart.restaurant_id = rest.id
        cart.version += 1
        await s.flush()
        result = await _build_cart_out(s, cart, profile)
        return 200, result.model_dump(mode="json")

    if idempotency_key:
        try:
            idem = await execute_idempotent(
                session,
                user_id=user_id,
                operation="add_to_cart",
                idempotency_key=idempotency_key,
                request_payload={
                    "dish_id": dish_id,
                    "quantity": quantity,
                    "budget_override_inr": budget_override_inr,
                },
                action=_do_add,
            )
            await session.commit()
            return CartOut.model_validate(idem.body)
        except IdempotencyConflictError as exc:
            await session.rollback()
            raise ConflictError(str(exc), code="idempotency_conflict") from exc
        except Exception:
            await session.rollback()
            raise

    _, body = await _do_add(session)
    await session.commit()
    return CartOut.model_validate(body)


async def update_cart_item(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    dish_id: str,
    quantity: int,
    budget_override_inr: int | None = None,
) -> CartOut:
    """Update the quantity of a dish in the user's cart with full revalidation."""
    if quantity <= 0 or quantity > 50:
        raise GuardrailError("invalid_quantity", "Quantity must be between 1 and 50.")

    profile = await _get_profile(session, user_id)
    cart = await _get_or_create_cart_for_update(session, user_id)
    item = (
        await session.execute(
            select(CartItem).where(CartItem.cart_id == cart.id, CartItem.dish_id == dish_id)
        )
    ).scalar_one_or_none()
    if item is None:
        raise NotFoundError(f"Dish '{dish_id}' is not in your cart.")

    dish, _ = await _load_validated_dish(session, dish_id, profile)
    all_items = list(
        (await session.execute(select(CartItem).where(CartItem.cart_id == cart.id))).scalars().all()
    )
    projected_subtotal = 0
    for ci in all_items:
        d_obj = await session.get(Dish, ci.dish_id)
        assert d_obj is not None
        qty = quantity if ci.dish_id == dish_id else ci.quantity
        projected_subtotal += d_obj.price * qty

    budget_inr, budget_source = _effective_budget(profile, budget_override_inr)
    check_budget(
        total_inr=projected_subtotal + FLAT_DELIVERY_FEE_INR,
        budget_inr=budget_inr,
        budget_source=budget_source,
    )

    item.quantity = quantity
    item.unit_price_snapshot = dish.price
    cart.version += 1
    await session.flush()
    out = await _build_cart_out(session, cart, profile)
    await session.commit()
    return out


async def remove_from_cart(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    dish_id: str,
) -> CartOut:
    """Remove a dish from the user's cart and bump cart version."""
    profile = await _get_profile(session, user_id)
    cart = await _get_or_create_cart_for_update(session, user_id)
    item = (
        await session.execute(
            select(CartItem).where(CartItem.cart_id == cart.id, CartItem.dish_id == dish_id)
        )
    ).scalar_one_or_none()
    if item is None:
        raise NotFoundError(f"Dish '{dish_id}' is not in your cart.")

    await session.delete(item)
    await session.flush()
    remaining = (
        await session.execute(select(CartItem.id).where(CartItem.cart_id == cart.id))
    ).first()
    if remaining is None:
        cart.restaurant_id = None
    cart.version += 1
    out = await _build_cart_out(session, cart, profile)
    await session.commit()
    return out


async def swap_cart_item(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    old_dish_id: str,
    new_dish_id: str,
    quantity: int | None = None,
    budget_override_inr: int | None = None,
) -> CartOut:
    """Atomically swap an existing cart dish for a validated replacement dish."""
    profile = await _get_profile(session, user_id)
    cart = await _get_or_create_cart_for_update(session, user_id)
    old_item = (
        await session.execute(
            select(CartItem).where(CartItem.cart_id == cart.id, CartItem.dish_id == old_dish_id)
        )
    ).scalar_one_or_none()
    if old_item is None:
        raise NotFoundError(f"Dish '{old_dish_id}' is not in your cart.")

    target_qty = quantity if quantity is not None else old_item.quantity
    if target_qty <= 0 or target_qty > 50:
        raise GuardrailError("invalid_quantity", "Quantity must be between 1 and 50.")

    new_dish, new_rest = await _load_validated_dish(session, new_dish_id, profile)
    all_items = list(
        (await session.execute(select(CartItem).where(CartItem.cart_id == cart.id))).scalars().all()
    )
    other_items = [ci for ci in all_items if ci.dish_id != old_dish_id]
    if other_items and cart.restaurant_id and cart.restaurant_id != new_rest.id:
        raise ConflictError(
            "Swapped dish must be from the same restaurant as the remaining items in your cart.",
            code="multiple_restaurants",
        )

    projected_subtotal = 0
    existing_new = None
    for ci in other_items:
        d_obj = await session.get(Dish, ci.dish_id)
        assert d_obj is not None
        if ci.dish_id == new_dish.id:
            existing_new = ci
            continue
        projected_subtotal += d_obj.price * ci.quantity
    final_qty = (existing_new.quantity + target_qty) if existing_new else target_qty
    if final_qty > 50:
        raise GuardrailError("invalid_quantity", "Maximum quantity per dish is 50.")
    projected_subtotal += new_dish.price * final_qty

    budget_inr, budget_source = _effective_budget(profile, budget_override_inr)
    check_budget(
        total_inr=projected_subtotal + FLAT_DELIVERY_FEE_INR,
        budget_inr=budget_inr,
        budget_source=budget_source,
    )

    await session.delete(old_item)
    if existing_new is not None:
        existing_new.quantity = final_qty
        existing_new.unit_price_snapshot = new_dish.price
    else:
        session.add(
            CartItem(
                id=uuid.uuid4(),
                cart_id=cart.id,
                dish_id=new_dish.id,
                quantity=final_qty,
                unit_price_snapshot=new_dish.price,
            )
        )
    cart.restaurant_id = new_rest.id
    cart.version += 1
    await session.flush()
    out = await _build_cart_out(session, cart, profile)
    await session.commit()
    return out


async def clear_cart(session: AsyncSession, *, user_id: uuid.UUID) -> CartOut:
    """Empty the user's cart and bump cart version."""
    profile = await _get_profile(session, user_id)
    cart = await _get_or_create_cart_for_update(session, user_id)
    await session.execute(delete(CartItem).where(CartItem.cart_id == cart.id))
    cart.restaurant_id = None
    cart.version += 1
    await session.flush()
    out = await _build_cart_out(session, cart, profile)
    await session.commit()
    return out
