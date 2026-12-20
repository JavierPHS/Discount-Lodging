from alembic import command
from sqlalchemy import inspect

from app.db import engine


def test_models_and_migrations_are_in_sync(migrated_database, alembic_cfg):
    """Fails if someone changes app/models.py without writing a migration for it."""
    command.check(alembic_cfg)  # raises if autogenerate would produce any changes


def test_migrations_round_trip(migrated_database, alembic_cfg):
    """Every migration can be undone and re-applied."""
    try:
        command.downgrade(alembic_cfg, "base")
        assert set(inspect(engine).get_table_names()) <= {"alembic_version"}
    finally:
        command.upgrade(alembic_cfg, "head")

    assert {"listings", "price_snapshots"} <= set(inspect(engine).get_table_names())
