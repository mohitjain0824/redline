"""Rule-level playbook chunks: one search document per rule in data/playbook/rules.json."""

import json
from pathlib import Path

from pydantic import BaseModel

_PARENTS = Path(__file__).resolve().parents
# The repo root in a checkout. The API image is shallower; it sets PLAYBOOK_RULES_PATH instead.
REPO = _PARENTS[min(4, len(_PARENTS) - 1)]
RULES_JSON = REPO / "data" / "playbook" / "rules.json"


class RuleChunk(BaseModel):
    id: str
    rule_id: str
    clause_type: str
    risk_level: str
    title: str
    standard_position: str
    acceptable_fallback: str
    unacceptable_position: str
    approved_fallback_text: str
    source: str

    @property
    def content(self) -> str:
        """The searchable text: what the rule wants, tolerates and rejects."""
        return (
            f"{self.title}. Standard: {self.standard_position} "
            f"Acceptable fallback: {self.acceptable_fallback} "
            f"Unacceptable: {self.unacceptable_position}"
        )

    def search_document(self) -> dict[str, str]:
        return {
            "id": self.id,
            "rule_id": self.rule_id,
            "clause_type": self.clause_type,
            "risk_level": self.risk_level,
            "title": self.title,
            "content": self.content,
            "standard_position": self.standard_position,
            "acceptable_fallback": self.acceptable_fallback,
            "unacceptable_position": self.unacceptable_position,
            "approved_fallback_text": self.approved_fallback_text,
            "source": self.source,
        }


def load_chunks(path: Path = RULES_JSON) -> list[RuleChunk]:
    rules = json.loads(path.read_text(encoding="utf-8"))["rules"]
    return [
        RuleChunk(id=r["rule_id"], **{k: r[k] for k in RuleChunk.model_fields if k != "id"}) for r in rules
    ]


def chunks_by_id(path: Path = RULES_JSON) -> dict[str, RuleChunk]:
    return {c.rule_id: c for c in load_chunks(path)}
