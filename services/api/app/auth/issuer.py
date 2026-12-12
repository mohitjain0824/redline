"""The demo-mode token issuer: the API signs its own Entra-shaped tokens for the two demo users.

The RSA key is created on first use in `<storage_dir>/auth/` (a Compose volume locally), owner-only,
and is never logged. Its public half is published as a JWKS, as Entra ID publishes its keys.
"""

import hashlib
import json
import os
import threading
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import jwt
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives.asymmetric.rsa import RSAPrivateKey, RSAPublicKey

from app.auth.tokens import ALGORITHM, CLAIM_OF, InvalidToken, UserRole

KEY_FILE = "demo-signing-key.pem"


def _load_or_create(key_dir: Path) -> RSAPrivateKey:
    path = key_dir / KEY_FILE
    if not path.exists():
        key_dir.mkdir(parents=True, exist_ok=True)
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        pem = key.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
        )
        try:  # O_EXCL: if two processes race, the first file wins and both use it
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except FileExistsError:
            pass
        else:
            with os.fdopen(fd, "wb") as f:
                f.write(pem)
    loaded = serialization.load_pem_private_key(path.read_bytes(), password=None)
    if not isinstance(loaded, RSAPrivateKey):
        raise RuntimeError(f"{path.name} is not an RSA key")
    return loaded


class DemoIssuer:
    def __init__(self, key_dir: Path, issuer: str, audience: str, minutes: int) -> None:
        self.key_dir, self.issuer, self.audience, self.minutes = key_dir, issuer, audience, minutes
        self._key: RSAPrivateKey | None = None
        self._lock = threading.Lock()

    @property
    def private_key(self) -> RSAPrivateKey:
        with self._lock:
            if self._key is None:
                self._key = _load_or_create(self.key_dir)
            return self._key

    @property
    def public_key(self) -> RSAPublicKey:
        return self.private_key.public_key()

    @property
    def kid(self) -> str:
        der = self.public_key.public_bytes(
            serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo
        )
        return hashlib.sha256(der).hexdigest()[:16]

    def mint(
        self, sub: str, name: str, role: UserRole, *, now: datetime | None = None
    ) -> tuple[str, datetime]:
        now = now or datetime.now(UTC)
        expires = now + timedelta(minutes=self.minutes)
        claims = {
            "iss": self.issuer,
            "aud": self.audience,
            "sub": sub,
            "preferred_username": name,
            "roles": [CLAIM_OF[role]],
            "iat": int(now.timestamp()),
            "nbf": int(now.timestamp()),
            "exp": int(expires.timestamp()),
            "jti": uuid.uuid4().hex,
        }
        token = jwt.encode(claims, self.private_key, algorithm=ALGORITHM, headers={"kid": self.kid})
        return token, expires

    def jwks(self) -> dict[str, Any]:
        jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(self.public_key))
        return {"keys": [{**jwk, "kid": self.kid, "use": "sig", "alg": ALGORITHM}]}

    # KeySource: the validator asks which key signed a token.
    def key_for(self, token: str) -> Any:
        try:
            kid = jwt.get_unverified_header(token).get("kid")
        except jwt.PyJWTError:
            raise InvalidToken("malformed token") from None
        if kid != self.kid:
            raise InvalidToken("unknown signing key")
        return self.public_key
