import json
import logging

import pytest
from fastapi.testclient import TestClient

from app.core.logging import JsonFormatter
from app.main import app


@pytest.fixture
def client(monkeypatch):
    monkeypatch.delenv("DATABASE_URL", raising=False)
    with TestClient(app) as c:
        yield c


@pytest.fixture
def lines():
    out = []

    class Capture(logging.Handler):
        def emit(self, record):
            out.append(JsonFormatter().format(record))

    handler = Capture()
    logging.getLogger("app").addHandler(handler)
    yield out
    logging.getLogger("app").removeHandler(handler)


def test_healthz_does_not_need_a_database(client):
    r = client.get("/healthz")
    assert r.status_code == 200
    assert r.headers["cache-control"] == "no-store"


def test_home_opens_the_docs(client):
    response = client.get("/")
    assert response.status_code == 200
    assert response.url.path == "/docs"


def test_readyz_is_503_without_a_database(client):
    assert client.get("/readyz").status_code == 503


def test_readyz_is_503_when_database_is_unreachable(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://u:p@127.0.0.1:1/none")
    with TestClient(app) as c:
        assert c.get("/healthz").status_code == 200
        assert c.get("/readyz").status_code == 503


def test_logs_never_contain_the_raw_url(client, lines):
    client.get("/someone/Kowalczyk?gap=CBP")
    assert json.loads(lines[-1])["route"] == "unmatched"
    assert "Kowalczyk" not in "".join(lines)
    assert "CBP" not in "".join(lines)


def test_unhandled_errors_log_type_but_not_message(client, lines):
    def boom():
        raise ValueError("Kowalczyk 555-0101")

    app.add_api_route("/_boom", boom)
    try:
        r = client.get("/_boom")
    finally:
        app.router.routes.pop()
    assert r.status_code == 500
    assert json.loads(lines[-1])["error_type"] == "ValueError"
    assert "Kowalczyk" not in "".join(lines) + r.text
