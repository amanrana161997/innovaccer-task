from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse

from app.db.pool import is_ready

router = APIRouter(tags=["health"])


@router.get("/healthz")
def healthz():
    return {"status": "ok"}


@router.get("/readyz")
def readyz(request: Request):
    if not is_ready(request.app.state.pool):
        return JSONResponse({"status": "not_ready", "reason": "database"}, status_code=503)
    return {"status": "ready"}
