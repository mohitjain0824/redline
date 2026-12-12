"""Who is calling. Until M07 (Entra ID) the user and role come from two development-only headers.

They are read only when DEV_AUTH_ENABLED is true. Without it every caller is an anonymous Analyst, so
nothing that needs a Manager can be done.
"""

from dataclasses import dataclass
from typing import Annotated, Literal, get_args

from fastapi import Depends, Header, HTTPException, Request, status

UserRole = Literal["analyst", "manager"]


@dataclass(frozen=True)
class User:
    name: str
    role: UserRole


def current_user(
    request: Request,
    x_dev_user: Annotated[str | None, Header(include_in_schema=False)] = None,
    x_dev_role: Annotated[str | None, Header(include_in_schema=False)] = None,
) -> User:
    if not request.app.state.settings.dev_auth_enabled:
        return User("anonymous", "analyst")
    role = (x_dev_role or "analyst").strip().lower()
    if role not in get_args(UserRole):
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Unknown role {role!r}")
    return User((x_dev_user or role).strip()[:120] or role, role)  # type: ignore[arg-type]


CurrentUser = Annotated[User, Depends(current_user)]
