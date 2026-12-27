"""Phase 3 schema updates: diet vocabulary, order lifecycle, high-value confirmation, eval users.

Revision ID: 0002_phase3_auth_commerce
Revises: 0001_initial_schema
Create Date: 2026-12-21

Non-destructive migration: preserves all existing tables, catalog rows, and RLS policies.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0002_phase3_auth_commerce"
down_revision: str | None = "0001_initial_schema"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    # 1. Mark evaluation users cleanly
    op.add_column(
        "users",
        sa.Column("is_eval_user", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )

    # 2. Align profile diets with Phase 3 spec: veg, nonveg, jain, eggetarian
    op.execute("UPDATE public.profiles SET diet = 'eggetarian' WHERE diet = 'egg';")
    op.drop_constraint("ck_profiles_diet", "profiles", type_="check")
    op.create_check_constraint(
        "ck_profiles_diet",
        "profiles",
        "diet IN ('veg', 'nonveg', 'jain', 'eggetarian')",
    )

    # 3. Track explicit high-value (> INR 2000) confirmation separately from the flag
    op.add_column(
        "order_confirmations",
        sa.Column(
            "high_value_confirmed",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
    )
    op.add_column(
        "order_confirmations",
        sa.Column("high_value_confirmed_at", sa.DateTime(timezone=True), nullable=True),
    )

    # 4. Align order statuses with deterministic Phase 3 lifecycle and persisted timestamps
    op.execute(
        """
        UPDATE public.orders
        SET status = CASE status
            WHEN 'confirmed' THEN 'PLACED'
            WHEN 'preparing' THEN 'PREPARING'
            WHEN 'out_for_delivery' THEN 'OUT_FOR_DELIVERY'
            WHEN 'delivered' THEN 'DELIVERED'
            WHEN 'cancelled' THEN 'CANCELLED'
            ELSE status
        END;
        """
    )
    op.drop_constraint("ck_orders_status", "orders", type_="check")
    op.create_check_constraint(
        "ck_orders_status",
        "orders",
        "status IN ('PLACED', 'ACCEPTED', 'PREPARING', 'OUT_FOR_DELIVERY', 'DELIVERED', 'CANCELLED')",
    )
    op.alter_column("orders", "status", server_default="PLACED")
    op.add_column(
        "orders",
        sa.Column(
            "placed_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )
    op.add_column(
        "orders",
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "orders",
        sa.Column("cancellation_reason", sa.Text(), nullable=True),
    )


def downgrade() -> None:
    op.drop_column("orders", "cancellation_reason")
    op.drop_column("orders", "cancelled_at")
    op.drop_column("orders", "placed_at")
    op.drop_constraint("ck_orders_status", "orders", type_="check")
    op.execute(
        """
        UPDATE public.orders
        SET status = CASE status
            WHEN 'PLACED' THEN 'confirmed'
            WHEN 'ACCEPTED' THEN 'confirmed'
            WHEN 'PREPARING' THEN 'preparing'
            WHEN 'OUT_FOR_DELIVERY' THEN 'out_for_delivery'
            WHEN 'DELIVERED' THEN 'delivered'
            WHEN 'CANCELLED' THEN 'cancelled'
            ELSE 'confirmed'
        END;
        """
    )
    op.alter_column("orders", "status", server_default="confirmed")
    op.create_check_constraint(
        "ck_orders_status",
        "orders",
        "status IN ('confirmed', 'preparing', 'out_for_delivery', 'delivered', 'cancelled')",
    )

    op.drop_column("order_confirmations", "high_value_confirmed_at")
    op.drop_column("order_confirmations", "high_value_confirmed")

    op.execute("UPDATE public.profiles SET diet = 'egg' WHERE diet = 'eggetarian';")
    op.drop_constraint("ck_profiles_diet", "profiles", type_="check")
    op.create_check_constraint(
        "ck_profiles_diet",
        "profiles",
        "diet IN ('veg', 'jain', 'egg', 'nonveg')",
    )

    op.drop_column("users", "is_eval_user")
