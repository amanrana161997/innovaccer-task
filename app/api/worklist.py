from datetime import date, datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Query, Request

from app.core.security import Tenant
from app.db.pool import get_pool
from app.services.worklist import get_worklist

router = APIRouter(prefix="/v1/worklist", tags=["worklist"])


def today() -> date:
    return datetime.now(timezone.utc).date()


@router.get("")
def worklist(
    request: Request,
    tenant_id: Tenant,
    care_manager: Annotated[str, Query(min_length=1)],
    measure: str | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
):
    """Who this care manager should call, most urgent first."""
    return get_worklist(
        get_pool(request), tenant_id, care_manager, measure, today(), limit, offset
    )
