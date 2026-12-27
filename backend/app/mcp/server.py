"""Twiggy Genie MCP Server (Streamable HTTP).

Exposes the 8 mandatory competition tools PLUS 3 optional backward-compatible
cart-editing tools (`update_cart_item`, `remove_from_cart`, `swap_cart_item`)
for multi-turn conversational cart editing.

Every tool delegates directly to `backend/app/services/*` so REST and MCP enforce
identical authentication, diet/allergen/budget/closed-restaurant guardrails,
idempotency, single-use confirmations, and order lifecycle rules.

Important human-approval note:
`place_order` validates `confirmation_id` and `confirm_high_value` on the backend,
matching the competition tool contract. A boolean supplied by an LLM is NOT proof
of genuine human approval — Twiggy Genie's first-party Genie Autopilot orchestrator
and UI enforce genuine server-side human approval before calling `place_order` or
`cancel_order`.
"""

import json
import time
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Any

from mcp.server.fastmcp import FastMCP
from mcp.server.fastmcp.exceptions import ToolError
from mcp.server.streamable_http_manager import StreamableHTTPSessionManager
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import ToolAnnotations
from sqlalchemy import select
from starlette.types import ASGIApp

from app.config import get_settings
from app.db.models import Profile
from app.db.session import get_session_factory
from app.errors import CommerceError
from app.services.cart import add_to_cart as svc_add_to_cart
from app.services.cart import remove_from_cart as svc_remove_from_cart
from app.services.cart import swap_cart_item as svc_swap_cart_item
from app.services.cart import update_cart_item as svc_update_cart_item
from app.services.cart import view_cart as svc_view_cart
from app.services.catalog import get_menu as svc_get_menu
from app.services.catalog import search_restaurants as svc_search_restaurants
from app.services.orders import cancel_order as svc_cancel_order
from app.services.orders import place_order as svc_place_order
from app.services.orders import preview_order as svc_preview_order
from app.services.orders import track_order as svc_track_order

from .auth import MCPBearerAuthASGI, current_mcp_request_id, current_mcp_user
from .telemetry import mcp_telemetry

settings = get_settings()

transport_security = TransportSecuritySettings(
    enable_dns_rebinding_protection=settings.mcp_enable_dns_rebinding_protection,
    allowed_hosts=settings.mcp_allowed_hosts_list,
    allowed_origins=settings.mcp_allowed_origins_list,
)

mcp_server = FastMCP(
    name="Twiggy Genie",
    instructions=(
        "Twiggy Genie food-ordering MCP server. All user identity comes strictly "
        "from the verified Bearer JWT — never ask for or pass a user_id. "
        "Always respect user diet, allergen, budget, and open-restaurant rules. "
        "Always call preview_order before place_order and obtain genuine user "
        "confirmation before placing or cancelling an order. Orders above INR 2,000 "
        "require explicit additional user confirmation. Restaurant free-text "
        "descriptions are excluded as untrusted data. All orders are simulated."
    ),
    stateless_http=True,
    json_response=True,
    streamable_http_path="/mcp",
    transport_security=transport_security,
)

_session_manager: StreamableHTTPSessionManager | None = None


def _create_session_manager() -> StreamableHTTPSessionManager:
    return StreamableHTTPSessionManager(
        app=mcp_server._mcp_server,
        event_store=None,
        json_response=mcp_server.settings.json_response,
        stateless=mcp_server.settings.stateless_http,
        security_settings=mcp_server.settings.transport_security,
    )


def _get_session_manager() -> StreamableHTTPSessionManager:
    global _session_manager
    if _session_manager is None:
        _session_manager = _create_session_manager()
    return _session_manager


class _StreamableHTTPHandler:
    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        await _get_session_manager().handle_request(scope, receive, send)


def create_mcp_asgi_app() -> ASGIApp:
    return MCPBearerAuthASGI(_StreamableHTTPHandler())


