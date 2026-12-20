from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, StringConstraints, model_validator

from app.core.security import Tenant
from app.db.pool import get_pool
from app.services import members
from app.services.matching import normalize_phone

router = APIRouter(prefix="/v1/members", tags=["members"])

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


class Search(BaseModel):
    phone: Text | None = None
    last_name: Text | None = None
    first_name: Text | None = None

    @model_validator(mode="after")
    def phone_or_name(self):
        if bool(self.phone) == bool(self.last_name):
            raise ValueError("send either phone or last_name")
        if self.phone and (self.first_name or not normalize_phone(self.phone)):
            raise ValueError("phone must be a 10-digit number, sent on its own")
        return self


@router.get("")
def get_members(
    request: Request,
    tenant_id: Tenant,
    care_manager: str | None = None,
    risk_level: Literal["Low", "Moderate", "High", "Very High"] | None = None,
    measure: str | None = None,
    gap_status: Literal["open", "closed"] | None = None,
    after: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
):
    return members.list_members(
        get_pool(request), tenant_id, care_manager, risk_level, measure, gap_status, after, limit
    )


# POST, so names and phone numbers stay out of URLs.
@router.post("/search")
def search_members(request: Request, tenant_id: Tenant, body: Search):
    pool = get_pool(request)
    if body.phone:
        found = members.search_by_phone(pool, tenant_id, body.phone)
    else:
        found = members.search_by_name(pool, tenant_id, body.last_name, body.first_name)
    return {"members": found}


@router.get("/{mbr_id}")
def get_member(request: Request, tenant_id: Tenant, mbr_id: str):
    member = members.get_member(get_pool(request), tenant_id, mbr_id)
    if member is None:
        raise HTTPException(404, "member not found")
    return member
