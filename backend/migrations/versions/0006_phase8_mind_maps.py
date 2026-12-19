"""Phase 8 study tool: saved mind maps as validated JSON graphs.

Revision ID: 0006_phase8_mind_maps
Revises: 0005_phase6_flashcards
Create Date: 2026-12-19
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0006_phase8_mind_maps"
down_revision: Union[str, None] = "0005_phase6_flashcards"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "mind_maps",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=False),
        sa.Column("document_id", sa.Uuid(), nullable=True),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("graph", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["document_id"], ["documents.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["owner_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_mind_maps_owner_created", "mind_maps", ["owner_id", "created_at"])


def downgrade() -> None:
    op.drop_index("ix_mind_maps_owner_created", table_name="mind_maps")
    op.drop_table("mind_maps")
