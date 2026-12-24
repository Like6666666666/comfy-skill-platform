"""initial schema

Revision ID: 0001_initial
Revises:
Create Date: 2026-12-06 00:00:00
"""

from __future__ import annotations

from alembic import op

from app.db import Base
from app.orchestration import models as orchestration_models  # noqa: F401
from app.skills import models as skill_models  # noqa: F401
from app.tokens import models as token_models  # noqa: F401

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    # The initial migration creates the complete metadata schema. Future schema
    # changes should use explicit op.create_table/add_column migrations.
    bind = op.get_bind()
    Base.metadata.create_all(bind=bind)


def downgrade() -> None:
    bind = op.get_bind()
    Base.metadata.drop_all(bind=bind)
