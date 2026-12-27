"""REST endpoints for restaurant search, menus, carts, orders, and tracking.

Every route delegates directly to the shared service functions in `app/services/`
so Phase 4's MCP server will enforce the exact same guardrails and business logic.
"""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Header, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_db_session
from app.schemas.commerce import (
    AddToCartRequest,
    CancelOrderRequest,
    CartOut,
    MenuResponse,
    OrderOut,
    OrderPreviewRequest,
    OrderPreviewResponse,
    OrderTrackingResponse,
    PlaceOrderRequest,
    RestaurantSearchResponse,
    SwapCartItemRequest,
    UpdateCartItemRequest,
)
from app.security import AuthenticatedUser, get_current_user
from app.services.cart import (
    add_to_cart,
    clear_cart,
    remove_from_cart,
    swap_cart_item,
    update_cart_item,
    view_cart,
)
from app.services.catalog import get_menu, search_restaurants
from app.services.orders import (
    cancel_order,
    get_order,
    list_orders,
    place_order,
    preview_order,
    track_order,
)

router = APIRouter(tags=["commerce"])


# ---------------------------------------------------------------------------
# Catalog discovery (public read-only, untrusted descriptions omitted)
# ---------------------------------------------------------------------------


@router.get("/api/restaurants", response_model=RestaurantSearchResponse)
async def api_search_restaurants(
    city: str | None = Query(default=None),
    cuisine: str | None = Query(default=None),
    diet: str | None = Query(default=None),
    jain_friendly: bool | None = Query(default=None),
    exclude_allergens: list[str] | None = Query(default=None),
    max_spice_level: int | None = Query(default=None, ge=0, le=5),
    max_price: int | None = Query(default=None, gt=0),
    min_rating: float | None = Query(default=None, ge=0, le=5),
    max_eta_minutes: int | None = Query(default=None, gt=0),
    only_open: bool = Query(default=True),
    user_lat: float | None = Query(default=None, ge=-90, le=90),
    user_lng: float | None = Query(default=None, ge=-180, le=180),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    session: AsyncSession = Depends(get_db_session),
) -> RestaurantSearchResponse:
    return await search_restaurants(
        session,
        city=city,
        cuisine=cuisine,
        diet=diet,
        jain_friendly=jain_friendly,
        exclude_allergens=exclude_allergens,
        max_spice_level=max_spice_level,
        max_price=max_price,
        min_rating=min_rating,
        max_eta_minutes=max_eta_minutes,
        only_open=only_open,
        user_lat=user_lat,
        user_lng=user_lng,
        page=page,
        page_size=page_size,
    )


@router.get("/api/restaurants/{restaurant_id}/menu", response_model=MenuResponse)
async def api_get_menu(
    restaurant_id: str,
    diet: str | None = Query(default=None),
    jain_friendly: bool | None = Query(default=None),
    exclude_allergens: list[str] | None = Query(default=None),
    max_spice_level: int | None = Query(default=None, ge=0, le=5),
    max_price: int | None = Query(default=None, gt=0),
    min_rating: float | None = Query(default=None, ge=0, le=5),
    max_eta_minutes: int | None = Query(default=None, gt=0),
    user_lat: float | None = Query(default=None, ge=-90, le=90),
    user_lng: float | None = Query(default=None, ge=-180, le=180),
    user_city: str | None = Query(default=None),
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=100),
    session: AsyncSession = Depends(get_db_session),
) -> MenuResponse:
    return await get_menu(
        session,
        restaurant_id=restaurant_id,
        diet=diet,
        jain_friendly=jain_friendly,
        exclude_allergens=exclude_allergens,
        max_spice_level=max_spice_level,
        max_price=max_price,
        min_rating=min_rating,
        max_eta_minutes=max_eta_minutes,
        user_lat=user_lat,
        user_lng=user_lng,
        user_city=user_city,
        page=page,
        page_size=page_size,
    )


# ---------------------------------------------------------------------------
# Cart management (authenticated, strict per-user ownership)
# ---------------------------------------------------------------------------


