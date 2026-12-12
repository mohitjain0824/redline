"""Bearer token validation. One validator for both sign-in modes (ADR-005).

Tokens are RS256 JWTs shaped like Entra ID access tokens: `iss`, `aud`, `exp`, `iat`, `sub`, and an
app-roles claim `roles` holding "Analyst" or "Manager". Only RS256 is accepted, so `alg: none` and
HS256 signed with the public key (key confusion) are refused before any key is used.
"""

from dataclasses import dataclass
from typing import Any, Literal, Protocol

import jwt

UserRole = Literal["analyst", "manager"]
# App role values as they appear in the token's `roles` claim (Entra app roles use the same names).
ROLE_CLAIMS: dict[str, UserRole] = {"Analyst": "analyst", "Manager": "manager"}
CLAIM_OF: dict[UserRole, str] = {v: k for k, v in ROLE_CLAIMS.items()}
ALGORITHM = "RS256"


@dataclass(frozen=True)
class User:
    sub: str
    name: str
    role: UserRole


class InvalidToken(Exception):
    """Missing, malformed, expired, wrongly signed or meant for someone else: 401."""


class NoRole(Exception):
    """A valid token that carries no app role this API knows: 403."""


class KeySource(Protocol):
    def key_for(self, token: str) -> Any:
        """The public key that should have signed this token (by its `kid`)."""


class RemoteJwks:
    """Keys published at a JWKS URL (Entra ID: the tenant's discovery/v2.0/keys), cached."""

    def __init__(self, url: str) -> None:
        self._client = jwt.PyJWKClient(url, cache_keys=True, lifespan=3600)

    def key_for(self, token: str) -> Any:
        try:
            return self._client.get_signing_key_from_jwt(token).key
        except jwt.PyJWTError as err:
            raise InvalidToken(f"no signing key: {err}") from None


def role_of(claims: dict[str, Any]) -> UserRole:
    roles = claims.get("roles")
    if not isinstance(roles, list):
        raise NoRole("the token has no roles claim")
    known = {ROLE_CLAIMS[r] for r in roles if isinstance(r, str) and r in ROLE_CLAIMS}
    if "manager" in known:
        return "manager"
    if "analyst" in known:
        return "analyst"
    raise NoRole("the token has no Analyst or Manager role")


class TokenValidator:
    def __init__(self, issuer: str, audience: str, keys: KeySource, leeway_seconds: int = 30) -> None:
        if not issuer or not audience:
            raise ValueError("a token validator needs an issuer and an audience")
        self.issuer, self.audience, self.keys, self.leeway = issuer, audience, keys, leeway_seconds

    def validate(self, token: str) -> User:
        try:
            header = jwt.get_unverified_header(token)
        except jwt.PyJWTError:
            raise InvalidToken("malformed token") from None
        if header.get("alg") != ALGORITHM:
            raise InvalidToken(f"algorithm {header.get('alg')!r} is not accepted")
        key = self.keys.key_for(token)
        try:
            claims = jwt.decode(
                token,
                key,
                algorithms=[ALGORITHM],
                audience=self.audience,
                issuer=self.issuer,
                leeway=self.leeway,
                options={"require": ["exp", "iat", "iss", "aud", "sub"]},
            )
        except jwt.PyJWTError as err:
            raise InvalidToken(str(err)) from None
        role = role_of(claims)
        sub = str(claims["sub"])
        name = str(claims.get("preferred_username") or claims.get("name") or sub).strip()[:120] or sub
        return User(sub=sub, name=name, role=role)
