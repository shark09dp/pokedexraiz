"""Espaços vazios da Pokédex nas coleções e nomes das espécies (sprites ficam em arquivo)

Revision ID: 0007
Revises: 0006
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("card_lists", sa.Column("dex_slots", sa.String(length=200), nullable=True))
    op.create_table(
        "species",
        sa.Column("dex", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("name", sa.String(length=60), nullable=False),
        sa.PrimaryKeyConstraint("dex"),
    )


def downgrade() -> None:
    op.drop_table("species")
    op.drop_column("card_lists", "dex_slots")
