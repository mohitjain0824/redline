"""The redline of one finding as it moves through the redline -> verify loop."""

from dataclasses import dataclass, field
from typing import Any

from app.agents.redline.diff import DiffOp, word_diff


@dataclass
class RedlineResult:
    original_text: str
    rule_id: str | None
    proposed_text: str | None = None
    change_summary: str | None = None
    rounds: int = 0
    verified: bool = False
    verifier_risk_level: str | None = None
    verifier_notes: str | None = None
    attempts: list[dict[str, Any]] = field(default_factory=list)
    model: str | None = None
    prompt_version: str | None = None
    verifier_model: str | None = None
    verifier_prompt_version: str | None = None
    error: str | None = None

    @property
    def diff(self) -> list[DiffOp]:
        return word_diff(self.original_text, self.proposed_text) if self.proposed_text else []
