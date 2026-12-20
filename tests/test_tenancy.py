import psycopg
import pytest

from app.db.migrate import migrate, parse_tokens
from app.db.pool import tenant_tx
from app.main import app
from tests.conftest import auth


HARBORVIEW, OTHERPLAN = 1, 2


def add_import(tenant_id):
    with tenant_tx(app.state.pool, tenant_id) as conn:
        conn.execute(
            "INSERT INTO file_imports (tenant_id, kind, file_name, file_hash, status)"
            " VALUES (%s, 'members', 'f.json', 'h', 'running')",
            (tenant_id,),
        )


def test_readyz_with_a_real_database(api):
    assert api.get("/readyz").status_code == 200


def test_token_decides_the_tenant(api):
    add_import(HARBORVIEW)

    def runs(tenant):
        return len(api.get("/v1/admin/status", headers=auth(tenant)).json()["ingest_runs"])

    assert (runs("harborview"), runs("otherplan")) == (1, 0)


@pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer wrong"}])
def test_bad_token_is_rejected(api, headers):
    assert api.get("/v1/admin/status", headers=headers).status_code == 401


def test_tenant_cannot_read_another_tenants_rows(api):
    add_import(HARBORVIEW)
    count = "SELECT count(*) FROM file_imports"
    with tenant_tx(app.state.pool, HARBORVIEW) as conn:
        assert conn.execute(count).fetchone()[0] == 1
    with tenant_tx(app.state.pool, OTHERPLAN) as conn:
        assert conn.execute(count).fetchone()[0] == 0
    with app.state.pool.connection() as conn:  # no tenant set
        assert conn.execute(count).fetchone()[0] == 0


def test_tenant_cannot_write_another_tenants_rows(api):
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        with tenant_tx(app.state.pool, OTHERPLAN) as conn:
            conn.execute(
                "INSERT INTO file_imports (tenant_id, kind, file_name, file_hash, status)"
                " VALUES (%s, 'members', 'f.json', 'h', 'running')",
                (HARBORVIEW,),
            )


def test_every_table_with_a_tenant_id_forces_row_level_security(db_url):
    with psycopg.connect(db_url) as conn:
        unprotected = conn.execute(
            "SELECT c.relname FROM pg_class c JOIN pg_attribute a ON a.attrelid = c.oid"
            " WHERE c.relnamespace = 'public'::regnamespace AND c.relkind = 'r'"
            " AND a.attname = 'tenant_id' AND NOT (c.relrowsecurity AND c.relforcerowsecurity)"
        ).fetchall()
    assert {name for (name,) in unprotected} == {"api_tokens"}


def test_migrate_again_applies_nothing_and_drops_removed_tokens(db_url):
    assert migrate(db_url, "harborview:a-brand-new-token") == []
    with psycopg.connect(db_url) as conn:
        assert conn.execute("SELECT tenant_id FROM api_tokens").fetchall() == [(HARBORVIEW,)]


@pytest.mark.parametrize("raw", ["harborview", "harborview:short", "a:same-token-same-token,b:same-token-same-token"])
def test_bad_token_config_is_refused(raw):
    with pytest.raises(ValueError):
        parse_tokens(raw)
