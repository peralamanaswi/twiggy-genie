"""Pydantic schemas for catalog, cart, order preview/placement, and tracking."""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


# ---------------------------------------------------------------------------
# Catalog
# ---------------------------------------------------------------------------


class RestaurantOut(BaseModel):
    """Structured restaurant output — free-text `description` intentionally omitted."""

    id: str
    name: str
    city: str
    cuisine: str
    lat: float
    lng: float
    rating: float
    open_hours: str
    is_open: bool
    price_band: int
    distance_km: float | None = None
    estimated_eta_minutes: int | None = None


class DishOut(BaseModel):
    id: str
    restaurant_id: str
    name: str
    veg_type: Literal["veg", "egg", "nonveg"]
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    price: int
    prep_minutes: int
    rating: float
    eta_minutes: int | None = None


class RestaurantSearchResponse(BaseModel):
    items: list[RestaurantOut]
    total: int
    page: int
    page_size: int


class MenuResponse(BaseModel):
    restaurant: RestaurantOut
    dishes: list[DishOut]
    total: int
    page: int
    page_size: int


# ---------------------------------------------------------------------------
# Cart
# ---------------------------------------------------------------------------


class CartItemOut(BaseModel):
    dish_id: str
    dish_name: str
    veg_type: str
    jain_friendly: bool
    allergens: list[str]
    quantity: int
    unit_price_inr: int
    line_total_inr: int
    prep_minutes: int


class CartOut(BaseModel):
    cart_id: uuid.UUID
    restaurant_id: str | None = None
    restaurant_name: str | None = None
    version: int
    items: list[CartItemOut]
    subtotal_inr: int
    delivery_fee_inr: int
    total_inr: int
    estimated_eta_minutes: int | None = None
    distance_km: float | None = None
    budget_inr: int | None = None


class AddToCartRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    dish_id: str = Field(..., min_length=2, max_length=16)
    quantity: int = Field(default=1, ge=1, le=50)
    budget_override_inr: int | None = Field(default=None, gt=0, le=100000)


class UpdateCartItemRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    quantity: int = Field(..., ge=1, le=50)
    budget_override_inr: int | None = Field(default=None, gt=0, le=100000)


class SwapCartItemRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    old_dish_id: str = Field(..., min_length=2, max_length=16)
    new_dish_id: str = Field(..., min_length=2, max_length=16)
    quantity: int | None = Field(default=None, ge=1, le=50)
    budget_override_inr: int | None = Field(default=None, gt=0, le=100000)


# ---------------------------------------------------------------------------
# Orders & Confirmation
# ---------------------------------------------------------------------------


class OrderPreviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    delivery_address: str | None = Field(default=None, max_length=500)
    budget_override_inr: int | None = Field(default=None, gt=0, le=100000)


class OrderPreviewResponse(BaseModel):
    cart_id: uuid.UUID
    cart_version: int
    restaurant_id: str
    restaurant_name: str
    items: list[CartItemOut]
    subtotal_inr: int
    delivery_fee_inr: int
    total_inr: int
    estimated_eta_minutes: int
    delivery_address: str
    confirmation_id: str
    confirmation_expires_at: datetime
    requires_high_value_confirmation: bool
    simulated_order: bool = True


class PlaceOrderRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirmation_id: str = Field(..., min_length=16, max_length=256)
    confirm_high_value: bool = False
    delivery_address: str | None = Field(default=None, max_length=500)
    budget_override_inr: int | None = Field(default=None, gt=0, le=100000)


class OrderItemOut(BaseModel):
    dish_id: str
    dish_name: str
    unit_price_inr: int
    quantity: int
    line_total_inr: int


class OrderOut(BaseModel):
    order_id: uuid.UUID
    restaurant_id: str
    status: str
    subtotal_inr: int
    delivery_fee_inr: int
    total_inr: int
    delivery_address: str
    eta_minutes: int
    placed_at: datetime
    cancelled_at: datetime | None = None
    cancellation_reason: str | None = None
    items: list[OrderItemOut]
    simulated_order: bool = True
    replayed: bool = False


class OrderTrackingResponse(BaseModel):
    order_id: uuid.UUID
    restaurant_id: str
    status: str
    timeline: list[dict[str, Any]]
    eta_minutes: int
    placed_at: datetime
    cancelled_at: datetime | None = None
    can_cancel: bool
    simulated_order: bool = True


class CancelOrderRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    reason: str | None = Field(default=None, max_length=300)
