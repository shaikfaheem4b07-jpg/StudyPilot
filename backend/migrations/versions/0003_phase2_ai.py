"""Phase 2 provider-agnostic AI layer: encrypted provider profiles, ai_runs,
multi-dimension vector tables, re-embed job params, document embedding info.

The old single `chunk_vectors` table (384 dims) is replaced by
`chunk_vectors_384 ... chunk_vectors_3072`. Existing rows are copied into the
384 table; downgrade copies the 384 rows back (vectors in other dimensions are
lost on downgrade because the old schema has no table for them).

Revision ID: 0003_phase2_ai
Revises: 0002_phase1_documents_rag
Create Date: 2026-12-19
"""
from __future__ import annotations

import os
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0003_phase2_ai"
down_revision: Union[str, None] = "0002_phase1_documents_rag"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

DIMS = (384, 768, 1024, 1536, 3072)
INDEXED = (384, 768, 1024, 1536)


def _pgvector_enabled() -> bool:
    return os.environ.get("PGVECTOR_ENABLED", "false").strip().lower() in {"1", "true", "yes", "on"}


def _column_udt(bind, table: str, column: str) -> str | None:
    if bind.dialect.name != "postgresql":
        return None
    row = bind.execute(
        sa.text(
            "SELECT udt_name FROM information_schema.columns WHERE table_name = :t AND column_name = :c"
        ),
        {"t": table, "c": column},
    ).first()
    return row[0] if row else None


