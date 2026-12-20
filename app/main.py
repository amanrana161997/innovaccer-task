from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api import health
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
