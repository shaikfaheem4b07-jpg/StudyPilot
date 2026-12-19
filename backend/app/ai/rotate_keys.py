"""Re-encrypt stored provider keys with the current APP_ENCRYPTION_KEY.

Usage (after updating APP_ENCRYPTION_KEY and APP_ENCRYPTION_KEY_ID, and keeping
the old key in APP_ENCRYPTION_PREVIOUS_KEYS until this succeeds):

    python -m app.ai.rotate_keys
"""
from __future__ import annotations

from sqlalchemy.orm import Session

from app.ai.service import rotate_stored_keys
from app.config import Settings
from app.db import make_engine


def main() -> int:
    settings = Settings()
    engine = make_engine(settings.database_url)
    try:
        with Session(engine) as db:
            rotated = rotate_stored_keys(db, settings)
        print(f"Re-encrypted {rotated} stored provider key(s).")
        return 0
    except Exception as exc:  # never print key material
        print(f"Key rotation failed: {type(exc).__name__}")
        return 1
    finally:
        engine.dispose()


if __name__ == "__main__":
    raise SystemExit(main())
