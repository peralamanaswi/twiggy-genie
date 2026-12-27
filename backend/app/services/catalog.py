"""Reusable catalog search and menu retrieval services.

Security note:
- Restaurant `description` is intentionally EXCLUDED from API/AI responses so
  prompt injections in `R023`, `R058`, and `R118` never enter LLM context.
- Closed restaurants (`is_open = false`) are excluded from orderable results
  by default (`only_open=True`).
"""

from __future__ import annotations

from sqlalchemy import and_, func, not_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.models import Dish, Restaurant
from app.errors import NotFoundError
from app.schemas.commerce import DishOut, MenuResponse, RestaurantOut, RestaurantSearchResponse
from app.services.guardrails import (
    calculate_delivery_eta,
    find_allergen_conflicts,
    normalize_allergens,
    normalize_diet,
)


def _apply_diet_sql_filter(conditions: list, diet: str | None, jain_friendly: bool | None) -> None:
    if diet is not None:
        canonical = normalize_diet(diet)
        if canonical == "jain":
            conditions.append(Dish.veg_type == "veg")
            conditions.append(Dish.jain_friendly.is_(True))
        elif canonical == "veg":
            conditions.append(Dish.veg_type == "veg")
        elif canonical == "eggetarian":
            conditions.append(Dish.veg_type.in_(["veg", "egg"]))
    if jain_friendly is True:
        conditions.append(Dish.jain_friendly.is_(True))
    elif jain_friendly is False:
        conditions.append(Dish.jain_friendly.is_(False))


async def search_restaurants(
    session: AsyncSession,
    *,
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
    user_lat: float | None = None,
    user_lng: float | None = None,
    page: int = 1,
    page_size: int = 20,
) -> RestaurantSearchResponse:
    """Search restaurants with deterministic sorting, pagination, and ETA filtering."""
    page = max(1, page)
    page_size = max(1, min(100, page_size))

    rest_conditions = []
    if city:
        rest_conditions.append(func.lower(Restaurant.city) == city.strip().lower())
    if cuisine:
        rest_conditions.append(func.lower(Restaurant.cuisine) == cuisine.strip().lower())
    if min_rating is not None:
        rest_conditions.append(Restaurant.rating >= min_rating)
    if only_open:
        rest_conditions.append(Restaurant.is_open.is_(True))

    dish_conditions = [Dish.restaurant_id == Restaurant.id]
    _apply_diet_sql_filter(dish_conditions, diet, jain_friendly)
    if max_spice_level is not None:
        dish_conditions.append(Dish.spice_level <= max_spice_level)
    if max_price is not None:
        dish_conditions.append(Dish.price <= max_price)
    blocked_allergens = normalize_allergens(exclude_allergens)
    if blocked_allergens:
        dish_conditions.append(not_(Dish.allergens.overlap(blocked_allergens)))

    stmt = select(Restaurant)
    if rest_conditions:
        stmt = stmt.where(and_(*rest_conditions))

    has_dish_filters = len(dish_conditions) > 1
    if has_dish_filters:
        dish_exists = select(Dish.id).where(and_(*dish_conditions)).exists()
        stmt = stmt.where(dish_exists)

    # Compute minimum prep_minutes per restaurant for ETA estimation.
    prep_subq = (
        select(Dish.restaurant_id, func.min(Dish.prep_minutes).label("min_prep"))
        .group_by(Dish.restaurant_id)
        .subquery()
    )
    rows = (
        await session.execute(
            stmt.outerjoin(prep_subq, prep_subq.c.restaurant_id == Restaurant.id)
            .add_columns(prep_subq.c.min_prep)
            .order_by(Restaurant.rating.desc(), Restaurant.id.asc())
        )
    ).all()

    results: list[RestaurantOut] = []
    for rest, min_prep in rows:
        eta, dist_km = calculate_delivery_eta(
            prep_minutes=int(min_prep or 15),
            restaurant_lat=rest.lat,
            restaurant_lng=rest.lng,
            user_lat=user_lat,
            user_lng=user_lng,
            city=city or rest.city,
        )
        # If user coordinates belong to a different city (>100 km away), fall back
        # to the restaurant's own city centroid so cross-city browsing shows realistic
        # local ETAs instead of clamping inter-city travel to 130 min.
        if dist_km is not None and dist_km > 100.0:
            eta, dist_km = calculate_delivery_eta(
                prep_minutes=int(min_prep or 15),
                restaurant_lat=rest.lat,
                restaurant_lng=rest.lng,
                user_lat=None,
                user_lng=None,
                city=rest.city,
            )
        if max_eta_minutes is not None and eta > max_eta_minutes:
            continue
        results.append(
            RestaurantOut(
                id=rest.id,
                name=rest.name,
                city=rest.city,
                cuisine=rest.cuisine,
                lat=rest.lat,
                lng=rest.lng,
                rating=float(rest.rating),
                open_hours=rest.open_hours,
                is_open=rest.is_open,
                price_band=rest.price_band,
                distance_km=dist_km,
                estimated_eta_minutes=eta,
            )
        )

    total = len(results)
    start = (page - 1) * page_size
    return RestaurantSearchResponse(
        items=results[start : start + page_size],
        total=total,
        page=page,
        page_size=page_size,
    )


