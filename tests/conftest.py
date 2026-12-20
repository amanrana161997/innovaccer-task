import os

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.db.migrate import migrate

DB = os.environ.get("TEST_DATABASE_URL", "postgresql://members_app@localhost:5432/members_test")
TOKENS = {"harborview": "harborview-test-token", "otherplan": "otherplan-test-token"}


@pytest.fixture
def db_url():
    with psycopg.connect(DB) as conn:
        assert conn.info.dbname.endswith("_test"), "refusing to wipe a non-test database"
        conn.execute("DROP SCHEMA public CASCADE")
        conn.execute("CREATE SCHEMA public")
    migrate(DB, ",".join(f"{tenant}:{token}" for tenant, token in TOKENS.items()))
    return DB


@pytest.fixture
def api(db_url, monkeypatch):
    monkeypatch.setenv("DATABASE_URL", db_url)
    with TestClient(app) as c:
        yield c


def auth(tenant="harborview"):
    return {"Authorization": f"Bearer {TOKENS[tenant]}"}
