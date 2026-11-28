"""The exercise-review tables must be creatable by migration, not only by create_all.

KI-22 recorded that the exercise tables were made by ``Base.metadata.create_all`` and had
never been exercised through Alembic. A create_all-only table works in a local demo and then
fails on the first deployment that has to migrate an existing database, so this test runs the
real Alembic CLI against a throwaway SQLite file and compares the resulting schema to the
models.

It deliberately compares column-by-column rather than just asserting the tables exist: the
failure mode worth catching is a column added to a model and forgotten in a migration.

After the PS-1 refocus the chain is a single initial revision, so this also checks the whole
product schema rather than one feature's tables.
"""
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]
PRODUCT_TABLES = (
    "organizations", "users", "audit_events",
    "exercises", "tracks", "observations", "classifications", "ad_assets",
    "reviews", "findings",
)


def _run_alembic(url: str, *args: str) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    env["DATABASE_URL"] = url
    env["PYTHONIOENCODING"] = "utf-8"
    return subprocess.run(
        [sys.executable, "-m", "alembic", *args],
        cwd=BACKEND,
        env=env,
        capture_output=True,
        text=True,
        timeout=180,
    )


@pytest.fixture(scope="module")
def migrated_db(tmp_path_factory):
    """A database built solely by `alembic upgrade head` — nothing else touches it."""
    path = tmp_path_factory.mktemp("migrated") / "migrated.db"
    url = f"sqlite:///{path}"
    result = _run_alembic(url, "upgrade", "head")
    assert result.returncode == 0, f"alembic upgrade failed:\n{result.stderr[-2000:]}"
    return path


def test_migration_creates_the_product_tables(migrated_db):
    conn = sqlite3.connect(migrated_db)
    try:
        tables = {r[0] for r in conn.execute("select name from sqlite_master where type='table'")}
    finally:
        conn.close()
    assert set(PRODUCT_TABLES) <= tables, f"migration did not create {set(PRODUCT_TABLES) - tables}"


def test_migration_creates_nothing_else(migrated_db):
    """The removed capabilities must not survive in the schema.

    A table that no endpoint serves is the clearest evidence the product is still the old
    one wearing a new name, so this asserts their absence rather than trusting a commit.
    """
    conn = sqlite3.connect(migrated_db)
    try:
        tables = {r[0] for r in conn.execute("select name from sqlite_master where type='table'")}
    finally:
        conn.close()
    removed = {"entities", "relationships", "datasets", "documents", "connectors",
               "connector_jobs", "notifications", "ai_conversations", "cases", "scenarios"}
    survivors = removed & tables
    assert not survivors, f"removed capability tables still exist: {sorted(survivors)}"


def test_migrated_schema_matches_the_models(migrated_db):
    """Guards the real risk: a model column that no migration adds."""
    from app import models  # noqa: F401 — registers every table on Base.metadata
    from app.db import Base

    conn = sqlite3.connect(migrated_db)
    try:
        for table_name in PRODUCT_TABLES:
            table = Base.metadata.tables[table_name]
            actual = {r[1] for r in conn.execute(f"pragma table_info({table_name})")}
            expected = {c.name for c in table.columns}
            assert actual == expected, (
                f"{table_name} drifted between the models and the migration; "
                f"migration-only={actual - expected} model-only={expected - actual}"
            )
    finally:
        conn.close()


def test_replay_queries_run_on_a_migrated_database(migrated_db):
    """A migrated table must satisfy the indexes the replay query shape relies on.

    The composite (track_id, observed_at) index is not decoration: replay is "newest fix at
    or before an instant, per track", and a deployment without that index silently degrades.
    """
    conn = sqlite3.connect(migrated_db)
    try:
        indexes = {r[0] for r in conn.execute(
            "select name from sqlite_master where type='index' and tbl_name='observations'"
        )}
        columns = {}
        for name in indexes:
            if name.startswith("sqlite_autoindex"):
                continue
            columns[name] = [r[2] for r in conn.execute(f"pragma index_info('{name}')")]
    finally:
        conn.close()

    assert "ix_observations_track_observed_at" in columns, "replay composite index is missing"
    assert columns["ix_observations_track_observed_at"] == ["track_id", "observed_at"]


def test_migration_downgrades_cleanly(migrated_db):
    """The chain must reverse. A migration nobody can roll back is a deploy nobody can abort."""
    path = migrated_db
    result = _run_alembic(f"sqlite:///{path}", "downgrade", "base")
    assert result.returncode == 0, f"alembic downgrade failed:\n{result.stderr[-2000:]}"

    conn = sqlite3.connect(path)
    try:
        tables = {r[0] for r in conn.execute("select name from sqlite_master where type='table'")}
    finally:
        conn.close()
    assert not (set(PRODUCT_TABLES) & tables), "downgrade left product tables behind"
