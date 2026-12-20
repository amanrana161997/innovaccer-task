from fastapi import APIRouter, Request

from app.core.security import Tenant
from app.db.pool import get_pool

router = APIRouter(prefix="/v1", tags=["tenants"])


@router.get("/tenant")
def get_tenant(request: Request, tenant_id: Tenant):
    with get_pool(request).connection() as conn:
        (name,) = conn.execute(
            "SELECT tenant_name FROM tenants WHERE id = %s", (tenant_id,)
        ).fetchone()
    return {"id": tenant_id, "tenant_name": name}
