import os

# Point tests at a separate database BEFORE the app is imported, so they never wipe dev data.
os.environ["DATABASE_URL"] = os.environ.get(
    "TEST_DATABASE_URL",
    "postgresql+psycopg://staydip:staydip@localhost:5432/staydip_test",
)

import pytest  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import text  # noqa: E402

from app.db import engine  # noqa: E402
from app.main import app  # noqa: E402


@pytest.fixture
def client():
    with TestClient(app) as c:  # runs lifespan, which creates the tables
        with engine.begin() as conn:
            conn.execute(text("TRUNCATE price_snapshots, listings RESTART IDENTITY CASCADE"))
        yield c
