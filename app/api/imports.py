from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool

from app.core.security import Tenant
from app.db.pool import get_pool
from app.services.imports import InvalidFile, import_members

MAX_FILE_BYTES = 5 * 1024 * 1024

router = APIRouter(prefix="/v1/imports", tags=["imports"])

FileName = Annotated[str, Query(min_length=1, max_length=200)]


async def read_file(request: Request) -> bytes:
    body = bytearray()
    async for chunk in request.stream():
        body += chunk
        if len(body) > MAX_FILE_BYTES:
            raise HTTPException(413, "file is larger than 5 MB")
    return bytes(body)


@router.post("/members", status_code=201)
async def post_members(request: Request, tenant_id: Tenant, file_name: FileName):
    raw = await read_file(request)
    try:
        return await run_in_threadpool(
            import_members, get_pool(request), tenant_id, file_name, raw
        )
    except InvalidFile as exc:
        raise HTTPException(422, str(exc))
