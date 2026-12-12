"""A finding must cite a rule that was retrieved for its clause, or it is rejected and retried."""

import logging
from collections.abc import Callable
from typing import Any

log = logging.getLogger("app.guardrails")

Messages = list[dict[str, Any]]


def correction(cited: str, allowed: list[str]) -> str:
    return (
        f"You cited {cited}, which is not one of the rules given. Assess the clause again and cite "
        f"one of: {', '.join(allowed)}."
    )


def assess_citing_retrieved[T](
    ask: Callable[[Messages], tuple[T, Any]], messages: Messages, allowed: list[str]
) -> tuple[T, list[Any], bool]:
    """Ask once, and once more if the cited rule was not retrieved: (answer, calls, citation valid)."""
    result, stats = ask(messages)
    calls = [stats]
    cited = result.rule_id  # type: ignore[attr-defined]
    if cited in allowed:
        return result, calls, True
    log.warning("finding rejected: cites %s, not in retrieved %s; retrying", cited, allowed)
    retry = [*messages, {"role": "user", "content": correction(cited, allowed)}]
    result, stats = ask(retry)
    calls.append(stats)
    valid = result.rule_id in allowed  # type: ignore[attr-defined]
    if not valid:
        log.warning("finding rejected again: cites %s", result.rule_id)  # type: ignore[attr-defined]
    return result, calls, valid
