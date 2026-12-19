#!/usr/bin/env python3
"""Run the backend test suite on three configurations:

1. SQLite (default development database)
2. PostgreSQL 16, JSON vector fallback (PGVECTOR_ENABLED=false)
3. PostgreSQL 16 + pgvector with HNSW index (PGVECTOR_ENABLED=true)

PostgreSQL comes from the `pgserver` dev dependency (bundled binaries), so no
system PostgreSQL or Docker is needed. Usage:

    ../.venv/bin/python scripts/test_matrix.py
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
from pathlib import Path

import pgserver
import psycopg

BACKEND_DIR = Path(__file__).resolve().parents[1]
PYTHON = sys.executable


def run_pytest(label: str, env_overrides: dict[str, str | None]) -> bool:
    env = os.environ.copy()
    for key, value in env_overrides.items():
        if value is None:
            env.pop(key, None)
        else:
            env[key] = value
    print(f"\n=== {label} ===", flush=True)
    result = subprocess.run([PYTHON, "-m", "pytest", "-q"], cwd=BACKEND_DIR, env=env)
    ok = result.returncode == 0
    print(f"=== {label}: {'PASSED' if ok else 'FAILED'} (exit {result.returncode}) ===", flush=True)
    return ok


def main() -> int:
    results: dict[str, bool] = {}
    results["SQLite"] = run_pytest(
        "SQLite",
        {"TEST_DATABASE_URL": None, "PGVECTOR_ENABLED": "false", "DATABASE_URL": None},
    )

    pgdata = tempfile.mkdtemp(prefix="studypilot_pg_", dir="/tmp")
    server = pgserver.get_server(pgdata, cleanup_mode="delete")
    try:
        base_uri = server.get_uri()
        host = base_uri.split("host=")[1]
        with psycopg.connect(base_uri, autocommit=True) as admin:
            encoding = admin.execute("SHOW server_encoding").fetchone()[0]
            print(f"\nPostgreSQL server_encoding={encoding}", flush=True)
            assert encoding.upper() == "UTF8", "test cluster must be UTF-8"
            for dbname, mode, label in [
                ("studypilot_json_test", "false", "PostgreSQL 16 (no pgvector)"),
                ("studypilot_pgvector_test", "true", "PostgreSQL 16 + pgvector"),
            ]:
                admin.execute(f'DROP DATABASE IF EXISTS "{dbname}"')
                admin.execute(f'CREATE DATABASE "{dbname}" ENCODING \'UTF8\' TEMPLATE template0')
                url = f"postgresql+psycopg://postgres:@/{dbname}?host={host}"
                results[label] = run_pytest(
                    label,
                    {"TEST_DATABASE_URL": url, "DATABASE_URL": url, "PGVECTOR_ENABLED": mode},
                )
    finally:
        server.cleanup()

    print("\n=== Summary ===")
    for label, ok in results.items():
        print(f"{label}: {'PASSED' if ok else 'FAILED'}")
    return 0 if all(results.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
