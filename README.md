# Member golden-record service

Ingests member exports idempotently, merges duplicates into golden records and
serves a prioritised call list to care managers. All data is synthetic.

## Run locally

```sh
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
export DATABASE_URL=postgresql://user:password@localhost:5432/members
.venv/bin/uvicorn app.main:app --no-access-log
.venv/bin/python -m pytest
```

`GET /healthz` reports that the process is up. `GET /readyz` reports that the
database answers, and returns 503 when it does not.
