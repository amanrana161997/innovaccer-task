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

## Loading files

The sample export is in `data/harborview`. Start the service, then:

```sh
export TOKEN=your-harborview-token
for n in 1 2 3; do
  curl -X POST -H "Authorization: Bearer $TOKEN" \
    --data-binary @data/harborview/members_page_$n.json \
    "http://localhost:8000/v1/imports/members?file_name=members_page_$n.json"
done
```

- A record version is identified by tenant, member ID and a hash of its content plus
  snapshot date. Sending the same file again logs another row in `file_imports` but
  adds no records.
- Each file is saved in one transaction. If it fails partway, nothing is kept and it
  can be sent again.
- Records that can't be used go to `rejected_records` (the dead-letter table) with a
  reason, and the rest of the file still loads. A bad phone number is not a reason to
  reject: the member still needs a call.
