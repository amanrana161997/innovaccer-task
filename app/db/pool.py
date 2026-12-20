from contextlib import contextmanager

from fastapi import HTTPException, Request
from psycopg_pool import ConnectionPool

from app.core.config import database_url


def create_pool() -> ConnectionPool | None:
    url = database_url()
    if not url:
        return None
    return ConnectionPool(
        url,
        min_size=1,
        max_size=10,
        timeout=5,
        open=False,
        kwargs={"connect_timeout": 5},
    )


def is_ready(pool: ConnectionPool | None) -> bool:
    if pool is None:
        return False
    try:
        with pool.connection(timeout=2) as conn:
            conn.execute("SELECT 1")
        return True
    except Exception:
        return False


def get_pool(request: Request) -> ConnectionPool:
    if request.app.state.pool is None:
        raise HTTPException(503, "database unavailable")
    return request.app.state.pool


@contextmanager
def tenant_tx(pool: ConnectionPool, tenant_id: int):
    """Transaction scoped to one tenant by row-level security."""
    with pool.connection() as conn:
        conn.execute("SELECT set_config('app.tenant_id', %s, true)", (str(tenant_id),))
        yield conn
