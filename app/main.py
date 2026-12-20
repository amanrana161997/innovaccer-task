from contextlib import asynccontextmanager

import psycopg
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, RedirectResponse

from app.api import admin, health, imports, members, outcomes, reviews, worklist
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


app = FastAPI(
    title="Member golden-record service",
    description="Click **Authorize** and paste the token from the submission, then try any route.",
    lifespan=lifespan,
)
app.middleware("http")(log_requests)
app.include_router(health.router)
app.include_router(imports.router)
app.include_router(members.router)
app.include_router(worklist.router)
app.include_router(outcomes.router)
app.include_router(reviews.router)
app.include_router(admin.router)


@app.api_route("/", methods=["GET", "HEAD"], include_in_schema=False)
def home():
    return RedirectResponse("/docs")


@app.exception_handler(psycopg.OperationalError)
def database_unavailable(request: Request, exc: psycopg.OperationalError):
    return JSONResponse({"detail": "database unavailable"}, status_code=503)
