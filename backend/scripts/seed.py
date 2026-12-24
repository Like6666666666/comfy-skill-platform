"""Idempotent development/production seed script.

Run after Alembic migrations:
    python -m scripts.seed
"""

from __future__ import annotations

from app.bootstrap import initialize_database


def main() -> None:
    initialize_database(seed_admin=True)


if __name__ == "__main__":
    main()
