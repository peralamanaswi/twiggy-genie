"""Order preview, atomic confirmation/placement, lifecycle simulator, and cancellation.

Lifecycle progression (deterministic from persisted `placed_at` + `eta_minutes`):
    PLACED -> ACCEPTED -> PREPARING -> OUT_FOR_DELIVERY -> DELIVERED
    CANCELLED is a terminal state allowed only from PLACED or ACCEPTED.

Because status is derived from persisted timestamps in PostgreSQL, tracking
continues identically even after backend restarts.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.confirmations import (
    ConfirmationError,
    consume_order_confirmation,
    create_order_confirmation,
)
from app.db.idempotency import IdempotencyConflictError, execute_idempotent
from app.db.models import Cart, CartItem, Dish, Order, OrderItem, Profile, Restaurant
from app.errors import ConflictError, GuardrailError, NotFoundError
from app.schemas.commerce import (
    CartItemOut,
    OrderItemOut,
    OrderOut,
    OrderPreviewResponse,
    OrderTrackingResponse,
)
from app.services.cart import FLAT_DELIVERY_FEE_INR
from app.services.guardrails import (
    calculate_delivery_eta,
    check_budget,
    check_dish_allowed_for_profile,
    check_restaurant_open,
)

CANCELLABLE_STATUSES: frozenset[str] = frozenset({"PLACED", "ACCEPTED"})
TERMINAL_STATUSES: frozenset[str] = frozenset({"DELIVERED", "CANCELLED"})


def _compute_lifecycle_milestones(placed_at: datetime, eta_minutes: int) -> list[tuple[str, datetime]]:
    """Deterministic timestamp schedule for simulated order progress."""
    eta = max(10, int(eta_minutes))
    accepted_at = placed_at + timedelta(seconds=60)
    preparing_at = placed_at + timedelta(minutes=max(2, round(eta * 0.25)))
    out_at = placed_at + timedelta(minutes=max(4, round(eta * 0.65)))
    delivered_at = placed_at + timedelta(minutes=eta)
    return [
        ("PLACED", placed_at),
        ("ACCEPTED", accepted_at),
        ("PREPARING", preparing_at),
        ("OUT_FOR_DELIVERY", out_at),
        ("DELIVERED", delivered_at),
    ]


def compute_current_order_status(
    order: Order,
    *,
    now: datetime | None = None,
) -> tuple[str, list[dict]]:
    """Derive current status & timeline deterministically from persisted timestamps."""
    now = now or datetime.now(timezone.utc)
    placed_at = order.placed_at
    if placed_at.tzinfo is None:
        placed_at = placed_at.replace(tzinfo=timezone.utc)

    milestones = _compute_lifecycle_milestones(placed_at, order.eta_minutes)

    if order.status == "CANCELLED":
        timeline = [
            {
                "status": "PLACED",
                "at": placed_at.isoformat(),
                "reached": True,
            },
            {
                "status": "CANCELLED",
                "at": (order.cancelled_at or now).isoformat(),
                "reached": True,
            },
        ]
        return "CANCELLED", timeline

    current_status = "PLACED"
    timeline = []
    for stage, ts in milestones:
        reached = now >= ts
        if reached:
            current_status = stage
        timeline.append({"status": stage, "at": ts.isoformat(), "reached": reached})
    return current_status, timeline


async def _validate_cart_snapshot(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    budget_override_inr: int | None = None,
    lock_cart: bool = False,
) -> tuple[Profile, Cart, Restaurant, list[CartItemOut], int, int, int, int]:
    profile = (
        await session.execute(select(Profile).where(Profile.user_id == user_id))
    ).scalar_one_or_none()
    if profile is None:
        raise NotFoundError("User profile not found.")

    cart_stmt = select(Cart).where(Cart.user_id == user_id)
    if lock_cart:
        cart_stmt = cart_stmt.with_for_update()
    cart = (await session.execute(cart_stmt)).scalar_one_or_none()
    if cart is None or not cart.restaurant_id:
        raise GuardrailError("empty_cart", "Your cart is empty.", status_code=400)

    rows = (
        await session.execute(
            select(CartItem, Dish)
            .join(Dish, Dish.id == CartItem.dish_id)
            .where(CartItem.cart_id == cart.id)
            .order_by(Dish.id.asc())
        )
    ).all()
    if not rows:
        raise GuardrailError("empty_cart", "Your cart is empty.", status_code=400)

    rest = await session.get(Restaurant, cart.restaurant_id)
    if rest is None:
        raise NotFoundError(f"Restaurant '{cart.restaurant_id}' not found.")
    check_restaurant_open(rest.id, rest.is_open)

    items_out: list[CartItemOut] = []
    subtotal = 0
    max_prep = 0
    for ci, dish in rows:
        check_dish_allowed_for_profile(
            dish_id=dish.id,
            dish_name=dish.name,
            veg_type=dish.veg_type,
            jain_friendly=dish.jain_friendly,
            dish_allergens=list(dish.allergens or []),
            user_diet=profile.diet,
            user_allergens=list(profile.allergens or []),
        )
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

    delivery_fee = FLAT_DELIVERY_FEE_INR
    total_inr = subtotal + delivery_fee
    if budget_override_inr is not None:
        check_budget(total_inr=total_inr, budget_inr=budget_override_inr, budget_source="explicit")
    elif profile.default_budget is not None:
        check_budget(total_inr=total_inr, budget_inr=profile.default_budget, budget_source="default")

    eta, _ = calculate_delivery_eta(
        prep_minutes=max_prep,
        restaurant_lat=rest.lat,
        restaurant_lng=rest.lng,
        user_lat=profile.address_lat,
        user_lng=profile.address_lng,
        city=profile.city,
    )
    return profile, cart, rest, items_out, subtotal, delivery_fee, total_inr, eta


async def preview_order(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    delivery_address: str | None = None,
    budget_override_inr: int | None = None,
) -> OrderPreviewResponse:
    """Validate the current cart and issue a single-use, expiring confirmation token."""
    profile, cart, rest, items_out, subtotal, delivery_fee, total_inr, eta = (
        await _validate_cart_snapshot(
            session,
            user_id=user_id,
            budget_override_inr=budget_override_inr,
            lock_cart=True,
        )
    )
    address = (delivery_address or profile.delivery_address or f"{profile.city} (Default)").strip()
    issued = await create_order_confirmation(
        session,
        user_id=user_id,
        cart_id=cart.id,
        delivery_fee_inr=delivery_fee,
    )
    await session.commit()

    return OrderPreviewResponse(
        cart_id=cart.id,
        cart_version=issued.cart_version,
        restaurant_id=rest.id,
        restaurant_name=rest.name,
        items=items_out,
        subtotal_inr=subtotal,
        delivery_fee_inr=delivery_fee,
        total_inr=total_inr,
        estimated_eta_minutes=eta,
        delivery_address=address,
        confirmation_id=issued.raw_token,
        confirmation_expires_at=issued.expires_at,
        requires_high_value_confirmation=issued.requires_high_value_reconfirm,
        simulated_order=True,
    )


def _order_to_out(order: Order, items: list[OrderItem], *, replayed: bool = False) -> OrderOut:
    current_status, _ = compute_current_order_status(order)
    return OrderOut(
        order_id=order.id,
        restaurant_id=order.restaurant_id,
        status=current_status,
        subtotal_inr=order.subtotal_inr,
        delivery_fee_inr=order.delivery_fee_inr,
        total_inr=order.total_inr,
        delivery_address=order.delivery_address,
        eta_minutes=order.eta_minutes,
        placed_at=order.placed_at,
        cancelled_at=order.cancelled_at,
        cancellation_reason=order.cancellation_reason,
        items=[
            OrderItemOut(
                dish_id=oi.dish_id,
                dish_name=oi.dish_name_snapshot,
                unit_price_inr=oi.unit_price_inr,
                quantity=oi.quantity,
                line_total_inr=oi.line_total_inr,
            )
            for oi in items
        ],
        simulated_order=True,
        replayed=replayed,
    )


async def place_order(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    confirmation_id: str,
    confirm_high_value: bool = False,
    delivery_address: str | None = None,
    budget_override_inr: int | None = None,
    idempotency_key: str | None = None,
) -> OrderOut:
    """Atomically revalidate cart, consume confirmation, create order, and clear cart."""
    if not confirmation_id or not confirmation_id.strip():
        raise GuardrailError("missing_confirmation", "A valid confirmation_id is required to place an order.")

    async def _do_place(s: AsyncSession) -> tuple[int, dict]:
        profile, cart, rest, items_out, subtotal, delivery_fee, total_inr, eta = (
            await _validate_cart_snapshot(
                s,
                user_id=user_id,
                budget_override_inr=budget_override_inr,
                lock_cart=True,
            )
        )
        try:
            consumed = await consume_order_confirmation(
                s,
                user_id=user_id,
                cart_id=cart.id,
                raw_token=confirmation_id.strip(),
                confirm_high_value=confirm_high_value,
            )
        except ConfirmationError as exc:
            raise GuardrailError(
                "invalid_confirmation",
                str(exc),
                status_code=409,
            ) from exc

        now = datetime.now(timezone.utc)
        address = (delivery_address or profile.delivery_address or f"{profile.city} (Default)").strip()
        order = Order(
            id=uuid.uuid4(),
            user_id=user_id,
            restaurant_id=rest.id,
            status="PLACED",
            subtotal_inr=subtotal,
            delivery_fee_inr=delivery_fee,
            total_inr=total_inr,
            delivery_address=address,
            eta_minutes=eta,
            confirmation_id=consumed.id,
            idempotency_key=f"{user_id}:{idempotency_key}"[:128] if idempotency_key else None,
            placed_at=now,
        )
        s.add(order)
        order_items = [
            OrderItem(
                id=uuid.uuid4(),
                order_id=order.id,
                dish_id=item.dish_id,
                dish_name_snapshot=item.dish_name,
                unit_price_inr=item.unit_price_inr,
                quantity=item.quantity,
                line_total_inr=item.line_total_inr,
            )
            for item in items_out
        ]
        s.add_all(order_items)

        # Clear cart and bump version atomically inside the same transaction.
        await s.execute(delete(CartItem).where(CartItem.cart_id == cart.id))
        cart.restaurant_id = None
        cart.version += 1
        await s.flush()

        out = _order_to_out(order, order_items)
        return 201, out.model_dump(mode="json")

    if idempotency_key:
        try:
            idem = await execute_idempotent(
                session,
                user_id=user_id,
                operation="place_order",
                idempotency_key=f"{user_id}:{idempotency_key}"[:128] if idempotency_key else None,
                request_payload={
                    "confirmation_id": confirmation_id.strip(),
                    "confirm_high_value": confirm_high_value,
                    "delivery_address": delivery_address,
                    "budget_override_inr": budget_override_inr,
                },
                action=_do_place,
            )
            await session.commit()
            parsed = OrderOut.model_validate(idem.body)
            parsed.replayed = idem.replayed
            return parsed
        except IdempotencyConflictError as exc:
            await session.rollback()
            raise ConflictError(str(exc), code="idempotency_conflict") from exc
        except Exception:
            await session.rollback()
            raise

    try:
        _, body = await _do_place(session)
        await session.commit()
        return OrderOut.model_validate(body)
    except Exception:
        await session.rollback()
        raise


async def list_orders(session: AsyncSession, *, user_id: uuid.UUID) -> list[OrderOut]:
    orders = list(
        (
            await session.execute(
                select(Order)
                .where(Order.user_id == user_id)
                .order_by(Order.placed_at.desc(), Order.id.asc())
            )
        )
        .scalars()
        .all()
    )
    results: list[OrderOut] = []
    for order in orders:
        items = list(
            (await session.execute(select(OrderItem).where(OrderItem.order_id == order.id)))
            .scalars()
            .all()
        )
        results.append(_order_to_out(order, items))
    return results


async def get_order(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    order_id: uuid.UUID,
) -> OrderOut:
    order = (
        await session.execute(
            select(Order).where(Order.id == order_id, Order.user_id == user_id)
        )
    ).scalar_one_or_none()
    if order is None:
        raise NotFoundError("Order not found.")
    items = list(
        (await session.execute(select(OrderItem).where(OrderItem.order_id == order.id)))
        .scalars()
        .all()
    )
    return _order_to_out(order, items)


async def track_order(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    order_id: uuid.UUID,
    now: datetime | None = None,
) -> OrderTrackingResponse:
    """Return persisted-timestamp-based order status & timeline."""
    order = (
        await session.execute(
            select(Order).where(Order.id == order_id, Order.user_id == user_id)
        )
    ).scalar_one_or_none()
    if order is None:
        raise NotFoundError("Order not found.")
    status, timeline = compute_current_order_status(order, now=now)
    return OrderTrackingResponse(
        order_id=order.id,
        restaurant_id=order.restaurant_id,
        status=status,
        timeline=timeline,
        eta_minutes=order.eta_minutes,
        placed_at=order.placed_at,
        cancelled_at=order.cancelled_at,
        can_cancel=status in CANCELLABLE_STATUSES,
        simulated_order=True,
    )


async def cancel_order(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    order_id: uuid.UUID,
    reason: str | None = None,
    now: datetime | None = None,
) -> OrderOut:
    """Cancel an order only while in PLACED or ACCEPTED state.

    CANCELLED and DELIVERED are terminal states and cannot be transitioned out of.
    """
    now = now or datetime.now(timezone.utc)
    order = (
        await session.execute(
            select(Order)
            .where(Order.id == order_id, Order.user_id == user_id)
            .with_for_update()
        )
    ).scalar_one_or_none()
    if order is None:
        raise NotFoundError("Order not found.")

    current_status, _ = compute_current_order_status(order, now=now)
    if current_status in TERMINAL_STATUSES:
        raise ConflictError(
            f"Order is already in terminal state '{current_status}' and cannot be cancelled.",
            code="terminal_order_state",
        )
    if current_status not in CANCELLABLE_STATUSES:
        raise ConflictError(
            f"Order is currently '{current_status}' and can no longer be cancelled "
            "(cancellation is only allowed during PLACED or ACCEPTED).",
            code="cancellation_not_allowed",
        )

    order.status = "CANCELLED"
    order.cancelled_at = now
    order.cancellation_reason = (reason or "Cancelled by user").strip()
    await session.commit()

    items = list(
        (await session.execute(select(OrderItem).where(OrderItem.order_id == order.id)))
        .scalars()
        .all()
    )
    return _order_to_out(order, items)
