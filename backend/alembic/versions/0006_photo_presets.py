"""Estúdio de fotos: presets de impressão separados entre cartas e fotos

Revision ID: 0006
Revises: 0005
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0006"
down_revision: str | None = "0005"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("print_presets", sa.Column("kind", sa.String(length=20), server_default="cards", nullable=False))


def downgrade() -> None:
    op.drop_column("print_presets", "kind")
