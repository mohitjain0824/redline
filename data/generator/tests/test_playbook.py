import re
from collections import Counter

import pytest

from data.playbook.rules import (
    CLAUSE_TYPES,
    RISK_LEVELS,
    SOURCE,
    PlaybookError,
    load_rules,
    parse_rules,
    rules_json_is_current,
)


@pytest.fixture(scope="module")
def parsed() -> dict:
    return parse_rules(SOURCE.read_text(encoding="utf-8"))


def test_sixty_rules_five_per_type(parsed: dict) -> None:
    rules = parsed["rules"]
    assert len(rules) == 60
    assert Counter(r["clause_type"] for r in rules) == {t: 5 for t in CLAUSE_TYPES}


def test_rule_ids_unique_and_well_formed(parsed: dict) -> None:
    ids = [r["rule_id"] for r in parsed["rules"]]
    assert len(set(ids)) == len(ids)
    assert all(re.fullmatch(r"[A-Z]{2,3}-\d{2}", i) for i in ids)


def test_every_rule_complete(parsed: dict) -> None:
    for rule in parsed["rules"]:
        assert rule["risk_level"] in RISK_LEVELS
        for key in ("standard_position", "acceptable_fallback", "unacceptable_position", "escalation"):
            assert len(rule[key]) > 10, (rule["rule_id"], key)
        assert len(rule["approved_fallback_text"]) > 40
        assert not rule["approved_fallback_text"].startswith('"')


def test_each_type_has_high_and_critical_rules(parsed: dict) -> None:
    for clause_type in CLAUSE_TYPES:
        levels = {r["risk_level"] for r in parsed["rules"] if r["clause_type"] == clause_type}
        assert {"high", "critical"} <= levels, clause_type


def test_rules_json_is_current() -> None:
    assert rules_json_is_current(), "run make contracts to regenerate data/playbook/rules.json"
    assert len(load_rules()) == 60


def test_missing_field_is_an_error() -> None:
    markdown = "## 1. Test\n\n**Clause type:** `indemnity`\n\n### IND-99 Broken\n\n- **Risk level:** High\n"
    with pytest.raises(PlaybookError, match="IND-99"):
        parse_rules(markdown)
