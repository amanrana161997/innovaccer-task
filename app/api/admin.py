from pathlib import Path

from fastapi import APIRouter, Request
from fastapi.responses import FileResponse, Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from app.core.security import Tenant
from app.db.pool import get_pool
from app.services.status import get_status

router = APIRouter(tags=["admin"])

PAGE = Path(__file__).parent.parent / "static" / "admin.html"


@router.get("/v1/admin/status")
def status(request: Request, tenant_id: Tenant):
    return get_status(get_pool(request), tenant_id)


@router.get("/admin", include_in_schema=False)
def admin_page():
    return FileResponse(PAGE)


@router.get("/metrics")
def metrics():
    """Request counts and timings per route. Holds no member or tenant data."""
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
