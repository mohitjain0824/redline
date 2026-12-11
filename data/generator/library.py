"""Load the clause library (base clauses, boilerplate, saved paraphrases) and validate paraphrases."""

import difflib
import json
import re
from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[2]
LIBRARY_DIR = ROOT / "data" / "clause_library"
BASE_YAML = LIBRARY_DIR / "base.yaml"
BOILERPLATE_YAML = LIBRARY_DIR / "boilerplate.yaml"
PARAPHRASES_JSON = LIBRARY_DIR / "paraphrases.json"

VARIANTS = ("standard", "fallback", "high", "critical")
VARIANT_RISK = {"standard": "low", "fallback": "medium", "high": "high", "critical": "critical"}
PARAPHRASES_PER_CLAUSE = 3

PLACEHOLDER = re.compile(r"\{[a-z_]+\}")
NUMBER = re.compile(r"\d+(?:\.\d+)?")


def load_base() -> list[dict]:
    return yaml.safe_load(BASE_YAML.read_text(encoding="utf-8"))


def load_boilerplate() -> list[dict]:
    return yaml.safe_load(BOILERPLATE_YAML.read_text(encoding="utf-8"))


def load_paraphrases() -> dict:
    if not PARAPHRASES_JSON.exists():
        return {"paraphrases": {}}
    return json.loads(PARAPHRASES_JSON.read_text(encoding="utf-8"))


def placeholders(text: str) -> set[str]:
    return set(PLACEHOLDER.findall(text))


UNITS = {
    w: i
    for i, w in enumerate(
        "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen "
        "sixteen seventeen eighteen nineteen".split()
    )
}
TENS_WORDS = "twenty thirty forty fifty sixty seventy eighty ninety".split()
TENS = {w: 10 * i for i, w in enumerate(TENS_WORDS, start=2)}
WORD = re.compile(r"[a-z]+")
ONE_UNITS = ("month", "day", "year", "week", "hundred", "time", "business", "calendar")


def digit_values(text: str) -> set[float]:
    return {float(n) for n in NUMBER.findall(text)}


def word_values(text: str) -> set[float]:
    """Numbers written in words, e.g. 'forty-five' or 'one hundred and eighty'."""
    values: set[float] = set()
    current: int | None = None
    words = WORD.findall(text.lower().replace("-", " "))
    for i, word in enumerate(words):
        following = words[i + 1] if i + 1 < len(words) else ""
        if word == "one" and current is None and not following.startswith(ONE_UNITS):
            continue
        if word in UNITS or word in TENS:
            current = (current or 0) + UNITS.get(word, 0) + TENS.get(word, 0)
        elif word == "hundred" and current is not None:
            current *= 100
        elif word == "and" and current is not None and current >= 100:
            continue
        else:
            if current is not None:
                values.add(float(current))
            current = None
    if current is not None:
        values.add(float(current))
    return values


def numbers(text: str) -> set[float]:
    return digit_values(text) | word_values(text)


def paraphrase_problems(base: str, candidate: str, others: list[str] = ()) -> list[str]:
    """Reasons a paraphrase must be rejected; empty when it is acceptable."""
    problems = []
    candidate = candidate.strip()
    if placeholders(candidate) != placeholders(base):
        problems.append(f"placeholders {sorted(placeholders(candidate))} != {sorted(placeholders(base))}")
    if missing := numbers(base) - numbers(candidate):
        problems.append(f"numbers missing {sorted(missing)}")
    if added := digit_values(candidate) - numbers(base):
        problems.append(f"numbers added {sorted(added)}")
    ratio = len(candidate) / max(len(base), 1)
    if not 0.6 <= ratio <= 1.6:
        problems.append(f"length ratio {ratio:.2f} outside 0.6-1.6")
    if difflib.SequenceMatcher(None, base, candidate).ratio() > 0.9:
        problems.append("too close to the base text")
    if any(difflib.SequenceMatcher(None, other, candidate).ratio() > 0.9 for other in others):
        problems.append("too close to another paraphrase")
    return problems
