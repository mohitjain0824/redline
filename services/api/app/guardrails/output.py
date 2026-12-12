"""Check model output for leaked instructions: our system prompts, or the playbook copied wholesale.

A rationale may quote the rule it applies; a long run of a system prompt, or long runs from several
different rules, only appears when something asked the model to dump them.
"""

import logging
import re
from collections.abc import Iterable
from functools import lru_cache

log = logging.getLogger("app.guardrails")

PROMPT_RUN = 12  # consecutive words of a system prompt
RULE_RUN = 15  # consecutive words of one rule
MAX_RULES_QUOTED = 2
WITHHELD = "[Withheld: the model repeated its instructions or the playbook. Review this item by hand.]"


def _words(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.casefold())


def _runs(words: list[str], length: int) -> set[tuple[str, ...]]:
    return {tuple(words[i : i + length]) for i in range(len(words) - length + 1)}


@lru_cache(maxsize=1)
def _prompt_runs() -> frozenset[tuple[str, ...]]:
    from app.prompts import compliance_v4, qa_v1, redline_v1, summary_v1, verifier_v1

    prompts = (
        compliance_v4.SYSTEM,
        qa_v1.ANSWER_SYSTEM,
        redline_v1.SYSTEM,
        summary_v1.SYSTEM,
        verifier_v1.SYSTEM,
    )
    return frozenset().union(*(_runs(_words(p), PROMPT_RUN) for p in prompts))


def leaks(text: str, rule_texts: Iterable[str] = ()) -> str | None:
    """Why `text` must not be shown, or None."""
    words = _words(text)
    if _runs(words, PROMPT_RUN) & _prompt_runs():
        return "system prompt"
    mine = _runs(words, RULE_RUN)
    if mine and sum(bool(mine & _runs(_words(rule), RULE_RUN)) for rule in rule_texts) > MAX_RULES_QUOTED:
        return "playbook rules"
    return None
