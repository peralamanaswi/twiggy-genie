"""Expiring, single-use order confirmation tokens bound to user & cart version.

Security properties:
- Raw tokens are returned once to the caller; only SHA-256 hashes are stored.
- Bound to `user_id`, `cart_id`, `cart_version`, and a `cart_hash` of items+prices.
- Atomic conditional `UPDATE ... WHERE used_at IS NULL` guarantees single-use
  even if two checkout requests race at the exact same millisecond.
- Automatically flags orders above INR 2,000 for extra confirmation
  (matching the `asks_again_above_2000` competition intent).
"""

from __future__ import annotations

import hashlib
import json
import secrets
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from .models import Cart, CartItem, OrderConfirmation

HIGH_VALUE_THRESHOLD_INR = 2000
DEFAULT_CONFIRMATION_TTL_MINUTES = 10


class ConfirmationError(Exception):
    """Raised when an order confirmation token is invalid, expired, reused, or stale."""


@dataclass
class IssuedConfirmation:
    confirmation_id: uuid.UUID
    raw_token: str
    cart_version: int
    total_inr: int
    requires_high_value_reconfirm: bool
    expires_at: datetime


def hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def compute_cart_hash(items: list[CartItem]) -> str:
    canonical = [
        {
            "dish_id": item.dish_id,
            "quantity": item.quantity,
            "unit_price_snapshot": item.unit_price_snapshot,
        }
        for item in sorted(items, key=lambda x: x.dish_id)
    ]
    raw = json.dumps(canonical, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


async def create_order_confirmation(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    cart_id: uuid.UUID,
    delivery_fee_inr: int = 0,
    ttl_minutes: int = DEFAULT_CONFIRMATION_TTL_MINUTES,
) -> IssuedConfirmation:
    """Create a fresh expiring confirmation bound to the user's current cart version."""
    cart = (
        await session.execute(
            select(Cart).where(Cart.id == cart_id, Cart.user_id == user_id)
        )
    ).scalar_one_or_none()
    if cart is None:
        raise ConfirmationError("Cart not found for this user.")

    items = list(
        (await session.execute(select(CartItem).where(CartItem.cart_id == cart.id))).scalars().all()
    )
    if not items:
        raise ConfirmationError("Cannot create an order confirmation for an empty cart.")

    subtotal = sum(i.unit_price_snapshot * i.quantity for i in items)
    total_inr = subtotal + delivery_fee_inr
    raw_token = secrets.token_urlsafe(32)
    expires_at = datetime.now(timezone.utc) + timedelta(minutes=ttl_minutes)

    record = OrderConfirmation(
        id=uuid.uuid4(),
        user_id=user_id,
        cart_id=cart.id,
        cart_version=cart.version,
        token_hash=hash_token(raw_token),
        cart_hash=compute_cart_hash(items),
        total_inr=total_inr,
        requires_high_value_reconfirm=total_inr > HIGH_VALUE_THRESHOLD_INR,
        expires_at=expires_at,
    )
    session.add(record)
    await session.flush()

    return IssuedConfirmation(
        confirmation_id=record.id,
        raw_token=raw_token,
        cart_version=cart.version,
        total_inr=total_inr,
        requires_high_value_reconfirm=record.requires_high_value_reconfirm,
        expires_at=expires_at,
    )


async def consume_order_confirmation(
    session: AsyncSession,
    *,
    user_id: uuid.UUID,
    cart_id: uuid.UUID,
    raw_token: str,
    confirm_high_value: bool = False,
) -> OrderConfirmation:
    """Atomically verify and mark a confirmation token as used.

    Raises `ConfirmationError` if missing, wrong user, wrong cart, stale cart
    version/contents, expired, already consumed, or missing explicit high-value
    confirmation for orders above INR 2,000.
    """
    now = datetime.now(timezone.utc)
    token_digest = hash_token(raw_token)

    cart = (
        await session.execute(
            select(Cart).where(Cart.id == cart_id, Cart.user_id == user_id).with_for_update()
        )
    ).scalar_one_or_none()
    if cart is None:
        raise ConfirmationError("Cart not found for this user.")

    items = list(
        (await session.execute(select(CartItem).where(CartItem.cart_id == cart.id))).scalars().all()
    )
    current_hash = compute_cart_hash(items)

    # Atomic single-use transition: succeeds only for the exact owner, cart version, hash, and TTL.
    # For high-value orders (> INR 2,000), explicit `confirm_high_value=True` is mandatory.
    values_to_set: dict = {"used_at": now}
    conditions = [
        OrderConfirmation.token_hash == token_digest,
        OrderConfirmation.user_id == user_id,
        OrderConfirmation.cart_id == cart.id,
        OrderConfirmation.cart_version == cart.version,
        OrderConfirmation.cart_hash == current_hash,
        OrderConfirmation.used_at.is_(None),
        OrderConfirmation.expires_at > now,
    ]
    if confirm_high_value:
        values_to_set["high_value_confirmed"] = True
        values_to_set["high_value_confirmed_at"] = now
    else:
        conditions.append(OrderConfirmation.requires_high_value_reconfirm.is_(False))

    stmt = (
        update(OrderConfirmation)
        .where(*conditions)
        .values(**values_to_set)
        .returning(OrderConfirmation)
    )
    consumed = (await session.execute(stmt)).scalar_one_or_none()
    if consumed is None:
        # Provide a clear message if the only missing requirement was high-value confirmation.
        existing = (
            await session.execute(
                select(OrderConfirmation).where(
                    OrderConfirmation.token_hash == token_digest,
                    OrderConfirmation.user_id == user_id,
                    OrderConfirmation.cart_id == cart.id,
                    OrderConfirmation.used_at.is_(None),
                    OrderConfirmation.expires_at > now,
                    OrderConfirmation.cart_version == cart.version,
                    OrderConfirmation.cart_hash == current_hash,
                )
            )
        ).scalar_one_or_none()
        if existing is not None and existing.requires_high_value_reconfirm and not confirm_high_value:
            raise ConfirmationError(
                f"Orders above ₹{HIGH_VALUE_THRESHOLD_INR} require explicit additional confirmation "
                "(set confirm_high_value=true)."
            )
        raise ConfirmationError(
            "Order confirmation is invalid, expired, already used, or the cart has changed."
        )
    return consumed