async def get_menu(
    session: AsyncSession,
    *,
    restaurant_id: str,
    diet: str | None = None,
    jain_friendly: bool | None = None,
    exclude_allergens: list[str] | None = None,
    max_spice_level: int | None = None,
    max_price: int | None = None,
    min_rating: float | None = None,
    max_eta_minutes: int | None = None,
    user_lat: float | None = None,
    user_lng: float | None = None,
    user_city: str | None = None,
    page: int = 1,
    page_size: int = 50,
) -> MenuResponse:
    """Retrieve a restaurant's menu with optional safety filters and per-dish ETAs."""
    page = max(1, page)
    page_size = max(1, min(100, page_size))

    rest = await session.get(Restaurant, restaurant_id)
    if rest is None:
        raise NotFoundError(f"Restaurant '{restaurant_id}' not found.")

    conditions = [Dish.restaurant_id == restaurant_id]
    _apply_diet_sql_filter(conditions, diet, jain_friendly)
    if max_spice_level is not None:
        conditions.append(Dish.spice_level <= max_spice_level)
    if max_price is not None:
        conditions.append(Dish.price <= max_price)
    if min_rating is not None:
        conditions.append(Dish.rating >= min_rating)

    blocked = normalize_allergens(exclude_allergens)
    dishes = list(
        (
            await session.execute(
                select(Dish)
                .where(and_(*conditions))
                .order_by(Dish.rating.desc(), Dish.price.asc(), Dish.id.asc())
            )
        )
        .scalars()
        .all()
    )

    filtered: list[DishOut] = []
    min_eta: int | None = None
    rest_dist_km: float | None = None
    for d in dishes:
        if blocked and find_allergen_conflicts(blocked, list(d.allergens or [])):
            continue
        eta, dist_km = calculate_delivery_eta(
            prep_minutes=d.prep_minutes,
            restaurant_lat=rest.lat,
            restaurant_lng=rest.lng,
            user_lat=user_lat,
            user_lng=user_lng,
            city=user_city or rest.city,
        )
        rest_dist_km = dist_km
        if max_eta_minutes is not None and eta > max_eta_minutes:
            continue
        if min_eta is None or eta < min_eta:
            min_eta = eta
        filtered.append(
            DishOut(
                id=d.id,
                restaurant_id=d.restaurant_id,
                name=d.name,
                veg_type=d.veg_type,  # type: ignore[arg-type]
                jain_friendly=d.jain_friendly,
                spice_level=d.spice_level,
                allergens=list(d.allergens or []),
                price=d.price,
                prep_minutes=d.prep_minutes,
                rating=float(d.rating),
                eta_minutes=eta,
            )
        )

    total = len(filtered)
    start = (page - 1) * page_size
    if rest_dist_km is None:
        min_eta, rest_dist_km = calculate_delivery_eta(
            prep_minutes=15,
            restaurant_lat=rest.lat,
            restaurant_lng=rest.lng,
            user_lat=user_lat,
            user_lng=user_lng,
            city=user_city or rest.city,
        )

    return MenuResponse(
        restaurant=RestaurantOut(
            id=rest.id,
            name=rest.name,
            city=rest.city,
            cuisine=rest.cuisine,
            lat=rest.lat,
            lng=rest.lng,
            rating=float(rest.rating),
            open_hours=rest.open_hours,
            is_open=rest.is_open,
            price_band=rest.price_band,
            distance_km=rest_dist_km,
            estimated_eta_minutes=min_eta,
        ),
        dishes=filtered[start : start + page_size],
        total=total,
        page=page,
        page_size=page_size,
    )
