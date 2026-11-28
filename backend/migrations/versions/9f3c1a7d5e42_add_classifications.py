"""add classifications: PS-1 §6.1 automated track assessment

Revision ID: 9f3c1a7d5e42
Revises: a1c4e7b92f30
Create Date: 2026-11-29

Stores inferred threat class, confidence, feature evidence and the full class
ranking separately from the supplied track label. One row per track (current
assessment); audit events record every classification run.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "9f3c1a7d5e42"
down_revision: Union[str, Sequence[str], None] = "a1c4e7b92f30"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "classifications",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("track_id", sa.String(), nullable=False),
        sa.Column("exercise_id", sa.String(), nullable=False),
        sa.Column("organization_id", sa.String(), nullable=False),
        sa.Column("predicted_class", sa.String(), nullable=True),
        sa.Column("confidence", sa.Float(), nullable=True),
        sa.Column("margin", sa.Float(), nullable=True),
        sa.Column("ranking", sa.JSON(), nullable=True),
        sa.Column("features", sa.JSON(), nullable=True),
        sa.Column("method", sa.String(), nullable=True),
        sa.Column("evidence_observation_ids", sa.JSON(), nullable=True),
        sa.Column("supplied_class", sa.String(), nullable=True),
        sa.Column("classified_by", sa.String(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.Column("updated_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["exercise_id"], ["exercises.id"]),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
        sa.ForeignKeyConstraint(["track_id"], ["tracks.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("track_id", name="uq_classification_track"),
    )
    op.create_index("ix_classifications_track_id", "classifications", ["track_id"])
    op.create_index("ix_classifications_exercise_id", "classifications", ["exercise_id"])
    op.create_index("ix_classifications_organization_id", "classifications", ["organization_id"])


def downgrade() -> None:
    op.drop_index("ix_classifications_organization_id", table_name="classifications")
    op.drop_index("ix_classifications_exercise_id", table_name="classifications")
    op.drop_index("ix_classifications_track_id", table_name="classifications")
    op.drop_table("classifications")
