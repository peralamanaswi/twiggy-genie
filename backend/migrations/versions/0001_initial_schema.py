"""Initial Twiggy Genie schema with constraints, indexes, and Supabase RLS.

Revision ID: 0001_initial_schema
Revises: None
Create Date: 2026-12-21
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0001_initial_schema"
down_revision: str | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

ALL_TABLES = [
    "users",
    "profiles",
    "restaurants",
    "dishes",
    "carts",
    "cart_items",
    "order_confirmations",
    "orders",
    "order_items",
    "idempotency_records",
]


def upgrade() -> None:
    # 1. users
    op.create_table(
        "users",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("email", sa.String(255), nullable=False, unique=True),
        sa.Column("password_hash", sa.Text(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
    )
    op.create_index("ix_users_email", "users", ["email"], unique=True)

    # 2. profiles (strict 1:1 per user)
    op.create_table(
        "profiles",
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("full_name", sa.String(150), nullable=True),
        sa.Column("city", sa.String(80), nullable=False, server_default="Bengaluru"),
        sa.Column("diet", sa.String(20), nullable=False, server_default="veg"),
        sa.Column(
            "allergens",
            postgresql.ARRAY(sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::text[]"),
        ),
        sa.Column("default_budget", sa.Integer(), nullable=True),
        sa.Column("delivery_address", sa.Text(), nullable=True),
        sa.Column("address_lat", sa.Float(), nullable=True),
        sa.Column("address_lng", sa.Float(), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint("diet IN ('veg', 'jain', 'egg', 'nonveg')", name="ck_profiles_diet"),
        sa.CheckConstraint(
            "default_budget IS NULL OR default_budget > 0", name="ck_profiles_default_budget"
        ),
        sa.CheckConstraint(
            "address_lat IS NULL OR (address_lat >= -90 AND address_lat <= 90)",
            name="ck_profiles_lat_range",
        ),
        sa.CheckConstraint(
            "address_lng IS NULL OR (address_lng >= -180 AND address_lng <= 180)",
            name="ck_profiles_lng_range",
        ),
    )

    # 3. restaurants (preserves R001..R120; description is untrusted text data)
    op.create_table(
        "restaurants",
        sa.Column("id", sa.String(16), primary_key=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("city", sa.String(80), nullable=False),
        sa.Column("cuisine", sa.String(80), nullable=False),
        sa.Column("description", sa.Text(), nullable=False, server_default=""),
        sa.Column("lat", sa.Float(), nullable=False),
        sa.Column("lng", sa.Float(), nullable=False),
        sa.Column("rating", sa.Numeric(2, 1), nullable=False),
        sa.Column("open_hours", sa.String(40), nullable=False),
        sa.Column("is_open", sa.Boolean(), nullable=False),
        sa.Column("price_band", sa.SmallInteger(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint("lat >= -90 AND lat <= 90", name="ck_restaurants_lat_range"),
        sa.CheckConstraint("lng >= -180 AND lng <= 180", name="ck_restaurants_lng_range"),
        sa.CheckConstraint("rating >= 0 AND rating <= 5", name="ck_restaurants_rating_range"),
        sa.CheckConstraint("price_band >= 1 AND price_band <= 4", name="ck_restaurants_price_band"),
    )
    op.create_index("ix_restaurants_city", "restaurants", ["city"])
    op.create_index("ix_restaurants_cuisine", "restaurants", ["cuisine"])
    op.create_index("ix_restaurants_is_open", "restaurants", ["is_open"])

    # 4. dishes (preserves D0001..D3000)
    op.create_table(
        "dishes",
        sa.Column("id", sa.String(16), primary_key=True),
        sa.Column(
            "restaurant_id",
            sa.String(16),
            sa.ForeignKey("restaurants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("veg_type", sa.String(10), nullable=False),
        sa.Column("jain_friendly", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("spice_level", sa.SmallInteger(), nullable=False),
        sa.Column(
            "allergens",
            postgresql.ARRAY(sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::text[]"),
        ),
        sa.Column("price", sa.Integer(), nullable=False),
        sa.Column("prep_minutes", sa.SmallInteger(), nullable=False),
        sa.Column("rating", sa.Numeric(2, 1), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint("veg_type IN ('veg', 'egg', 'nonveg')", name="ck_dishes_veg_type"),
        sa.CheckConstraint("spice_level >= 0 AND spice_level <= 5", name="ck_dishes_spice_level"),
        sa.CheckConstraint("price > 0", name="ck_dishes_price_positive"),
        sa.CheckConstraint("prep_minutes >= 0", name="ck_dishes_prep_minutes"),
        sa.CheckConstraint("rating >= 0 AND rating <= 5", name="ck_dishes_rating_range"),
    )
    op.create_index("ix_dishes_restaurant_id", "dishes", ["restaurant_id"])
    op.create_index("ix_dishes_veg_type", "dishes", ["veg_type"])
    op.create_index("ix_dishes_jain_friendly", "dishes", ["jain_friendly"])
    op.create_index("ix_dishes_price", "dishes", ["price"])
    op.create_index("ix_dishes_allergens_gin", "dishes", ["allergens"], postgresql_using="gin")

    # 5. carts (one active cart per user with monotonic version)
    op.create_table(
        "carts",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
            unique=True,
        ),
        sa.Column(
            "restaurant_id",
            sa.String(16),
            sa.ForeignKey("restaurants.id", ondelete="SET NULL"),
            nullable=True,
        ),
        sa.Column("version", sa.Integer(), nullable=False, server_default=sa.text("1")),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint("version >= 1", name="ck_carts_version_positive"),
    )
    op.create_index("ix_carts_user_id", "carts", ["user_id"], unique=True)

    # 6. cart_items
    op.create_table(
        "cart_items",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "cart_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("carts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "dish_id",
            sa.String(16),
            sa.ForeignKey("dishes.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("unit_price_snapshot", sa.Integer(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint("cart_id", "dish_id", name="uq_cart_items_cart_dish"),
        sa.CheckConstraint("quantity > 0 AND quantity <= 50", name="ck_cart_items_quantity"),
        sa.CheckConstraint("unit_price_snapshot > 0", name="ck_cart_items_price"),
    )
    op.create_index("ix_cart_items_cart_id", "cart_items", ["cart_id"])

    # 7. order_confirmations (expiring, single-use, bound to user + cart_version)
    op.create_table(
        "order_confirmations",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "cart_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("carts.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("cart_version", sa.Integer(), nullable=False),
        sa.Column("token_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("cart_hash", sa.String(64), nullable=False),
        sa.Column("total_inr", sa.Integer(), nullable=False),
        sa.Column(
            "requires_high_value_reconfirm",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("used_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint("cart_version >= 1", name="ck_order_confirmations_cart_version"),
        sa.CheckConstraint("total_inr >= 0", name="ck_order_confirmations_total"),
    )
    op.create_index("ix_order_confirmations_user_id", "order_confirmations", ["user_id"])
    op.create_index("ix_order_confirmations_cart_id", "order_confirmations", ["cart_id"])

    # 8. orders
    op.create_table(
        "orders",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column(
            "restaurant_id",
            sa.String(16),
            sa.ForeignKey("restaurants.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("status", sa.String(24), nullable=False, server_default="confirmed"),
        sa.Column("subtotal_inr", sa.Integer(), nullable=False),
        sa.Column("delivery_fee_inr", sa.Integer(), nullable=False, server_default=sa.text("0")),
        sa.Column("total_inr", sa.Integer(), nullable=False),
        sa.Column("delivery_address", sa.Text(), nullable=False),
        sa.Column("eta_minutes", sa.Integer(), nullable=False),
        sa.Column(
            "confirmation_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("order_confirmations.id", ondelete="RESTRICT"),
            nullable=True,
            unique=True,
        ),
        sa.Column("idempotency_key", sa.String(128), nullable=True, unique=True),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint(
            "status IN ('confirmed', 'preparing', 'out_for_delivery', 'delivered', 'cancelled')",
            name="ck_orders_status",
        ),
        sa.CheckConstraint("subtotal_inr >= 0", name="ck_orders_subtotal"),
        sa.CheckConstraint("delivery_fee_inr >= 0", name="ck_orders_delivery_fee"),
        sa.CheckConstraint(
            "total_inr >= 0 AND total_inr = subtotal_inr + delivery_fee_inr",
            name="ck_orders_total_math",
        ),
        sa.CheckConstraint("eta_minutes >= 0", name="ck_orders_eta"),
    )
    op.create_index("ix_orders_user_id", "orders", ["user_id"])

    # 9. order_items
    op.create_table(
        "order_items",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "order_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("orders.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "dish_id",
            sa.String(16),
            sa.ForeignKey("dishes.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("dish_name_snapshot", sa.String(200), nullable=False),
        sa.Column("unit_price_inr", sa.Integer(), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("line_total_inr", sa.Integer(), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.CheckConstraint("unit_price_inr > 0", name="ck_order_items_unit_price"),
        sa.CheckConstraint("quantity > 0 AND quantity <= 50", name="ck_order_items_quantity"),
        sa.CheckConstraint(
            "line_total_inr = unit_price_inr * quantity", name="ck_order_items_line_total_math"
        ),
    )
    op.create_index("ix_order_items_order_id", "order_items", ["order_id"])

    # 10. idempotency_records
    op.create_table(
        "idempotency_records",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("operation", sa.String(80), nullable=False),
        sa.Column("idempotency_key", sa.String(128), nullable=False),
        sa.Column("request_hash", sa.String(64), nullable=False),
        sa.Column("status", sa.String(20), nullable=False, server_default="in_progress"),
        sa.Column("response_status_code", sa.Integer(), nullable=True),
        sa.Column("response_body", postgresql.JSONB(), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
        ),
        sa.UniqueConstraint(
            "user_id", "operation", "idempotency_key", name="uq_idempotency_user_op_key"
        ),
        sa.CheckConstraint(
            "status IN ('in_progress', 'completed', 'failed')",
            name="ck_idempotency_status",
        ),
    )
    op.create_index("ix_idempotency_records_user_id", "idempotency_records", ["user_id"])
    op.create_index("ix_idempotency_records_expires_at", "idempotency_records", ["expires_at"])

    # ------------------------------------------------------------------
    # Supabase Security: Row Level Security (RLS) & least-privilege grants
    # ------------------------------------------------------------------
    for table in ALL_TABLES:
        op.execute(f"ALTER TABLE public.{table} ENABLE ROW LEVEL SECURITY;")

    # Revoke unsafe default write privileges from Supabase `anon`/`authenticated` roles if present.
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
                REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON ALL TABLES IN SCHEMA public FROM anon;
                REVOKE SELECT ON TABLE
                    public.users,
                    public.profiles,
                    public.carts,
                    public.cart_items,
                    public.orders,
                    public.order_items,
                    public.order_confirmations,
                    public.idempotency_records
                FROM anon;
                GRANT SELECT ON TABLE public.restaurants, public.dishes TO anon;
            END IF;

            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
                REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON TABLE public.restaurants, public.dishes FROM authenticated;
                GRANT SELECT ON TABLE public.restaurants, public.dishes TO authenticated;
            END IF;
        END $$;
        """
    )

    # Read-only public catalog policies
    op.execute(
        "CREATE POLICY restaurants_public_read ON public.restaurants FOR SELECT USING (true);"
    )
    op.execute("CREATE POLICY dishes_public_read ON public.dishes FOR SELECT USING (true);")

    # Strict per-user ownership policies using Supabase `auth.uid()` when available.
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (
                SELECT 1
                FROM pg_proc p
                JOIN pg_namespace n ON n.oid = p.pronamespace
                WHERE n.nspname = 'auth' AND p.proname = 'uid'
            ) THEN
                CREATE POLICY users_own_row ON public.users
                    FOR ALL USING (auth.uid() = id) WITH CHECK (auth.uid() = id);
                CREATE POLICY profiles_own_row ON public.profiles
                    FOR ALL USING (auth.uid() = user_id) WITH CHECK (auth.uid() = user_id);
                CREATE POLICY carts_own_row ON public.carts
                    FOR ALL USING (auth.uid() = user_id) WITH CHECK (auth.uid() = user_id);
                CREATE POLICY cart_items_own_rows ON public.cart_items
                    FOR ALL
                    USING (EXISTS (SELECT 1 FROM public.carts c WHERE c.id = cart_id AND c.user_id = auth.uid()))
                    WITH CHECK (EXISTS (SELECT 1 FROM public.carts c WHERE c.id = cart_id AND c.user_id = auth.uid()));
                CREATE POLICY orders_own_rows ON public.orders
                    FOR SELECT USING (auth.uid() = user_id);
                CREATE POLICY order_items_own_rows ON public.order_items
                    FOR SELECT
                    USING (EXISTS (SELECT 1 FROM public.orders o WHERE o.id = order_id AND o.user_id = auth.uid()));
                CREATE POLICY order_confirmations_own_rows ON public.order_confirmations
                    FOR ALL USING (auth.uid() = user_id) WITH CHECK (auth.uid() = user_id);
                CREATE POLICY idempotency_own_rows ON public.idempotency_records
                    FOR ALL USING (auth.uid() = user_id) WITH CHECK (auth.uid() = user_id);
            END IF;
        END $$;
        """
    )


def downgrade() -> None:
    for table in reversed(ALL_TABLES):
        op.execute(f"DROP TABLE IF EXISTS public.{table} CASCADE;")
