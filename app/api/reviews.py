from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, Request
from pydantic import BaseModel, StringConstraints

from app.core.security import Tenant
from app.db.pool import get_pool
from app.services.reviews import (
    ConflictingDecision,
    UnknownMember,
    decide,
    list_history,
    list_reviews,
)

router = APIRouter(prefix="/v1/merge-reviews", tags=["merge reviews"])

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


class Decision(BaseModel):
    mbr_id_a: Text
    mbr_id_b: Text
    decision: Literal["same_person", "different_people"]
    decided_by: Text


@router.get("")
def get_reviews(
    request: Request,
    tenant_id: Tenant,
    status: Literal["pending", "same_person", "different_people"] = "pending",
):
    return {"reviews": list_reviews(get_pool(request), tenant_id, status)}


@router.get("/history")
def get_history(
    request: Request, tenant_id: Tenant, limit: Annotated[int, Query(ge=1, le=200)] = 50
):
    """Every merge and split, newest first."""
    return {"history": list_history(get_pool(request), tenant_id, limit)}


@router.post("/decisions")
def post_decision(request: Request, tenant_id: Tenant, body: Decision):
    if body.mbr_id_a == body.mbr_id_b:
        raise HTTPException(422, "the two member IDs must differ")
    try:
        decide(
            get_pool(request),
            tenant_id,
            body.mbr_id_a,
            body.mbr_id_b,
            body.decision,
            body.decided_by,
        )
    except UnknownMember:
        raise HTTPException(404, "member not found")
    except ConflictingDecision:
        raise HTTPException(409, "this contradicts an earlier decision about the same people")
    return {"decision": body.decision}