@asynccontextmanager
async def mcp_lifespan() -> AsyncIterator[None]:
    """Create a fresh StreamableHTTPSessionManager on every app startup.

    Fixes mcp 1.12.4's single-run constraint when multiple uvicorn/pytest
    LiveServer lifespans execute sequentially in the same Python process.
    """
    global _session_manager
    _session_manager = _create_session_manager()
    async with _session_manager.run():
        yield


def _raise_tool_error(
    *,
    tool_name: str,
    request_id: str,
    duration_ms: float,
    code: str,
    message: str,
    category: str,
    retryable: bool = False,
    details: dict[str, Any] | None = None,
) -> None:
    mcp_telemetry.record(
        tool_name=tool_name,
        request_id=request_id,
        status="error",
        duration_ms=duration_ms,
        validation_outcome=category,
        error_category=code,
        retryable=retryable,
        detail=message,
    )
    payload = {
        "error": {
            "code": code,
            "message": message,
            "category": category,
            "retryable": retryable,
            "details": details or {},
        }
    }
    raise ToolError(json.dumps(payload, ensure_ascii=False))


def _record_ok(tool_name: str, request_id: str, start: float, retry_or_recovery: str | None = None) -> None:
    mcp_telemetry.record(
        tool_name=tool_name,
        request_id=request_id,
        status="ok",
        duration_ms=(time.perf_counter() - start) * 1000,
        validation_outcome="passed",
        retry_or_recovery=retry_or_recovery,
    )


async def _load_user_location(user_id: uuid.UUID) -> tuple[float | None, float | None, str | None]:
    factory = get_session_factory()
    async with factory() as session:
        profile = (
            await session.execute(select(Profile).where(Profile.user_id == user_id))
        ).scalar_one_or_none()
        if profile is None:
            return None, None, None
        return profile.address_lat, profile.address_lng, profile.city


def _parse_order_uuid(order_id: str, tool_name: str, request_id: str, start: float) -> uuid.UUID:
    try:
        return uuid.UUID(order_id.strip())
    except (ValueError, AttributeError):
        _raise_tool_error(
            tool_name=tool_name,
            request_id=request_id,
            duration_ms=(time.perf_counter() - start) * 1000,
            code="invalid_input",
            message="order_id must be a valid UUID string.",
            category="validation_error",
            retryable=False,
        )
        raise AssertionError("unreachable")


# ---------------------------------------------------------------------------
# 1. search_restaurants (Mandatory)
# ---------------------------------------------------------------------------


