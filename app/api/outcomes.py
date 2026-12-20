from datetime import datetime, timedelta, timezone
from typing import Annotated, Literal

from fastapi import APIRouter, Header, HTTPException, Request, Response
from pydantic import AwareDatetime, BaseModel, StringConstraints, field_validator

from app.core.security import Tenant
from app.db.pool import get_pool
from app.services.outcomes import KeyReused, UnknownMember, record_outcome

router = APIRouter(prefix="/v1/outcomes", tags=["outcomes"])

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


class Outcome(BaseModel):
    mbr_id: Text
    outcome: Literal["reached", "voicemail", "no_answer", "wrong_number"]
    contacted_at: AwareDatetime
    recorded_by: Text

    @field_validator("contacted_at")
    @classmethod
    def not_in_the_future(cls, value: datetime) -> datetime:
        if value > datetime.now(timezone.utc) + timedelta(minutes=5):
            raise ValueError("contacted_at is in the future")
        return value


@router.post("", status_code=201)
def post_outcome(
    request: Request,
    response: Response,
    tenant_id: Tenant,
    body: Outcome,
    idempotency_key: Annotated[str, Header(min_length=8, max_length=200)],
):
    """Record a call. Retrying with the same Idempotency-Key saves it only once."""
    try:
        saved, is_new = record_outcome(
            get_pool(request),
            tenant_id,
            idempotency_key,
            body.mbr_id,
            body.outcome,
            body.contacted_at,
            body.recorded_by,
        )
    except UnknownMember:
        raise HTTPException(404, "member not found")
    except KeyReused:
        raise HTTPException(409, "this Idempotency-Key was already used for a different outcome")
    if not is_new:
        response.status_code = 200
    return saved
