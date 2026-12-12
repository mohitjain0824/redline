"""Sign-in (demo mode) and who the caller is. Entra ID tokens need no sign-in route here (ADR-005)."""

from datetime import datetime
from typing import Any

from fastapi import APIRouter, HTTPException, Request, Response, status
from pydantic import BaseModel, ConfigDict, Field

from app.auth import Auth
from app.auth.deps import CurrentUser, ManagerUser, current_user, require_manager
from app.auth.tokens import User, UserRole

__all__ = ["CurrentUser", "ManagerUser", "User", "current_user", "require_manager", "router"]

router = APIRouter(prefix="/auth", tags=["auth"])


class LoginRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)


class Me(BaseModel):
    name: str
    role: UserRole


class LoginResult(BaseModel):
    access_token: str
    token_type: str = "bearer"
    expires_at: datetime
    user: Me


def _demo(request: Request) -> Auth:
    auth: Auth = request.app.state.auth
    if auth.issuer is None or auth.directory is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Sign in with Entra ID")
    return auth


@router.post(
    "/login",
    operation_id="login",
    responses={
        401: {"description": "Wrong username or password"},
        404: {"description": "Not in demo mode"},
        429: {"description": "Too many failed attempts"},
    },
)
def login(body: LoginRequest, request: Request, response: Response) -> LoginResult:
    """Demo mode: sign in as one of the two seeded users and get a bearer token."""
    auth = _demo(request)
    username = body.username.strip().lower()
    wait = auth.login_failures.retry_after(username)
    if wait:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS, "Too many failed attempts", headers={"Retry-After": str(wait)}
        )
    user = auth.directory.verify(username, body.password)  # type: ignore[union-attr]
    if user is None:
        auth.login_failures.hit(username)
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Wrong username or password")
    auth.login_failures.clear(username)
    token, expires = auth.issuer.mint(f"demo:{user.username}", user.username, user.role)  # type: ignore[union-attr]
    response.headers["Cache-Control"] = "no-store"
    return LoginResult(access_token=token, expires_at=expires, user=Me(name=user.username, role=user.role))


@router.get("/me", operation_id="getMe", responses={401: {"description": "Not signed in"}})
def me(user: CurrentUser) -> Me:
    return Me(name=user.name, role=user.role)


@router.get("/jwks.json", operation_id="getJwks", include_in_schema=False)
def jwks(request: Request) -> dict[str, Any]:
    """The demo issuer's public key, published the way Entra ID publishes its keys."""
    return _demo(request).issuer.jwks()  # type: ignore[union-attr]
