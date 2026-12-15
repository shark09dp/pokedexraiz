"""catálogo japonês: idioma da coleção e nome original da carta

Revision ID: 0002
Revises: 0001
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0002"
down_revision: str | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("sets", sa.Column("lang", sa.String(length=5), server_default="en", nullable=False))
    op.create_index("ix_sets_lang", "sets", ["lang"])
    op.add_column("card_cache", sa.Column("name_local", sa.String(length=200), nullable=True))


def downgrade() -> None:
    op.drop_column("card_cache", "name_local")
    op.drop_index("ix_sets_lang", table_name="sets")
    op.drop_column("sets", "lang")
