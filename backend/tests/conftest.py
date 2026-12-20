import os
from pathlib import Path

# Point tests at a separate database BEFORE the app is imported, so they never wipe dev data.
os.environ["DATABASE_URL"] = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+psycopg://staydip:staydip@localhost:5432/staydip_test",
)

import pytest  # noqa: E402
from alembic import command  # noqa: E402
from alembic.config import Config  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.db import engine  # noqa: E402
from app.main import app  # noqa: E402

BACKEND_DIR = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="session")
def alembic_cfg() -> Config:
    return Config(str(BACKEND_DIR / "alembic.ini"))


@pytest.fixture(scope="session")
def migrated_database(alembic_cfg):
    """Rebuild the test database from scratch using the real migrations, once per test run.

    Tests that need a database depend on this (through `client`). Pure unit tests don't,
    so they run without Postgres.
    """
    assert engine.url.database.endswith("_test"), "refusing to wipe a non-test database"
    with engine.begin() as conn:
        conn.execute(text("DROP SCHEMA public CASCADE"))
        conn.execute(text("CREATE SCHEMA public"))
    command.upgrade(alembic_cfg, "head")


@pytest.fixture
def client(migrated_database):
    with TestClient(app) as c:
        with engine.begin() as conn:
            conn.execute(text("TRUNCATE price_snapshots, listings RESTART IDENTITY CASCADE"))
        yield c
