"""coleção ligada às listas de desejos e detalhes por cópia

Revision ID: 0004
Revises: 0003
"""
from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0004"
down_revision: str | None = "0003"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

COPY_COLUMNS = (
    ("condition", sa.String(length=10)),
    ("language", sa.String(length=10)),
    ("finish", sa.String(length=20)),
    ("grade_company", sa.String(length=20)),
    ("grade", sa.String(length=10)),
    ("acquired_at", sa.Date()),
    ("acquired_from", sa.String(length=120)),
)


def upgrade() -> None:
    op.add_column("card_lists", sa.Column("collection_id", sa.Integer(), nullable=True))
    op.create_foreign_key("fk_card_lists_collection", "card_lists", "card_lists", ["collection_id"], ["id"], ondelete="SET NULL")
    for name, type_ in COPY_COLUMNS:
        op.add_column("cards", sa.Column(name, type_, nullable=True))


def downgrade() -> None:
    for name, _ in reversed(COPY_COLUMNS):
        op.drop_column("cards", name)
    op.drop_constraint("fk_card_lists_collection", "card_lists", type_="foreignkey")
    op.drop_column("card_lists", "collection_id")