@router.get("/api/cart", response_model=CartOut)
async def api_view_cart(
    current_user: AuthenticatedUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> CartOut:
    return await view_cart(session, current_user.id)


@router.post("/api/cart/items", response_model=CartOut)
async def api_add_to_cart(
    payload: AddToCartRequest,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    current_user: AuthenticatedUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> CartOut:
    return await add_to_cart(
        session,
        user_id=current_user.id,
        dish_id=payload.dish_id,
        quantity=payload.quantity,
        budget_override_inr=payload.budget_override_inr,
        idempotency_key=idempotency_key,
    )


@router.patch("/api/cart/items/{dish_id}", response_model=CartOut)
async def api_update_cart_item(
    dish_id: str,
    payload: UpdateCartItemRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> CartOut:
    return await update_cart_item(
        session,
        user_id=current_user.id,
        dish_id=dish_id,
        quantity=payload.quantity,
        budget_override_inr=payload.budget_override_inr,
    )


@router.delete("/api/cart/items/{dish_id}", response_model=CartOut)
async def api_remove_cart_item(
    dish_id: str,
    current_user: AuthenticatedUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> CartOut:
    return await remove_from_cart(session, user_id=current_user.id, dish_id=dish_id)


@router.post("/api/cart/swap", response_model=CartOut)
async def api_swap_cart_item(
    payload: SwapCartItemRequest,
    current_user: AuthenticatedUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> CartOut:
    return await swap_cart_item(
        session,
        user_id=current_user.id,
        old_dish_id=payload.old_dish_id,
        new_dish_id=payload.new_dish_id,
        quantity=payload.quantity,
        budget_override_inr=payload.budget_override_inr,
    )


@router.delete("/api/cart", response_model=CartOut)
async def api_clear_cart(
    current_user: AuthenticatedUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> CartOut:
    return await clear_cart(session, user_id=current_user.id)


# ---------------------------------------------------------------------------
# Orders: preview, place, list, detail, track, cancel
# ---------------------------------------------------------------------------


@router.post("/api/orders/preview", response_model=OrderPreviewResponse)
async def api_preview_order(
    payload: OrderPreviewRequest | None = None,
    current_user: AuthenticatedUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> OrderPreviewResponse:
    req = payload or OrderPreviewRequest()
    return await preview_order(
        session,
        user_id=current_user.id,
        delivery_address=req.delivery_address,
        budget_override_inr=req.budget_override_inr,
    )


@router.post(
    "/api/orders",
    response_model=OrderOut,
    status_code=status.HTTP_201_CREATED,
)
async def api_place_order(
    payload: PlaceOrderRequest,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    current_user: AuthenticatedUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> OrderOut:
    return await place_order(
        session,
        user_id=current_user.id,
        confirmation_id=payload.confirmation_id,
        confirm_high_value=payload.confirm_high_value,
        delivery_address=payload.delivery_address,
        budget_override_inr=payload.budget_override_inr,
        idempotency_key=idempotency_key,
    )


@router.get("/api/orders", response_model=list[OrderOut])
async def api_list_orders(
    current_user: AuthenticatedUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> list[OrderOut]:
    return await list_orders(session, user_id=current_user.id)


@router.get("/api/orders/{order_id}", response_model=OrderOut)
async def api_get_order(
    order_id: uuid.UUID,
    current_user: AuthenticatedUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> OrderOut:
    return await get_order(session, user_id=current_user.id, order_id=order_id)


@router.get("/api/orders/{order_id}/tracking", response_model=OrderTrackingResponse)
async def api_track_order(
    order_id: uuid.UUID,
    current_user: AuthenticatedUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> OrderTrackingResponse:
    return await track_order(session, user_id=current_user.id, order_id=order_id)


@router.post("/api/orders/{order_id}/cancel", response_model=OrderOut)
async def api_cancel_order(
    order_id: uuid.UUID,
    payload: CancelOrderRequest | None = None,
    current_user: AuthenticatedUser = Depends(get_current_user),
    session: AsyncSession = Depends(get_db_session),
) -> OrderOut:
    reason = payload.reason if payload else None
    return await cancel_order(session, user_id=current_user.id, order_id=order_id, reason=reason)