def upgrade() -> None:
    bind = op.get_bind()
    use_pgvector = bind.dialect.name == "postgresql" and _pgvector_enabled()

    op.create_table(
        "ai_provider_profiles",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=True),
        sa.Column("label", sa.String(length=80), nullable=False),
        sa.Column("adapter", sa.String(length=40), nullable=False),
        sa.Column("base_url", sa.String(length=500), nullable=True),
        sa.Column("chat_model", sa.String(length=120), nullable=True),
        sa.Column("embedding_model", sa.String(length=120), nullable=True),
        sa.Column("embedding_dim", sa.Integer(), nullable=True),
        sa.Column("key_ciphertext", sa.Text(), nullable=True),
        sa.Column("key_last4", sa.String(length=4), nullable=True),
        sa.Column("key_id", sa.String(length=40), nullable=True),
        sa.Column("extra", sa.JSON(), nullable=True),
        sa.Column("is_default", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.Column("updated_at", sa.DateTime(), nullable=False),
        sa.CheckConstraint(
            "chat_model IS NOT NULL OR embedding_model IS NOT NULL", name="ck_ai_profiles_has_model"
        ),
        sa.CheckConstraint(
            "embedding_dim IS NULL OR embedding_dim > 0", name="ck_ai_profiles_embedding_dim"
        ),
        sa.ForeignKeyConstraint(["owner_id"], ["users.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_ai_provider_profiles_owner_created", "ai_provider_profiles", ["owner_id", "created_at"])

    op.create_table(
        "ai_runs",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("owner_id", sa.Uuid(), nullable=True),
        sa.Column("profile_id", sa.Uuid(), nullable=True),
        sa.Column("request_id", sa.String(length=64), nullable=True),
        sa.Column("kind", sa.String(length=20), nullable=False),
        sa.Column("adapter", sa.String(length=40), nullable=False),
        sa.Column("model", sa.String(length=120), nullable=True),
        sa.Column("status", sa.String(length=12), nullable=False),
        sa.Column("error_code", sa.String(length=40), nullable=True),
        sa.Column("prompt_tokens", sa.Integer(), nullable=True),
        sa.Column("completion_tokens", sa.Integer(), nullable=True),
        sa.Column("total_tokens", sa.Integer(), nullable=True),
        sa.Column("estimated_cost_usd", sa.Numeric(12, 6), nullable=True),
        sa.Column("cost_known", sa.Boolean(), nullable=False),
        sa.Column("latency_ms", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=False),
        sa.ForeignKeyConstraint(["owner_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["profile_id"], ["ai_provider_profiles.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_ai_runs_owner_created", "ai_runs", ["owner_id", "created_at"])
    op.create_index("ix_ai_runs_profile_id", "ai_runs", ["profile_id"])

    with op.batch_alter_table("embedding_spaces") as batch:
        batch.add_column(sa.Column("profile_id", sa.Uuid(), nullable=True))
        batch.create_foreign_key(
            "fk_embedding_spaces_profile_id",
            "ai_provider_profiles",
            ["profile_id"],
            ["id"],
            ondelete="SET NULL",
        )
        batch.create_index("ix_embedding_spaces_profile_id", ["profile_id"])

    op.add_column("documents", sa.Column("embedding_model", sa.String(length=120), nullable=True))
    op.add_column("documents", sa.Column("embedding_dim", sa.Integer(), nullable=True))
    op.add_column("processing_jobs", sa.Column("params", sa.JSON(), nullable=True))

    if use_pgvector:
        from pgvector.sqlalchemy import Vector

    for dim in DIMS:
        table = f"chunk_vectors_{dim}"
        vector_type = Vector(dim) if use_pgvector else sa.JSON()
        op.create_table(
            table,
            sa.Column("chunk_id", sa.Uuid(), nullable=False),
            sa.Column("space_id", sa.Uuid(), nullable=False),
            sa.Column("vector", vector_type, nullable=False),
            sa.ForeignKeyConstraint(["chunk_id"], ["document_chunks.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["space_id"], ["embedding_spaces.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("chunk_id"),
        )
        op.create_index(f"ix_chunk_vectors_{dim}_space_id", table, ["space_id"])
        if use_pgvector and dim in INDEXED:
            op.create_index(
                f"ix_chunk_vectors_{dim}_vector_hnsw",
                table,
                ["vector"],
                postgresql_using="hnsw",
                postgresql_ops={"vector": "vector_cosine_ops"},
            )

    # Copy existing 384-dimension vectors into the new dimension table.
    old_type = _column_udt(bind, "chunk_vectors", "vector")
    if bind.dialect.name == "postgresql" and old_type in ("json", "jsonb") and use_pgvector:
        op.execute(
            "INSERT INTO chunk_vectors_384 (chunk_id, space_id, vector) "
            "SELECT chunk_id, space_id, CAST(vector::text AS vector) FROM chunk_vectors"
        )
    elif bind.dialect.name == "postgresql" and old_type == "vector" and not use_pgvector:
        op.execute(
            "INSERT INTO chunk_vectors_384 (chunk_id, space_id, vector) "
            "SELECT chunk_id, space_id, CAST(vector::text AS json) FROM chunk_vectors"
        )
    else:
        op.execute(
            "INSERT INTO chunk_vectors_384 (chunk_id, space_id, vector) "
            "SELECT chunk_id, space_id, vector FROM chunk_vectors"
        )

    op.execute(
        "UPDATE documents SET "
        "embedding_model = (SELECT model FROM embedding_spaces WHERE embedding_spaces.id = documents.embedding_space_id), "
        "embedding_dim = (SELECT dim FROM embedding_spaces WHERE embedding_spaces.id = documents.embedding_space_id) "
        "WHERE embedding_space_id IS NOT NULL"
    )

    op.drop_index("ix_chunk_vectors_vector_hnsw", table_name="chunk_vectors", if_exists=True)
    op.drop_index("ix_chunk_vectors_space_id", table_name="chunk_vectors")
    op.drop_table("chunk_vectors")


def downgrade() -> None:
    bind = op.get_bind()
    use_pgvector = bind.dialect.name == "postgresql" and _pgvector_enabled()

    if use_pgvector:
        from pgvector.sqlalchemy import Vector

        vector_type = Vector(384)
    else:
        vector_type = sa.JSON()

    op.create_table(
        "chunk_vectors",
        sa.Column("chunk_id", sa.Uuid(), nullable=False),
        sa.Column("space_id", sa.Uuid(), nullable=False),
        sa.Column("vector", vector_type, nullable=False),
        sa.ForeignKeyConstraint(["chunk_id"], ["document_chunks.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["space_id"], ["embedding_spaces.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("chunk_id"),
    )
    op.create_index("ix_chunk_vectors_space_id", "chunk_vectors", ["space_id"])
    if use_pgvector:
        op.create_index(
            "ix_chunk_vectors_vector_hnsw",
            "chunk_vectors",
            ["vector"],
            postgresql_using="hnsw",
            postgresql_ops={"vector": "vector_cosine_ops"},
        )

    source_type = _column_udt(bind, "chunk_vectors_384", "vector")
    if bind.dialect.name == "postgresql" and source_type == "vector" and not use_pgvector:
        op.execute(
            "INSERT INTO chunk_vectors (chunk_id, space_id, vector) "
            "SELECT chunk_id, space_id, CAST(vector::text AS json) FROM chunk_vectors_384"
        )
    elif bind.dialect.name == "postgresql" and source_type in ("json", "jsonb") and use_pgvector:
        op.execute(
            "INSERT INTO chunk_vectors (chunk_id, space_id, vector) "
            "SELECT chunk_id, space_id, CAST(vector::text AS vector) FROM chunk_vectors_384"
        )
    else:
        op.execute(
            "INSERT INTO chunk_vectors (chunk_id, space_id, vector) "
            "SELECT chunk_id, space_id, vector FROM chunk_vectors_384"
        )

    # Non-384 vectors cannot exist in the old schema; this drops them.
    for dim in reversed(DIMS):
        op.drop_table(f"chunk_vectors_{dim}")

    op.drop_column("processing_jobs", "params")
    op.drop_column("documents", "embedding_dim")
    op.drop_column("documents", "embedding_model")

    with op.batch_alter_table("embedding_spaces") as batch:
        batch.drop_index("ix_embedding_spaces_profile_id")
        batch.drop_constraint("fk_embedding_spaces_profile_id", type_="foreignkey")
        batch.drop_column("profile_id")

    op.drop_index("ix_ai_runs_profile_id", table_name="ai_runs")
    op.drop_index("ix_ai_runs_owner_created", table_name="ai_runs")
    op.drop_table("ai_runs")
    op.drop_index("ix_ai_provider_profiles_owner_created", table_name="ai_provider_profiles")
    op.drop_table("ai_provider_profiles")
