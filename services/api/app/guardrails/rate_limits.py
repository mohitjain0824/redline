"""Per-user request limits on the endpoints that spend model, Document Intelligence or queue quota.

One sliding one-minute window per endpoint and per user (the token's subject), in memory and per API
process, like the sign-in limit.
"""

from collections.abc import Callable
from dataclasses import dataclass

from fastapi import HTTPException, Request, status

from app.auth.deps import CurrentUser
from app.auth.limits import RateLimiter
from app.auth.tokens import User
from app.settings import Settings

WINDOW_SECONDS = 60.0
MESSAGES = {
    "upload": "Too many uploads this minute",
    "review": "Too many reviews started this minute",
    "chat": "Too many questions this minute",
    "search": "Too many searches this minute",
}


@dataclass(frozen=True)
class RateLimits:
    upload: RateLimiter
    review: RateLimiter
    chat: RateLimiter
    search: RateLimiter


def build_limits(settings: Settings) -> RateLimits:
    return RateLimits(
        upload=RateLimiter(settings.upload_rate_per_minute, WINDOW_SECONDS),
        review=RateLimiter(settings.review_rate_per_minute, WINDOW_SECONDS),
        chat=RateLimiter(settings.chat_rate_per_minute, WINDOW_SECONDS),
        search=RateLimiter(settings.search_rate_per_minute, WINDOW_SECONDS),
    )


def check_rate(request: Request, name: str, user: User) -> None:
    """Count one request for `user`, or refuse it with 429 and Retry-After."""
    wait = getattr(request.app.state.limits, name).take(user.sub)
    if wait:
        raise HTTPException(
            status.HTTP_429_TOO_MANY_REQUESTS, MESSAGES[name], headers={"Retry-After": str(wait)}
        )


def rate_limited(name: str) -> Callable[[Request, User], None]:
    """A route dependency that applies the `name` limit."""

    def limit(request: Request, user: CurrentUser) -> None:
        check_rate(request, name, user)

    return limit
