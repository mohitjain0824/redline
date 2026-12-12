"""Who is calling: bearer tokens, the demo issuer, and the role checks (ADR-005)."""

from dataclasses import dataclass
from pathlib import Path

from app.auth.issuer import DemoIssuer
from app.auth.limits import RateLimiter
from app.auth.tokens import InvalidToken, NoRole, RemoteJwks, TokenValidator, User, UserRole
from app.auth.users import SEEDED, DemoDirectory
from app.settings import Settings

__all__ = ["Auth", "InvalidToken", "NoRole", "User", "UserRole", "build_auth"]

# Failed sign-ins allowed per username in the window before 429.
LOGIN_FAILURES, LOGIN_WINDOW_SECONDS = 5, 300.0


@dataclass
class Auth:
    mode: str
    validator: TokenValidator
    issuer: DemoIssuer | None
    directory: DemoDirectory | None
    login_failures: RateLimiter
    chat: RateLimiter


def build_auth(settings: Settings) -> Auth:
    chat = RateLimiter(settings.chat_rate_per_minute, 60.0)
    failures = RateLimiter(LOGIN_FAILURES, LOGIN_WINDOW_SECONDS)
    if settings.auth_mode == "entra":
        validator = TokenValidator(
            settings.token_issuer,
            settings.token_audience,
            RemoteJwks(settings.entra_jwks_url),
            settings.auth_leeway_seconds,
        )
        return Auth("entra", validator, None, None, failures, chat)

    key_dir = Path(settings.auth_key_dir or Path(settings.storage_dir) / "auth")
    issuer = DemoIssuer(key_dir, settings.token_issuer, settings.token_audience, settings.auth_token_minutes)
    passwords = {name: getattr(settings, field).get_secret_value() for name, _, _, field in SEEDED}
    validator = TokenValidator(
        settings.token_issuer, settings.token_audience, issuer, settings.auth_leeway_seconds
    )
    return Auth("demo", validator, issuer, DemoDirectory(passwords), failures, chat)
