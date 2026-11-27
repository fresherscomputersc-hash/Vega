"""exercise replay: scenarios, tracks, observations

Revision ID: 3f6c2a9d81b4
Revises: 9a3b1c7d4e52

The replay feature stores its data in three new tables. They were created by
``Base.metadata.create_all`` during development, which is enough for a local demo but not
for a deployment that has to migrate an existing database. This revision makes them
Alembic-managed so a Postgres deployment can be brought up properly.

Nothing here drops or rewrites existing tables: the migration only adds the three new
tables and their indexes.
"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "3f6c2a9d81b4"
down_revision: Union[str, Sequence[str], None] = "9a3b1c7d4e52"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Upgrade schema."""
    op.create_table(
        "scenarios",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("organization_id", sa.String(), nullable=False),
        sa.Column("code", sa.String(), nullable=True),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("classification", sa.String(), nullable=True),
        sa.Column("status", sa.String(), nullable=True),
        sa.Column("exercise_at", sa.DateTime(), nullable=True),
        sa.Column("source_dataset_id", sa.String(), nullable=True),
        sa.Column("source_file", sa.String(), nullable=True),
        sa.Column("is_synthetic", sa.Boolean(), nullable=True),
        sa.Column("stale_after_s", sa.Integer(), nullable=True),
        sa.Column("provenance", sa.JSON(), nullable=True),
        sa.Column("created_by", sa.String(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
        sa.ForeignKeyConstraint(["source_dataset_id"], ["datasets.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_scenarios_organization_id", "scenarios", ["organization_id"])
    op.create_index("ix_scenarios_code", "scenarios", ["code"])
    op.create_index("ix_scenarios_created_at", "scenarios", ["created_at"])

    op.create_table(
        "tracks",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("scenario_id", sa.String(), nullable=False),
        sa.Column("organization_id", sa.String(), nullable=False),
        sa.Column("track_ref", sa.String(), nullable=False),
        sa.Column("label", sa.String(), nullable=True),
        sa.Column("platform_class", sa.String(), nullable=True),
        sa.Column("label_source", sa.String(), nullable=True),
        sa.Column("attributes", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(), nullable=True),
        sa.ForeignKeyConstraint(["scenario_id"], ["scenarios.id"]),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("scenario_id", "track_ref", name="uq_track_scenario_ref"),
    )
    op.create_index("ix_tracks_scenario_id", "tracks", ["scenario_id"])
    op.create_index("ix_tracks_organization_id", "tracks", ["organization_id"])
    op.create_index("ix_tracks_track_ref", "tracks", ["track_ref"])

    op.create_table(
        "observations",
        sa.Column("id", sa.String(), nullable=False),
        sa.Column("scenario_id", sa.String(), nullable=False),
        sa.Column("track_id", sa.String(), nullable=False),
        sa.Column("organization_id", sa.String(), nullable=False),
        sa.Column("observed_at", sa.DateTime(), nullable=False),
        sa.Column("latitude", sa.Float(), nullable=False),
        sa.Column("longitude", sa.Float(), nullable=False),
        sa.Column("altitude_m", sa.Float(), nullable=True),
        sa.Column("speed_mps", sa.Float(), nullable=True),
        sa.Column("heading_deg", sa.Float(), nullable=True),
        sa.Column("sensor", sa.String(), nullable=True),
        sa.Column("confidence", sa.Float(), nullable=True),
        sa.Column("is_synthetic", sa.Boolean(), nullable=True),
        sa.Column("raw", sa.JSON(), nullable=True),
        sa.ForeignKeyConstraint(["scenario_id"], ["scenarios.id"]),
        sa.ForeignKeyConstraint(["track_id"], ["tracks.id"]),
        sa.ForeignKeyConstraint(["organization_id"], ["organizations.id"]),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_observations_scenario_id", "observations", ["scenario_id"])
    op.create_index("ix_observations_track_id", "observations", ["track_id"])
    op.create_index("ix_observations_organization_id", "observations", ["organization_id"])
    # Replay is always "newest fix at or before an instant, per track", so the composite
    # index matches the query shape rather than indexing its columns separately.
    op.create_index(
        "ix_observations_track_observed_at",
        "observations",
        ["track_id", "observed_at"],
    )


def downgrade() -> None:
    """Downgrade schema.

    Observations reference tracks and scenarios, so they are dropped first.
    """
    op.drop_index("ix_observations_track_observed_at", table_name="observations")
    op.drop_index("ix_observations_organization_id", table_name="observations")
    op.drop_index("ix_observations_track_id", table_name="observations")
    op.drop_index("ix_observations_scenario_id", table_name="observations")
    op.drop_table("observations")

    op.drop_index("ix_tracks_track_ref", table_name="tracks")
    op.drop_index("ix_tracks_organization_id", table_name="tracks")
    op.drop_index("ix_tracks_scenario_id", table_name="tracks")
    op.drop_table("tracks")

    op.drop_index("ix_scenarios_created_at", table_name="scenarios")
    op.drop_index("ix_scenarios_code", table_name="scenarios")
    op.drop_index("ix_scenarios_organization_id", table_name="scenarios")
    op.drop_table("scenarios")
