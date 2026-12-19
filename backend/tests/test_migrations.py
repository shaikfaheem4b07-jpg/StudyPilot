"""Migrations must run up and down, and vector columns must match PGVECTOR_ENABLED."""
from __future__ import annotations

import os

from sqlalchemy import inspect, text

from app.config import pgvector_enabled_from_env
from app.db import make_engine
from tests.conftest import run_migrations

PHASE2_TABLES = {
    "ai_provider_profiles",
    "ai_runs",
    "embedding_spaces",
    "documents",
    "document_pages",
    "document_chunks",
    "chunk_vectors_384",
    "chunk_vectors_768",
    "chunk_vectors_1024",
    "chunk_vectors_1536",
    "chunk_vectors_3072",
    "processing_jobs",
    "conversations",
    "conversation_documents",
    "messages",
}
PHASE1_TABLES = {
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
PHASE5_TABLES = {
    "quizzes",
    "quiz_questions",
    "quiz_attempts",
    "quiz_answers",
}
PHASE6_TABLES = {
    "flashcard_decks",
    "flashcards",
    "flashcard_reviews",
}
PHASE8_TABLES = {"mind_maps"}
APP_TABLES = (
    {"users", "profiles", "sessions", "subjects", "audit_logs"}
    | PHASE2_TABLES
    | PHASE5_TABLES
    | PHASE6_TABLES
    | PHASE8_TABLES
)
DIMS = (384, 768, 1024, 1536, 3072)
INDEXED = (384, 768, 1024, 1536)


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
    """One step down from head removes only the Phase 8 mind map table."""
    try:
        run_migrations("downgrade", "-1")
        tables = _tables(database_url)
        assert not (PHASE8_TABLES & tables)
        assert PHASE6_TABLES <= tables
        assert PHASE5_TABLES <= tables
        assert PHASE2_TABLES <= tables
        assert "chunk_vectors" not in tables
    finally:
        run_migrations("upgrade", "head")
    assert APP_TABLES <= _tables(database_url)
    assert "chunk_vectors" not in _tables(database_url)


def test_migrations_downgrade_two_revisions_and_upgrade_again(database_url):
    """Two steps down removes the Phase 6 and Phase 8 tables and keeps Phase 5."""
    try:
        run_migrations("downgrade", "-2")
        tables = _tables(database_url)
        assert not (PHASE6_TABLES & tables)
        assert not (PHASE8_TABLES & tables)
        assert PHASE5_TABLES <= tables
        assert PHASE2_TABLES <= tables
        assert "chunk_vectors" not in tables
    finally:
        run_migrations("upgrade", "head")
    assert APP_TABLES <= _tables(database_url)


def test_migrations_downgrade_three_revisions_keeps_phase2(database_url):
    """Three steps down removes Phase 5, Phase 6 and Phase 8 and keeps Phase 2."""
    try:
        run_migrations("downgrade", "-3")
        tables = _tables(database_url)
        assert not (PHASE5_TABLES & tables)
        assert not (PHASE6_TABLES & tables)
        assert not (PHASE8_TABLES & tables)
        assert PHASE2_TABLES <= tables
        assert "chunk_vectors" not in tables
    finally:
        run_migrations("upgrade", "head")
    assert APP_TABLES <= _tables(database_url)


def test_migrations_downgrade_four_revisions_restores_phase1_vectors(database_url):
    """Four steps down lands on Phase 1: the old chunk_vectors table is back and
    the Phase 2, Phase 5, Phase 6 and Phase 8 tables are gone."""
    try:
        run_migrations("downgrade", "-4")
        tables = _tables(database_url)
        assert not (PHASE2_TABLES - PHASE1_TABLES) & tables
        assert not (PHASE5_TABLES & tables)
        assert not (PHASE6_TABLES & tables)
        assert not (PHASE8_TABLES & tables)
        assert "chunk_vectors" in tables
        assert "ai_provider_profiles" not in tables
        assert "ai_runs" not in tables
        assert {"users", "profiles", "sessions", "subjects", "audit_logs"} <= tables
        assert PHASE1_TABLES <= tables
    finally:
        run_migrations("upgrade", "head")
    assert APP_TABLES <= _tables(database_url)
    assert "chunk_vectors" not in _tables(database_url)


def test_vector_tables_match_pgvector_setting(database_url):
    engine = make_engine(database_url)
    is_postgres = engine.dialect.name == "postgresql"
    use_pgvector = is_postgres and pgvector_enabled_from_env()
    try:
        inspector = inspect(engine)
        for dim in DIMS:
            table = f"chunk_vectors_{dim}"
            columns = {column["name"]: column for column in inspector.get_columns(table)}
            assert "vector" in columns
            index_names = {index["name"] for index in inspector.get_indexes(table)}
            assert f"ix_chunk_vectors_{dim}_space_id" in index_names
            hnsw = f"ix_chunk_vectors_{dim}_vector_hnsw"
            column_type = str(columns["vector"]["type"]).upper()
            if use_pgvector:
                assert "VECTOR" in column_type
                assert f"({dim})" in str(columns["vector"]["type"])
                if dim in INDEXED:
                    assert hnsw in index_names
                else:
                    # pgvector 0.6 has no halfvec; 3072 dims exceed the HNSW limit.
                    assert hnsw not in index_names
            else:
                assert "VECTOR" not in column_type
                assert hnsw not in index_names
                assert "JSON" in column_type or "TEXT" in column_type
        if use_pgvector:
            with engine.connect() as connection:
                version = connection.execute(
                    text("SELECT extversion FROM pg_extension WHERE extname = 'vector'")
                ).scalar_one_or_none()
            assert version is not None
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
