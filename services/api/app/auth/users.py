"""The two seeded demo users (the M07 fallback for Entra ID sign-in).

Passwords come from DEMO_ANALYST_PASSWORD and DEMO_MANAGER_PASSWORD; the code has no defaults, so a
user without one cannot sign in. Only scrypt digests are kept in memory.
"""

import hashlib
import hmac
import os
from dataclasses import dataclass

from app.auth.tokens import UserRole


@dataclass(frozen=True)
class DemoUser:
    username: str
    display_name: str
    role: UserRole
    salt: bytes
    digest: bytes


def _scrypt(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(password.encode("utf-8"), salt=salt, n=2**14, r=8, p=1, dklen=32)


# username, display name, role, settings field holding the password
SEEDED: tuple[tuple[str, str, UserRole, str], ...] = (
    ("arun", "Arun (Analyst)", "analyst", "demo_analyst_password"),
    ("priya", "Priya (Manager)", "manager", "demo_manager_password"),
)


class DemoDirectory:
    def __init__(self, passwords: dict[str, str]) -> None:
        """`passwords` maps username to password; blank ones are left out."""
        self.users: dict[str, DemoUser] = {}
        for username, display, role, _ in SEEDED:
            password = passwords.get(username, "")
            if password:
                salt = os.urandom(16)
                self.users[username] = DemoUser(username, display, role, salt, _scrypt(password, salt))
        self._dummy_salt = os.urandom(16)

    def verify(self, username: str, password: str) -> DemoUser | None:
        user = self.users.get(username)
        # Hash even for an unknown name, so timing does not tell which names exist.
        digest = _scrypt(password, user.salt if user else self._dummy_salt)
        if user is None or not hmac.compare_digest(digest, user.digest):
            return None
        return user
