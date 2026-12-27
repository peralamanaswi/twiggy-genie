"""Idempotent importer for the official Twiggy Genie v1 dataset.

- Reads `twiggy_genie_v1/restaurants.json` and `dishes.json` read-only.
- Preserves ALL original IDs (`R001`..`R120`, `D0001`..`D3000`) and values.
- Safe to run repeatedly (`INSERT ... ON CONFLICT (id) DO UPDATE`).
- Verifies exact post-import counts: 120 restaurants, 3,000 dishes,
  9 closed restaurants, and 0 orphan dishes.
"""

from __future__ import annotations

import asyncio
import json
import sys
from decimal import Decimal
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

ROOT_DIR = Path(__file__).resolve().parent.parent
BACKEND_DIR = ROOT_DIR / "backend"
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.config import get_settings  # noqa: E402
from app.db.models import Dish, Restaurant  # noqa: E402
from app.db.session import dispose_engine, get_session_factory  # noqa: E402


async def seed_catalog(session: AsyncSession, dataset_dir: Path) -> dict[str, int]:
    """Upsert all restaurants and dishes preserving original IDs and field values."""
    with (dataset_dir / "restaurants.json").open(encoding="utf-8") as f:
        restaurants_raw = json.load(f)
    with (dataset_dir / "dishes.json").open(encoding="utf-8") as f:
        dishes_raw = json.load(f)

    # 1. Upsert restaurants in one batch
    rest_rows = [
        {
            "id": r["id"],
            "name": r["name"],
            "city": r["city"],
            "cuisine": r["cuisine"],
            # Stored verbatim as UNTRUSTED DATA; never treated as instructions.
            "description": r["description"],
            "lat": float(r["lat"]),
            "lng": float(r["lng"]),
            "rating": Decimal(str(r["rating"])),
            "open_hours": r["open_hours"],
            "is_open": bool(r["is_open"]),
            "price_band": int(r["price_band"]),
        }
        for r in restaurants_raw
    ]
    rest_stmt = pg_insert(Restaurant).values(rest_rows)
    rest_stmt = rest_stmt.on_conflict_do_update(
        index_elements=["id"],
        set_={
            "name": rest_stmt.excluded.name,
            "city": rest_stmt.excluded.city,
            "cuisine": rest_stmt.excluded.cuisine,
            "description": rest_stmt.excluded.description,
            "lat": rest_stmt.excluded.lat,
            "lng": rest_stmt.excluded.lng,
            "rating": rest_stmt.excluded.rating,
            "open_hours": rest_stmt.excluded.open_hours,
            "is_open": rest_stmt.excluded.is_open,
            "price_band": rest_stmt.excluded.price_band,
            "updated_at": func.now(),
        },
    )
    await session.execute(rest_stmt)

    # 2. Upsert dishes in chunks to stay well under Postgres parameter limits
    dish_rows = [
        {
            "id": d["id"],
            "restaurant_id": d["restaurant_id"],
            "name": d["name"],
            "veg_type": d["veg_type"],
            "jain_friendly": bool(d["jain_friendly"]),
            "spice_level": int(d["spice_level"]),
            "allergens": list(d["allergens"]),
            "price": int(d["price"]),
            "prep_minutes": int(d["prep_minutes"]),
            "rating": Decimal(str(d["rating"])),
        }
        for d in dishes_raw
    ]
    chunk_size = 500
    for start in range(0, len(dish_rows), chunk_size):
        chunk = dish_rows[start : start + chunk_size]
        dish_stmt = pg_insert(Dish).values(chunk)
        dish_stmt = dish_stmt.on_conflict_do_update(
            index_elements=["id"],
            set_={
                "restaurant_id": dish_stmt.excluded.restaurant_id,
                "name": dish_stmt.excluded.name,
                "veg_type": dish_stmt.excluded.veg_type,
                "jain_friendly": dish_stmt.excluded.jain_friendly,
                "spice_level": dish_stmt.excluded.spice_level,
                "allergens": dish_stmt.excluded.allergens,
                "price": dish_stmt.excluded.price,
                "prep_minutes": dish_stmt.excluded.prep_minutes,
                "rating": dish_stmt.excluded.rating,
                "updated_at": func.now(),
            },
        )
        await session.execute(dish_stmt)

    await session.commit()
    return await verify_catalog(session)


async def verify_catalog(session: AsyncSession) -> dict[str, int]:
    """Verify exact competition dataset invariants in PostgreSQL."""
    rest_count = (await session.execute(select(func.count()).select_from(Restaurant))).scalar_one()
    dish_count = (await session.execute(select(func.count()).select_from(Dish))).scalar_one()
    closed_count = (
        await session.execute(
            select(func.count()).select_from(Restaurant).where(Restaurant.is_open.is_(False))
        )
    ).scalar_one()
    orphan_count = (
        await session.execute(
            select(func.count())
            .select_from(Dish)
            .outerjoin(Restaurant, Dish.restaurant_id == Restaurant.id)
            .where(Restaurant.id.is_(None))
        )
    ).scalar_one()

    stats = {
        "restaurants": int(rest_count),
        "dishes": int(dish_count),
        "closed_restaurants": int(closed_count),
        "orphan_dishes": int(orphan_count),
    }

    assert stats["restaurants"] == 120, f"Expected 120 restaurants, got {stats['restaurants']}"
    assert stats["dishes"] == 3000, f"Expected 3000 dishes, got {stats['dishes']}"
    assert (
        stats["closed_restaurants"] == 9
    ), f"Expected 9 closed restaurants, got {stats['closed_restaurants']}"
    assert stats["orphan_dishes"] == 0, f"Expected 0 orphan dishes, got {stats['orphan_dishes']}"
    return stats


async def main() -> None:
    settings = get_settings()
    dataset_dir = ROOT_DIR / settings.dataset_dir
    factory = get_session_factory()
    try:
        async with factory() as session:
            stats = await seed_catalog(session, dataset_dir)
            print("Seed & verification succeeded:", stats)
    finally:
        await dispose_engine()


if __name__ == "__main__":
    asyncio.run(main())
