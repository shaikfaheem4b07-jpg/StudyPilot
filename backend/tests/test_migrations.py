"""Migrations must run up and down, and the vector column must match PGVECTOR_ENABLED."""
from __future__ import annotations

import os

from sqlalchemy import inspect, text

from app.config import pgvector_enabled_from_env
from app.db import make_engine
from tests.conftest import run_migrations

APP_TABLES = {
    "users",
    "profiles",
    "sessions",
    "subjects",
    "audit_logs",
    "embedding_spaces",
    "documents",
    "document_pages",
    "document_chunks",
    "chunk_vectors",
    "processing_jobs",
    "conversations",
    "conversation_documents",
    "messages",
}
PHASE2_TABLES = {
    "embedding_spaces",
    "documents",
    "document_pages",
    "document_chunks",
    "chunk_vectors",
    "processing_jobs",
    "conversations",
    "conversation_documents",
    "messages",
}


def _tables(url: str) -> set[str]:
    engine = make_engine(url)
    try:
        return set(inspect(engine).get_table_names())
    finally:
        engine.dispose()


def test_migrations_downgrade_to_base_and_upgrade_again(database_url):
    assert APP_TABLES <= _tables(database_url)
    try:
        run_migrations("downgrade", "base")
        remaining = _tables(database_url)
        assert not (APP_TABLES & remaining)
        assert "alembic_version" in remaining
    finally:
        run_migrations("upgrade", "head")
    assert APP_TABLES <= _tables(database_url)


def test_migrations_downgrade_one_revision_and_upgrade_again(database_url):
    try:
        run_migrations("downgrade", "-1")
        tables = _tables(database_url)
        assert not (PHASE2_TABLES & tables)
        assert {"users", "profiles", "sessions", "subjects", "audit_logs"} <= tables
    finally:
        run_migrations("upgrade", "head")
    assert APP_TABLES <= _tables(database_url)


def test_vector_column_matches_pgvector_setting(database_url):
    engine = make_engine(database_url)
    try:
        inspector = inspect(engine)
        columns = {column["name"]: column for column in inspector.get_columns("chunk_vectors")}
        assert "vector" in columns
        index_names = {index["name"] for index in inspector.get_indexes("chunk_vectors")}
        is_postgres = engine.dialect.name == "postgresql"
        use_pgvector = is_postgres and pgvector_enabled_from_env()
        column_type = str(columns["vector"]["type"]).upper()
        if use_pgvector:
            assert "VECTOR" in column_type
            assert "ix_chunk_vectors_vector_hnsw" in index_names
            with engine.connect() as connection:
                version = connection.execute(
                    text("SELECT extversion FROM pg_extension WHERE extname = 'vector'")
                ).scalar_one_or_none()
            assert version is not None
        else:
            assert "VECTOR" not in column_type
            assert "ix_chunk_vectors_vector_hnsw" not in index_names
            assert "JSON" in column_type or "TEXT" in column_type
    finally:
        engine.dispose()


def test_migration_matches_orm_metadata(database_url):
    """Every table and column in the ORM models exists after migrations."""
    from app.db import Base
    from app import models  # noqa: F401

    engine = make_engine(database_url)
    try:
        inspector = inspect(engine)
        for table_name in Base.metadata.tables:
            db_columns = {column["name"] for column in inspector.get_columns(table_name)}
            orm_columns = {column.name for column in Base.metadata.tables[table_name].columns}
            assert orm_columns <= db_columns, f"{table_name}: missing {orm_columns - db_columns}"
        assert os.environ.get("DATABASE_URL") == database_url
    finally:
        engine.dispose()
