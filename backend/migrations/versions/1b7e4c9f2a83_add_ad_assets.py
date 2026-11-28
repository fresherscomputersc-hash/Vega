"""add ad_assets: air-defence assets for coverage and response planning (§11)

Revision ID: 1b7e4c9f2a83
Revises: 9f3c1a7d5e42
Create Date: 2026-11-29
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "1b7e4c9f2a83"
down_revision: Union[str, Sequence[str], None] = "9f3c1a7d5e42"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "ad_assets",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("exercise_id", sa.String(), nullable=False),
        sa.Column("organization_id", sa.String(), nullable=False),
        sa.Column("ref", sa.String(), nullable=False),
        sa.Column("name", sa.String(), nullable=True),
        sa.Column("asset_type", sa.String(), nullable=True),
        sa.Column("latitude", sa.Float(), nullable=False),
        sa.Column("longitude", sa.Float(), nullable=False),
        sa.Column("engagement_radius_m", sa.Float(), nullable=True),
        sa.Column("min_altitude_m", sa.Float(), nullable=True),
        sa.Column("max_altitude_m", sa.Float(), nullable=True),
        sa.Column("readiness", sa.String(), nullable=True),
        sa.Column("is_synthetic", sa.Boolean(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["exercise_id"], ["exercises.id"]),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("exercise_id", "ref", name="uq_ad_asset_exercise_ref"),
    )
    op.create_index("ix_ad_assets_exercise_id", "ad_assets", ["exercise_id"])
    op.create_index("ix_ad_assets_organization_id", "ad_assets", ["organization_id"])
    op.create_index("ix_ad_assets_ref", "ad_assets", ["ref"])


def downgrade() -> None:
    op.drop_index("ix_ad_assets_ref", table_name="ad_assets")
    op.drop_index("ix_ad_assets_organization_id", table_name="ad_assets")
    op.drop_index("ix_ad_assets_exercise_id", table_name="ad_assets")
    op.drop_table("ad_assets")
