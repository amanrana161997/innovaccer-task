from contextlib import asynccontextmanager

import psycopg
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.api import health, imports, members, reviews, tenants
from app.core.logging import setup_logging
from app.core.middleware import log_requests
from app.db.pool import create_pool

setup_logging()


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.pool = create_pool()
    if app.state.pool:
        app.state.pool.open(wait=False)
    yield
    if app.state.pool:
        app.state.pool.close()


app = FastAPI(title="Member golden-record service", lifespan=lifespan)
app.middleware("http")(log_requests)
app.include_router(health.router)
app.include_router(tenants.router)
app.include_router(imports.router)
app.include_router(members.router)
app.include_router(reviews.router)


@app.exception_handler(psycopg.OperationalError)
def database_unavailable(request: Request, exc: psycopg.OperationalError):
    return JSONResponse({"detail": "database unavailable"}, status_code=503)
