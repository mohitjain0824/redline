"""Sign-in and token checks: the demo issuer, the validator, Entra mode keys, and the limits."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fakes import bearer
from fastapi.testclient import TestClient

from app.auth import build_auth
from app.auth.issuer import KEY_FILE, DemoIssuer
from app.auth.limits import RateLimiter
from app.auth.tokens import InvalidToken, NoRole, TokenValidator
from app.auth.users import DemoDirectory
from app.settings import Settings


def issuer(tmp_path: Path, **kw) -> DemoIssuer:  # type: ignore[no-untyped-def]
    return DemoIssuer(tmp_path / "keys", kw.get("iss", "redline-demo"), kw.get("aud", "redline-api"), 60)


def test_a_demo_token_validates_to_its_user_and_role(tmp_path: Path) -> None:
    demo = issuer(tmp_path)
    token, expires = demo.mint("demo:priya", "priya", "manager")

    user = TokenValidator("redline-demo", "redline-api", demo).validate(token)

    assert (user.sub, user.name, user.role) == ("demo:priya", "priya", "manager")
    assert expires > datetime.now(UTC) + timedelta(minutes=59)
    claims = jwt.decode(token, options={"verify_signature": False})
    assert claims["roles"] == ["Manager"]  # Entra app-role shape


def test_the_signing_key_is_kept_and_reused(tmp_path: Path) -> None:
    first = issuer(tmp_path)
    token, _ = first.mint("demo:arun", "arun", "analyst")
    second = issuer(tmp_path)  # a restarted API reads the same key

    assert TokenValidator("redline-demo", "redline-api", second).validate(token).role == "analyst"
    assert (tmp_path / "keys" / KEY_FILE).exists()
    assert second.jwks()["keys"][0]["kid"] == first.kid


@pytest.mark.parametrize(
    "claims",
    [
        {"roles": ["Admin"]},
        {"roles": "Manager"},  # not a list
        {"roles": None},
    ],
)
def test_a_token_without_a_known_role_is_refused(tmp_path: Path, claims: dict) -> None:
    demo = issuer(tmp_path)
    now = datetime.now(UTC)
    body = {
        "iss": "redline-demo",
        "aud": "redline-api",
        "sub": "x",
        "iat": now,
        "exp": now + timedelta(hours=1),
    }
    token = jwt.encode(body | claims, demo.private_key, algorithm="RS256", headers={"kid": demo.kid})

    with pytest.raises(NoRole):
        TokenValidator("redline-demo", "redline-api", demo).validate(token)


def test_garbage_and_missing_claims_are_invalid(tmp_path: Path) -> None:
    demo = issuer(tmp_path)
    validator = TokenValidator("redline-demo", "redline-api", demo)
    now = datetime.now(UTC)
    no_exp = jwt.encode(
        {"iss": "redline-demo", "aud": "redline-api", "sub": "x", "iat": now, "roles": ["Manager"]},
        demo.private_key,
        algorithm="RS256",
        headers={"kid": demo.kid},
    )

    for token in ("not-a-jwt", "a.b.c", no_exp):
        with pytest.raises(InvalidToken):
            validator.validate(token)


def test_entra_mode_checks_the_tenant_keys(monkeypatch: pytest.MonkeyPatch, settings: Settings) -> None:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    seen: list[str] = []

    class FakeJwks:
        def __init__(self, url: str, **_kw) -> None:  # type: ignore[no-untyped-def]
            seen.append(url)

        def get_signing_key_from_jwt(self, _token: str):  # type: ignore[no-untyped-def]
            return type("K", (), {"key": key.public_key()})()

    monkeypatch.setattr(jwt, "PyJWKClient", FakeJwks)
    entra = settings.model_copy(
        update={"auth_mode": "entra", "entra_tenant_id": "tenant-1", "entra_client_id": "client-1"}
    )
    auth = build_auth(entra)
    now = datetime.now(UTC)
    token = jwt.encode(
        {
            "iss": "https://login.microsoftonline.com/tenant-1/v2.0",
            "aud": "client-1",
            "sub": "oid-1",
            "preferred_username": "priya@meridian.test",
            "roles": ["Manager"],
            "iat": now,
            "exp": now + timedelta(hours=1),
        },
        key,
        algorithm="RS256",
        headers={"kid": "k1"},
    )

    user = auth.validator.validate(token)

    assert (user.name, user.role) == ("priya@meridian.test", "manager")
    assert seen == ["https://login.microsoftonline.com/tenant-1/discovery/v2.0/keys"]
    assert auth.issuer is None


def test_login_gives_a_token_that_signs_in(client: TestClient) -> None:
    anonymous = TestClient(client.app)
    response = anonymous.post("/auth/login", json={"username": "Priya", "password": "manager-test-only"})

    assert response.status_code == 200
    body = response.json()
    assert body["user"] == {"name": "priya", "role": "manager"}
    assert response.headers["cache-control"] == "no-store"
    me = anonymous.get("/auth/me", headers={"Authorization": f"Bearer {body['access_token']}"})
    assert me.json() == {"name": "priya", "role": "manager"}


def test_wrong_passwords_are_refused_then_limited(client: TestClient) -> None:
    anonymous = TestClient(client.app)
    wrong = {"username": "arun", "password": "nope"}

    assert [anonymous.post("/auth/login", json=wrong).status_code for _ in range(5)] == [401] * 5
    limited = anonymous.post("/auth/login", json={"username": "arun", "password": "analyst-test-only"})
    assert limited.status_code == 429 and int(limited.headers["retry-after"]) > 0
    assert anonymous.post("/auth/login", json={"username": "ghost", "password": "x"}).status_code == 401


def test_a_user_without_a_password_cannot_sign_in() -> None:
    directory = DemoDirectory({"arun": "pw", "priya": ""})

    assert directory.verify("arun", "pw") is not None
    assert directory.verify("priya", "") is None
    assert "priya" not in directory.users


def test_everything_but_health_and_login_needs_a_token(client: TestClient) -> None:
    anonymous = TestClient(client.app)

    assert anonymous.get("/health").status_code == 200
    assert anonymous.get("/auth/jwks.json").json()["keys"][0]["alg"] == "RS256"
    for path in ("/contracts", "/approvals", "/auth/me"):
        response = anonymous.get(path)
        assert response.status_code == 401 and response.headers["www-authenticate"] == "Bearer"
    assert client.get("/contracts").status_code == 200  # the analyst client


def test_entra_mode_has_no_demo_sign_in(settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    from app.main import create_app

    monkeypatch.setattr(jwt, "PyJWKClient", lambda *_a, **_k: None)
    app = create_app(
        settings.model_copy(update={"auth_mode": "entra", "entra_tenant_id": "t", "entra_client_id": "c"})
    )
    anonymous = TestClient(app)

    assert anonymous.post("/auth/login", json={"username": "arun", "password": "x"}).status_code == 404
    assert anonymous.get("/auth/jwks.json").status_code == 404


def test_the_rate_limiter_slides() -> None:
    now = [0.0]
    limiter = RateLimiter(2, 60.0, clock=lambda: now[0])

    assert [limiter.take("u"), limiter.take("u")] == [0, 0]
    assert limiter.take("u") == 61
    assert limiter.take("other") == 0
    now[0] = 60.0
    assert limiter.take("u") == 0


def test_bearer_helper_matches_the_issuer(client: TestClient) -> None:
    assert (
        TestClient(client.app).get("/auth/me", headers=bearer(client.app, "manager")).json()["role"]
        == "manager"
    )
