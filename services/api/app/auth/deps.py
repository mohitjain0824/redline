"""FastAPI dependencies: the signed-in user from the bearer token, and the Manager-only check."""

from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.auth.tokens import InvalidToken, NoRole, User

bearer = HTTPBearer(auto_error=False, description="An access token from POST /auth/login")
UNAUTHORIZED = {"WWW-Authenticate": "Bearer"}


def current_user(
    request: Request,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)],
) -> User:
    if credentials is None or credentials.scheme.lower() != "bearer" or not credentials.credentials:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Sign in first", headers=UNAUTHORIZED)
    try:
        return request.app.state.auth.validator.validate(credentials.credentials)
    except InvalidToken:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED, "The token is not valid", headers=UNAUTHORIZED
        ) from None
    except NoRole:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "No Analyst or Manager role") from None


CurrentUser = Annotated[User, Depends(current_user)]


def require_manager(user: CurrentUser) -> User:
    if user.role != "manager":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only a Manager can do this")
    return user


ManagerUser = Annotated[User, Depends(require_manager)]
