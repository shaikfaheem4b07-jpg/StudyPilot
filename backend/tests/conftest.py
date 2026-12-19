"""Shared pytest fixtures.

Test database selection:
  * default: fresh SQLite file per test session
  * TEST_DATABASE_URL=postgresql+psycopg://...  -> PostgreSQL
PGVECTOR_ENABLED=true switches the PostgreSQL run to the pgvector column and
HNSW index (read from the environment by the app and migrations).
"""
from __future__ import annotations

import io
import os
import uuid
from dataclasses import dataclass
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from pypdf import PdfReader, PdfWriter
from reportlab.pdfgen import canvas as pdf_canvas
from sqlalchemy import delete, text
from sqlalchemy.orm import Session

BACKEND_DIR = Path(__file__).resolve().parents[1]
os.environ.setdefault("APP_ENV", "test")
os.environ.setdefault("PGVECTOR_ENABLED", "false")
os.environ.setdefault("SESSION_COOKIE_SECURE", "false")
os.environ.setdefault("APP_ENCRYPTION_KEY", "unit-test-encryption-key")

from app.config import Settings  # noqa: E402
from app.db import Base, make_engine  # noqa: E402
from app.main import create_app  # noqa: E402
from app import models  # noqa: E402,F401

ORIGIN = "http://testserver"


def alembic_config() -> Config:
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "migrations"))
    return config


def run_migrations(action: str, revision: str = "head") -> None:
    config = alembic_config()
    if action == "upgrade":
        command.upgrade(config, revision)
    elif action == "downgrade":
        command.downgrade(config, revision)
    else:  # pragma: no cover
        raise ValueError(action)


def reset_postgres(url: str) -> None:
    engine = make_engine(url)
    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA IF EXISTS public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))
    engine.dispose()


@pytest.fixture(scope="session")
def database_url(tmp_path_factory) -> str:
    env_url = os.environ.get("TEST_DATABASE_URL")
    if env_url:
        reset_postgres(env_url)
        url = env_url
    else:
        db_path = tmp_path_factory.mktemp("db") / "studypilot_test.sqlite3"
        url = f"sqlite:///{db_path}"
    os.environ["DATABASE_URL"] = url
    run_migrations("upgrade", "head")
    return url


def _clean_tables(url: str) -> None:
    engine = make_engine(url)
    with engine.begin() as conn:
        for table in reversed(Base.metadata.sorted_tables):
            conn.execute(delete(table))
    engine.dispose()


@pytest.fixture(autouse=True)
def _clean_database_after_test(database_url):
    yield
    _clean_tables(database_url)


@pytest.fixture
def app_factory(database_url, tmp_path, monkeypatch):
    engines = []

    def _make(_ai_transport=None, **env_overrides) -> object:
        monkeypatch.setenv("DATABASE_URL", database_url)
        monkeypatch.setenv("APP_ENV", "test")
        monkeypatch.setenv("UPLOAD_DIR", str(tmp_path / "uploads"))
        monkeypatch.setenv("APP_ENCRYPTION_KEY", "unit-test-encryption-key")
        for key, value in env_overrides.items():
            monkeypatch.setenv(key.upper(), str(value))
        settings = Settings()
        app = create_app(settings, ai_transport=_ai_transport)
        engines.append(app.state.engine)
        return app

    yield _make
    for engine in engines:
        engine.dispose()


@pytest.fixture
def app(app_factory):
    return app_factory()


@pytest.fixture
def client(app):
    test_client = TestClient(app, base_url=ORIGIN, raise_server_exceptions=False)
    test_client.headers.update({"Origin": ORIGIN})
    return test_client


@pytest.fixture
def db_session(database_url):
    engine = make_engine(database_url)
    with Session(engine) as session:
        yield session
    engine.dispose()


# ---------- helpers ----------


def make_pdf(pages: list[str | None]) -> bytes:
    """Build a PDF where each entry is one page of text (None = blank page)."""
    buffer = io.BytesIO()
    pdf = pdf_canvas.Canvas(buffer, pagesize=(612, 792))
    for content in pages:
        if content:
            y = 760
            for raw_line in content.split("\n"):
                pdf.drawString(40, y, raw_line)
                y -= 16
        pdf.showPage()
    pdf.save()
    return buffer.getvalue()


def encrypt_pdf(data: bytes, password: str = "secret") -> bytes:
    reader = PdfReader(io.BytesIO(data))
    writer = PdfWriter()
    for page in reader.pages:
        writer.add_page(page)
    writer.encrypt(password)
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


@dataclass
class RegisteredUser:
    email: str
    password: str
    id: str
    client: TestClient


def register_user(client: TestClient, email: str | None = None, password: str = "correct-horse-9") -> RegisteredUser:
    email = email or f"user-{uuid.uuid4().hex[:10]}@example.com"
    response = client.post(
        "/api/v1/auth/register",
        json={"email": email, "password": password, "display_name": "Test Student"},
    )
    assert response.status_code == 201, response.text
    return RegisteredUser(email=email, password=password, id=response.json()["id"], client=client)


def new_client(app) -> TestClient:
    client = TestClient(app, base_url=ORIGIN, raise_server_exceptions=False)
    client.headers.update({"Origin": ORIGIN})
    return client


def upload_pdf(client: TestClient, pdf_bytes: bytes, filename: str = "notes.pdf", **data):
    return client.post(
        "/api/v1/documents",
        files={"file": (filename, pdf_bytes, "application/pdf")},
        data=data,
    )


SAMPLE_PAGES = [
    "Operating System Scheduling\n"
    "A process scheduler decides which ready process gets the CPU next. "
    "Round robin scheduling gives each process a fixed time slice called a quantum. "
    "When the quantum expires the process moves to the back of the ready queue.",
    "Virtual Memory and Paging\n"
    "Virtual memory lets a process use more memory than the physical RAM. "
    "Pages are fixed size blocks of virtual memory. The page table maps virtual pages to physical frames. "
    "The least recently used page replacement policy evicts the page that was not used for the longest time.",
    "File Systems\n"
    "A file system organizes files into directories and tracks free disk blocks. "
    "An inode stores the metadata of a file, including its size and block locations.",
]
