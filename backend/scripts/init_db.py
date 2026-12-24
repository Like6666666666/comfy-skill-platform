"""Create database tables for local development.

Production should use Alembic migrations instead of create_all.
Run from the backend directory: python -m scripts.init_db
"""

from __future__ import annotations

import os

from app.db import Base, create_db_engine
from app.orchestration import models as orchestration_models  # noqa: F401
from app.skills import models  # noqa: F401
from app.tokens import models as token_models  # noqa: F401


def main() -> None:
    database_url = os.getenv("DATABASE_URL", "sqlite:///./data/skills.db")
    engine = create_db_engine(database_url)
    Base.metadata.create_all(engine)
    print("Database tables created")


if __name__ == "__main__":
    main()
