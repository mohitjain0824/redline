"""Parse the Vendor Contract Playbook Markdown into machine-readable rules (stdlib only).

The Markdown in data/playbook/src/ is the single source of truth; rules.json is generated from it.
"""

import json
import re
from pathlib import Path

PLAYBOOK_DIR = Path(__file__).resolve().parent
SOURCE = PLAYBOOK_DIR / "src" / "vendor-contract-playbook.md"
RULES_JSON = PLAYBOOK_DIR / "rules.json"

CLAUSE_TYPES = (
    "limitation_of_liability",
    "indemnity",
    "termination",
    "auto_renewal",
    "payment_terms",
    "sla_service_credits",
    "data_protection",
    "confidentiality",
    "ip_ownership",
    "subcontracting",
    "audit_rights",
    "governing_law",
)
RISK_LEVELS = ("low", "medium", "high", "critical")

FIELDS = {
    "Standard position": "standard_position",
    "Acceptable fallback": "acceptable_fallback",
    "Unacceptable position": "unacceptable_position",
    "Risk level": "risk_level",
    "Escalation": "escalation",
    "Approved fallback text": "approved_fallback_text",
}

SECTION = re.compile(r"^## \d+\. (?P<label>.+)$")
CLAUSE_TYPE = re.compile(r"^\*\*Clause type:\*\* `(?P<type>[a-z_]+)`$")
RULE = re.compile(r"^### (?P<id>[A-Z]{2,3}-\d{2}) (?P<title>.+)$")
FIELD = re.compile(r"^- \*\*(?P<name>[^*]+):\*\* (?P<value>.+)$")
VERSION = re.compile(r"^Version (?P<version>[\d.]+),")


class PlaybookError(ValueError):
    pass


def parse_rules(markdown: str) -> dict:
    version = None
    label = clause_type = None
    rules: list[dict] = []
    current: dict | None = None

    for raw in markdown.splitlines():
        line = raw.strip()
        if version is None and (m := VERSION.match(line)):
            version = m["version"]
        elif m := SECTION.match(line):
            label, clause_type, current = m["label"], None, None
        elif m := CLAUSE_TYPE.match(line):
            clause_type = m["type"]
        elif m := RULE.match(line):
            if clause_type is None:
                raise PlaybookError(f"rule {m['id']} appears before a clause type line")
            current = {
                "rule_id": m["id"],
                "clause_type": clause_type,
                "clause_type_label": label,
                "title": m["title"],
            }
            rules.append(current)
        elif current is not None and (m := FIELD.match(line)) and m["name"] in FIELDS:
            value = m["value"].strip()
            key = FIELDS[m["name"]]
            if key == "risk_level":
                value = value.lower()
            elif key == "approved_fallback_text":
                value = value.strip('"')
            current[key] = value

    for rule in rules:
        missing = [key for key in FIELDS.values() if not rule.get(key)]
        if missing:
            raise PlaybookError(f"{rule['rule_id']}: missing {', '.join(missing)}")
        if rule["risk_level"] not in RISK_LEVELS:
            raise PlaybookError(f"{rule['rule_id']}: unknown risk level {rule['risk_level']!r}")
        rule["source"] = "Vendor Contract Playbook"

    return {
        "playbook": "Meridian Bank Vendor Contract Playbook",
        "version": version,
        "clause_types": list(CLAUSE_TYPES),
        "rules": rules,
    }


def render_rules_json(markdown: str) -> str:
    return json.dumps(parse_rules(markdown), indent=2, ensure_ascii=False) + "\n"


def rules_json_is_current() -> bool:
    expected = render_rules_json(SOURCE.read_text(encoding="utf-8"))
    return RULES_JSON.exists() and RULES_JSON.read_text(encoding="utf-8") == expected


def load_rules() -> dict[str, dict]:
    data = json.loads(RULES_JSON.read_text(encoding="utf-8"))
    return {rule["rule_id"]: rule for rule in data["rules"]}
