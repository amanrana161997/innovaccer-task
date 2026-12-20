# Member golden-record service

Ingests member exports idempotently, merges duplicates into golden records and
serves a prioritised call list to care managers. All data is synthetic.

## Run locally

```sh
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
createuser members_app   # must not be a superuser: superusers bypass row-level security
createdb -O members_app members && createdb -O members_app members_test
export DATABASE_URL=postgresql://members_app@localhost:5432/members
export TENANT_TOKENS=harborview:replace-with-a-long-random-token
.venv/bin/python -m app.db.migrate
.venv/bin/uvicorn app.main:app --no-access-log
.venv/bin/python -m pytest
```

`GET /healthz` reports that the process is up. `GET /readyz` reports that the
database answers, and returns 503 when it does not.

## Tenant isolation

Each API token belongs to one tenant, and the tenant is taken only from the token.
Tokens are stored as SHA-256 hashes. Every member-data table has forced Postgres
row-level security, so a query without a tenant set returns nothing.

Tests wipe and rebuild the `members_test` database (override with `TEST_DATABASE_URL`).
