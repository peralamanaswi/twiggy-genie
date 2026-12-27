"""Phase 6 migration: user_memories table for user-controlled Genie Memory.

Revision ID: 0004_phase6_genie_memory
Revises: 0003_phase5_chat_approvals
Create Date: 2026-12-27

Non-destructive migration preserving all existing tables, catalog rows, and RLS policies.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0004_phase6_genie_memory"
down_revision: str | None = "0003_phase5_chat_approvals"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "user_memories",
        sa.Column(
            "user_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "personalization_enabled",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
        sa.Column(
            "favorite_cuisines",
            postgresql.ARRAY(sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::text[]"),
        ),
        sa.Column(
            "favorite_restaurant_ids",
            postgresql.ARRAY(sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::text[]"),
        ),
        sa.Column(
            "favorite_dish_ids",
            postgresql.ARRAY(sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::text[]"),
        ),
        sa.Column(
            "disliked_terms",
            postgresql.ARRAY(sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::text[]"),
        ),
        sa.Column("preferred_spice_level", sa.SmallInteger(), nullable=True),
        sa.Column("preferred_min_price", sa.Integer(), nullable=True),
        sa.Column("preferred_max_price", sa.Integer(), nullable=True),
        sa.Column("typical_notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint(
            "preferred_spice_level IS NULL OR (preferred_spice_level >= 0 AND preferred_spice_level <= 5)",
            name="ck_user_memories_spice",
        ),
        sa.CheckConstraint(
            "preferred_min_price IS NULL OR preferred_min_price > 0",
            name="ck_user_memories_min_price",
        ),
        sa.CheckConstraint(
            "preferred_max_price IS NULL OR preferred_max_price > 0",
            name="ck_user_memories_max_price",
        ),
    )

    op.execute("ALTER TABLE public.user_memories ENABLE ROW LEVEL SECURITY;")
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
                REVOKE ALL ON TABLE public.user_memories FROM anon;
            END IF;
            IF EXISTS (
                SELECT 1 FROM pg_proc p
                JOIN pg_namespace n ON n.oid = p.pronamespace
                WHERE n.nspname = 'auth' AND p.proname = 'uid'
            ) THEN
                CREATE POLICY user_memories_own_row ON public.user_memories
                    FOR ALL USING (auth.uid() = user_id) WITH CHECK (auth.uid() = user_id);
            END IF;
        END $$;
        """
    )


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS public.user_memories CASCADE;")