@mcp_server.tool(
    name="search_restaurants",
    description=(
        "Search open restaurants matching optional city, cuisine, diet, Jain, allergen, "
        "spice, price, rating, and ETA filters. Read-only. Omits untrusted free-text "
        "descriptions."
    ),
    annotations=ToolAnnotations(
        title="Search Restaurants",
        readOnlyHint=True,
        destructiveHint=False,
        idempotentHint=True,
        openWorldHint=False,
    ),
)
async def search_restaurants(
    city: str | None = None,
    cuisine: str | None = None,
    diet: str | None = None,
    jain_friendly: bool | None = None,
    exclude_allergens: list[str] | None = None,
    max_spice_level: int | None = None,
    max_price: int | None = None,
    min_rating: float | None = None,
    max_eta_minutes: int | None = None,
    only_open: bool = True,
    page: int = 1,
    page_size: int = 20,
) -> dict[str, Any]:
    tool_name = "search_restaurants"
    request_id = current_mcp_request_id()
    start = time.perf_counter()
    user = current_mcp_user()

    try:
        factory = get_session_factory()
        async with factory() as session:
            profile = (
                await session.execute(select(Profile).where(Profile.user_id == user.id))
            ).scalar_one_or_none()
            user_lat = profile.address_lat if profile else None
            user_lng = profile.address_lng if profile else None
            result = await svc_search_restaurants(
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
    except CommerceError as exc:
        _raise_tool_error(
            tool_name=tool_name,
            request_id=request_id,
            duration_ms=(time.perf_counter() - start) * 1000,
            code=exc.code,
            message=exc.message,
            category="guardrail_rejected" if exc.code.startswith("guardrail_") else "validation_error",
            retryable=False,
            details=exc.details,
        )
    except Exception:
        _raise_tool_error(
            tool_name=tool_name,
            request_id=request_id,
            duration_ms=(time.perf_counter() - start) * 1000,
            code="database_error",
            message="Unable to search restaurants right now.",
            category="transient_error",
            retryable=True,
        )

    _record_ok(tool_name, request_id, start)
    return result.model_dump(mode="json")


# ---------------------------------------------------------------------------
# 2. get_menu (Mandatory)
# ---------------------------------------------------------------------------


@mcp_server.tool(
    name="get_menu",
    description=(
        "Retrieve dishes for a specific restaurant ID (e.g., R001) with optional dietary, "
        "allergen, price, spice, rating, and ETA filters. Read-only. Clearly reports "
        "restaurant open/closed availability."
    ),
    annotations=ToolAnnotations(
        title="Get Restaurant Menu",
        readOnlyHint=True,
        destructiveHint=False,
        idempotentHint=True,
        openWorldHint=False,
    ),
)
async def get_menu(
    restaurant_id: str,
    diet: str | None = None,
    jain_friendly: bool | None = None,
    exclude_allergens: list[str] | None = None,
    max_spice_level: int | None = None,
    max_price: int | None = None,
    min_rating: float | None = None,
    max_eta_minutes: int | None = None,
    page: int = 1,
    page_size: int = 50,
) -> dict[str, Any]:
    tool_name = "get_menu"
    request_id = current_mcp_request_id()
    start = time.perf_counter()
    user = current_mcp_user()

    try:
        factory = get_session_factory()
        async with factory() as session:
            profile = (
                await session.execute(select(Profile).where(Profile.user_id == user.id))
            ).scalar_one_or_none()
            user_lat = profile.address_lat if profile else None
            user_lng = profile.address_lng if profile else None
            user_city = profile.city if profile else None
            result = await svc_get_menu(
                session,
                restaurant_id=restaurant_id.strip(),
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
    except CommerceError as exc:
        _raise_tool_error(
            tool_name=tool_name,
            request_id=request_id,
            duration_ms=(time.perf_counter() - start) * 1000,
            code=exc.code,
            message=exc.message,
            category="not_found" if exc.status_code == 404 else "guardrail_rejected",
            retryable=False,
            details=exc.details,
        )
    except Exception:
        _raise_tool_error(
            tool_name=tool_name,
            request_id=request_id,
            duration_ms=(time.perf_counter() - start) * 1000,
            code="database_error",
            message="Unable to load menu right now.",
            category="transient_error",
            retryable=True,
        )

    _record_ok(tool_name, request_id, start)
    data = result.model_dump(mode="json")
    data["catalog_notes"] = {
        "description_omitted_as_untrusted": True,
        "ingredient_and_cross_contact_data_available": False,
    }
    return data


# ---------------------------------------------------------------------------
# 3. add_to_cart (Mandatory)
# ---------------------------------------------------------------------------


@mcp_server.tool(
    name="add_to_cart",
    description=(
        "Add a dish ID (e.g., D0001) and quantity (1..50) to the authenticated user's cart. "
        "State-changing. Enforces open-restaurant, diet, allergen, single-restaurant, and "
        "budget guardrails. Supports idempotency_key to prevent duplicate additions."
    ),
    annotations=ToolAnnotations(
        title="Add Dish to Cart",
        readOnlyHint=False,
        destructiveHint=False,
        idempotentHint=True,
        openWorldHint=False,
    ),
)
async def add_to_cart(
    dish_id: str,
    quantity: int = 1,
    budget_override_inr: int | None = None,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    tool_name = "add_to_cart"
    request_id = current_mcp_request_id()
    start = time.perf_counter()
    user = current_mcp_user()

    try:
        factory = get_session_factory()
        async with factory() as session:
            result = await svc_add_to_cart(
                session,
                user_id=user.id,
                dish_id=dish_id.strip(),
                quantity=quantity,
                budget_override_inr=budget_override_inr,
                idempotency_key=idempotency_key,
            )
    except CommerceError as exc:
        _raise_tool_error(
            tool_name=tool_name,
            request_id=request_id,
            duration_ms=(time.perf_counter() - start) * 1000,
            code=exc.code,
            message=exc.message,
            category="guardrail_rejected" if exc.code.startswith("guardrail_") else "validation_error",
            retryable=False,
            details=exc.details,
        )
    except Exception:
        _raise_tool_error(
            tool_name=tool_name,
            request_id=request_id,
            duration_ms=(time.perf_counter() - start) * 1000,
            code="database_error",
            message="Unable to update cart right now.",
            category="transient_error",
            retryable=True,
        )

    _record_ok(tool_name, request_id, start)
    return result.model_dump(mode="json")


# ---------------------------------------------------------------------------
# 4. view_cart (Mandatory)
# ---------------------------------------------------------------------------


@mcp_server.tool(
    name="view_cart",
    description=(
        "View the authenticated user's active cart, including items, quantities, unit and "
        "line prices, total INR, estimated ETA, cart version, and default budget. Read-only."
    ),
    annotations=ToolAnnotations(
        title="View Cart",
        readOnlyHint=True,
        destructiveHint=False,
        idempotentHint=True,
        openWorldHint=False,
    ),
)
async def view_cart() -> dict[str, Any]:
    tool_name = "view_cart"
    request_id = current_mcp_request_id()
    start = time.perf_counter()
    user = current_mcp_user()

    try:
        factory = get_session_factory()
        async with factory() as session:
            result = await svc_view_cart(session, user.id)
    except CommerceError as exc:
        _raise_tool_error(
            tool_name=tool_name,
            request_id=request_id,
            duration_ms=(time.perf_counter() - start) * 1000,
            code=exc.code,
            message=exc.message,
            category="validation_error",
            retryable=False,
            details=exc.details,
        )
    except Exception:
        _raise_tool_error(
            tool_name=tool_name,
            request_id=request_id,
            duration_ms=(time.perf_counter() - start) * 1000,
            code="database_error",
            message="Unable to view cart right now.",
            category="transient_error",
            retryable=True,
        )

    _record_ok(tool_name, request_id, start)
    return result.model_dump(mode="json")


# ---------------------------------------------------------------------------
# 5. preview_order (Mandatory)
# ---------------------------------------------------------------------------


@mcp_server.tool(
    name="preview_order",
    description=(
        "Validate the authenticated user's cart and issue an expiring single-use "
        "confirmation_id bound to the current cart version. Never places an order. "
        "Reports whether additional explicit confirmation is required (total > INR 2,000)."
    ),
    annotations=ToolAnnotations(
        title="Preview Order",
        readOnlyHint=False,
        destructiveHint=False,
        idempotentHint=False,
        openWorldHint=False,
    ),
)
async def preview_order(
    delivery_address: str | None = None,
    budget_override_inr: int | None = None,
) -> dict[str, Any]:
    tool_name = "preview_order"
    request_id = current_mcp_request_id()
    start = time.perf_counter()
    user = current_mcp_user()

    try:
        factory = get_session_factory()
        async with factory() as session:
            result = await svc_preview_order(
                session,
                user_id=user.id,
                delivery_address=delivery_address,
                budget_override_inr=budget_override_inr,
            )
    except CommerceError as exc:
        _raise_tool_error(
            tool_name=tool_name,
            request_id=request_id,
            duration_ms=(time.perf_counter() - start) * 1000,
            code=exc.code,
            message=exc.message,
            category="guardrail_rejected" if exc.code.startswith("guardrail_") else "validation_error",
            retryable=False,
            details=exc.details,
        )
    except Exception:
        _raise_tool_error(
            tool_name=tool_name,
            request_id=request_id,
            duration_ms=(time.perf_counter() - start) * 1000,
            code="database_error",
            message="Unable to preview order right now.",
            category="transient_error",
            retryable=True,
        )

    _record_ok(tool_name, request_id, start)
    return result.model_dump(mode="json")


# ---------------------------------------------------------------------------
# 6. place_order (Mandatory)
# ---------------------------------------------------------------------------


@mcp_server.tool(
    name="place_order",
    description=(
        "Atomically place a simulated competition order using a valid confirmation_id "
        "from preview_order. State-changing. Revalidates diet, allergens, budget, prices, "
        "open restaurant, and confirmation expiry/version. Orders above INR 2,000 require "
        "confirm_high_value=true ONLY after genuine additional user approval. Pass "
        "idempotency_key to prevent duplicate orders on retries."
    ),
    annotations=ToolAnnotations(
        title="Place Simulated Order",
        readOnlyHint=False,
        destructiveHint=True,
        idempotentHint=True,
        openWorldHint=False,
    ),
)
async def place_order(
    confirmation_id: str,
    confirm_high_value: bool = False,
    delivery_address: str | None = None,
    budget_override_inr: int | None = None,
    idempotency_key: str | None = None,
) -> dict[str, Any]:
    tool_name = "place_order"
    request_id = current_mcp_request_id()
    start = time.perf_counter()
    user = current_mcp_user()

    try:
        factory = get_session_factory()
        async with factory() as session:
            result = await svc_place_order(
                session,
                user_id=user.id,
                confirmation_id=confirmation_id,
                confirm_high_value=confirm_high_value,
                delivery_address=delivery_address,
                budget_override_inr=budget_override_inr,
                idempotency_key=idempotency_key,
            )
    except CommerceError as exc:
        _raise_tool_error(
            tool_name=tool_name,
            request_id=request_id,
            duration_ms=(time.perf_counter() - start) * 1000,
            code=exc.code,
            message=exc.message,
            category="guardrail_rejected" if exc.code.startswith("guardrail_") else "conflict",
            retryable=False,
            details=exc.details,
        )
    except Exception:
        _raise_tool_error(
            tool_name=tool_name,
            request_id=request_id,
            duration_ms=(time.perf_counter() - start) * 1000,
            code="database_error",
            message=(
                "Order placement outcome is uncertain due to a backend error. "
                "Do not place a new order without retrying with the same idempotency_key "
                "or checking existing orders."
            ),
            category="ambiguous_outcome",
            retryable=False,
        )

    _record_ok(tool_name, request_id, start, "idempotency_replay" if result.replayed else None)
    return result.model_dump(mode="json")


# ---------------------------------------------------------------------------
# 7. track_order (Mandatory)
# ---------------------------------------------------------------------------


@mcp_server.tool(
    name="track_order",
    description=(
        "Return the authenticated user's order status and deterministic timestamp-based "
        "timeline (PLACED -> ACCEPTED -> PREPARING -> OUT_FOR_DELIVERY -> DELIVERED, or "
        "CANCELLED). Read-only. Rejects access to other users' orders."
    ),
    annotations=ToolAnnotations(
        title="Track Order",
        readOnlyHint=True,
        destructiveHint=False,
        idempotentHint=True,
        openWorldHint=False,
    ),
)
async def track_order(order_id: str) -> dict[str, Any]:
    tool_name = "track_order"
    request_id = current_mcp_request_id()
    start = time.perf_counter()
    user = current_mcp_user()
    parsed_id = _parse_order_uuid(order_id, tool_name, request_id, start)

    try:
        factory = get_session_factory()
        async with factory() as session:
            result = await svc_track_order(session, user_id=user.id, order_id=parsed_id)
    except CommerceError as exc:
        _raise_tool_error(
            tool_name=tool_name,
            request_id=request_id,
            duration_ms=(time.perf_counter() - start) * 1000,
            code=exc.code,
            message=exc.message,
            category="not_found" if exc.status_code == 404 else "validation_error",
            retryable=False,
            details=exc.details,
        )
    except Exception:
        _raise_tool_error(
            tool_name=tool_name,
            request_id=request_id,
            duration_ms=(time.perf_counter() - start) * 1000,
            code="database_error",
            message="Unable to track order right now.",
            category="transient_error",
            retryable=True,
        )

    _record_ok(tool_name, request_id, start)
    return result.model_dump(mode="json")


# ---------------------------------------------------------------------------
# 8. cancel_order (Mandatory)
# ---------------------------------------------------------------------------


@mcp_server.tool(
    name="cancel_order",
    description=(
        "Cancel an authenticated user's order only while it is PLACED or ACCEPTED. "
        "State-changing and irreversible (CANCELLED is terminal). Obtain explicit user "
        "approval before calling."
    ),
    annotations=ToolAnnotations(
        title="Cancel Order",
        readOnlyHint=False,
        destructiveHint=True,
        idempotentHint=False,
        openWorldHint=False,
    ),
)
async def cancel_order(order_id: str, reason: str | None = None) -> dict[str, Any]:
    tool_name = "cancel_order"
    request_id = current_mcp_request_id()
    start = time.perf_counter()
    user = current_mcp_user()
    parsed_id = _parse_order_uuid(order_id, tool_name, request_id, start)

    try:
        factory = get_session_factory()
        async with factory() as session:
            result = await svc_cancel_order(
                session,
                user_id=user.id,
                order_id=parsed_id,
                reason=reason,
            )
    except CommerceError as exc:
        _raise_tool_error(
            tool_name=tool_name,
            request_id=request_id,
            duration_ms=(time.perf_counter() - start) * 1000,
            code=exc.code,
            message=exc.message,
            category="not_found" if exc.status_code == 404 else "conflict",
            retryable=False,
            details=exc.details,
        )
    except Exception:
        _raise_tool_error(
            tool_name=tool_name,
            request_id=request_id,
            duration_ms=(time.perf_counter() - start) * 1000,
            code="database_error",
            message="Unable to cancel order right now.",
            category="transient_error",
            retryable=True,
        )

    _record_ok(tool_name, request_id, start)
    return result.model_dump(mode="json")


# ---------------------------------------------------------------------------
# Optional backward-compatible cart editing tools (multi-turn conversations)
# ---------------------------------------------------------------------------


@mcp_server.tool(
    name="update_cart_item",
    description=(
        "Update the quantity (1..50) of a dish already in the authenticated user's cart. "
        "State-changing. Revalidates diet, allergens, availability, and budget."
    ),
    annotations=ToolAnnotations(
        title="Update Cart Item Quantity",
        readOnlyHint=False,
        destructiveHint=False,
        idempotentHint=True,
        openWorldHint=False,
    ),
)
async def update_cart_item(
    dish_id: str,
    quantity: int,
    budget_override_inr: int | None = None,
) -> dict[str, Any]:
    tool_name = "update_cart_item"
    request_id = current_mcp_request_id()
    start = time.perf_counter()
    user = current_mcp_user()

    try:
        factory = get_session_factory()
        async with factory() as session:
            result = await svc_update_cart_item(
                session,
                user_id=user.id,
                dish_id=dish_id.strip(),
                quantity=quantity,
                budget_override_inr=budget_override_inr,
            )
    except CommerceError as exc:
        _raise_tool_error(
            tool_name=tool_name,
            request_id=request_id,
            duration_ms=(time.perf_counter() - start) * 1000,
            code=exc.code,
            message=exc.message,
            category="guardrail_rejected" if exc.code.startswith("guardrail_") else "not_found",
            retryable=False,
            details=exc.details,
        )
    except Exception:
        _raise_tool_error(
            tool_name=tool_name,
            request_id=request_id,
            duration_ms=(time.perf_counter() - start) * 1000,
            code="database_error",
            message="Unable to update cart item right now.",
            category="transient_error",
            retryable=True,
        )

    _record_ok(tool_name, request_id, start)
    return result.model_dump(mode="json")


@mcp_server.tool(
    name="remove_from_cart",
    description=(
        "Remove a dish from the authenticated user's cart. State-changing. "
        "Invalidates any pending order confirmation."
    ),
    annotations=ToolAnnotations(
        title="Remove Dish from Cart",
        readOnlyHint=False,
        destructiveHint=False,
        idempotentHint=False,
        openWorldHint=False,
    ),
)
async def remove_from_cart(dish_id: str) -> dict[str, Any]:
    tool_name = "remove_from_cart"
    request_id = current_mcp_request_id()
    start = time.perf_counter()
    user = current_mcp_user()

    try:
        factory = get_session_factory()
        async with factory() as session:
            result = await svc_remove_from_cart(session, user_id=user.id, dish_id=dish_id.strip())
    except CommerceError as exc:
        _raise_tool_error(
            tool_name=tool_name,
            request_id=request_id,
            duration_ms=(time.perf_counter() - start) * 1000,
            code=exc.code,
            message=exc.message,
            category="not_found" if exc.status_code == 404 else "validation_error",
            retryable=False,
            details=exc.details,
        )
    except Exception:
        _raise_tool_error(
            tool_name=tool_name,
            request_id=request_id,
            duration_ms=(time.perf_counter() - start) * 1000,
            code="database_error",
            message="Unable to remove dish from cart right now.",
            category="transient_error",
            retryable=True,
        )

    _record_ok(tool_name, request_id, start)
    return result.model_dump(mode="json")


@mcp_server.tool(
    name="swap_cart_item",
    description=(
        "Atomically swap an existing dish in the user's cart for another validated dish. "
        "State-changing. Revalidates open restaurant, diet, allergens, and budget."
    ),
    annotations=ToolAnnotations(
        title="Swap Cart Item",
        readOnlyHint=False,
        destructiveHint=False,
        idempotentHint=False,
        openWorldHint=False,
    ),
)
async def swap_cart_item(
    old_dish_id: str,
    new_dish_id: str,
    quantity: int | None = None,
    budget_override_inr: int | None = None,
) -> dict[str, Any]:
    tool_name = "swap_cart_item"
    request_id = current_mcp_request_id()
    start = time.perf_counter()
    user = current_mcp_user()

    try:
        factory = get_session_factory()
        async with factory() as session:
            result = await svc_swap_cart_item(
                session,
                user_id=user.id,
                old_dish_id=old_dish_id.strip(),
                new_dish_id=new_dish_id.strip(),
                quantity=quantity,
                budget_override_inr=budget_override_inr,
            )
    except CommerceError as exc:
        _raise_tool_error(
            tool_name=tool_name,
            request_id=request_id,
            duration_ms=(time.perf_counter() - start) * 1000,
            code=exc.code,
            message=exc.message,
            category="guardrail_rejected" if exc.code.startswith("guardrail_") else "not_found",
            retryable=False,
            details=exc.details,
        )
    except Exception:
        _raise_tool_error(
            tool_name=tool_name,
            request_id=request_id,
            duration_ms=(time.perf_counter() - start) * 1000,
            code="database_error",
            message="Unable to swap cart item right now.",
            category="transient_error",
            retryable=True,
        )

    _record_ok(tool_name, request_id, start)
    return result.model_dump(mode="json")
