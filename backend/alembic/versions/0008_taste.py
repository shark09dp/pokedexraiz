"""Para você: dados da Pokédex (geração, tipos, evolução) e gosto do usuário (favoritos, filtros, cor)

Revision ID: 0008
Revises: 0007
"""
from collections.abc import Sequence

import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

from alembic import op

revision: str = "0008"
down_revision: str | None = "0007"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column("species", sa.Column("generation", sa.Integer(), nullable=True))
    op.add_column("species", sa.Column("types", postgresql.ARRAY(sa.String(length=12)), server_default="{}", nullable=False))
    op.add_column("species", sa.Column("evolution_chain", sa.Integer(), nullable=True))
    op.add_column("species", sa.Column("evolves_from", sa.Integer(), nullable=True))
    op.add_column("species", sa.Column("color", sa.String(length=12), nullable=True))
    op.add_column("species", sa.Column("legendary", sa.Boolean(), server_default="false", nullable=False))
    op.add_column("species", sa.Column("mythical", sa.Boolean(), server_default="false", nullable=False))
    op.create_index("ix_species_evolution_chain", "species", ["evolution_chain"])
    op.add_column("users", sa.Column("favorites", postgresql.ARRAY(sa.Integer()), server_default="{}", nullable=False))
    op.add_column("users", sa.Column("taste", postgresql.JSONB(), nullable=True))
    op.add_column("users", sa.Column("accent_type", sa.String(length=12), nullable=True))


def downgrade() -> None:
    op.drop_column("users", "accent_type")
    op.drop_column("users", "taste")
    op.drop_column("users", "favorites")
    op.drop_index("ix_species_evolution_chain", table_name="species")
    for col in ("mythical", "legendary", "color", "evolves_from", "evolution_chain", "types", "generation"):
        op.drop_column("species", col)
