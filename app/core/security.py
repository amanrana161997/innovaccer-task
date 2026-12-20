import hashlib
from typing import Annotated

from fastapi import Depends, HTTPException, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.db.pool import get_pool

bearer = HTTPBearer(auto_error=False)


def hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def current_tenant(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> int:
    if credentials:
        with get_pool(request).connection() as conn:
            row = conn.execute(
                "SELECT tenant_id FROM api_tokens WHERE token_hash = %s",
                (hash_token(credentials.credentials),),
            ).fetchone()
        if row:
            return row[0]
    raise HTTPException(401, "invalid or missing token", {"WWW-Authenticate": "Bearer"})


Tenant = Annotated[int, Depends(current_tenant)]
