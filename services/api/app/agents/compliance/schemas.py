"""Typed output of the compliance agent. rule_id is an enum of the rule IDs retrieved for the clause."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, create_model

RiskLevel = Literal["low", "medium", "high", "critical"]
# A clause the agent could not assess (retrieval or model failure): shown to the analyst as such.
UNASSESSED = "unassessed"


class Assessment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    rule_id: str
    risk_level: RiskLevel
    rationale: str


def assessment_schema(rule_ids: list[str]) -> type[Assessment]:
    """A response schema that only allows the retrieved rule IDs, so the finding must cite one of them."""
    allowed = Literal[tuple(rule_ids)]  # type: ignore[valid-type]
    return create_model(
        "ComplianceAssessment",
        __base__=Assessment,
        rule_id=(allowed, Field(description="One of the retrieved rule IDs")),
        risk_level=(RiskLevel, ...),
        rationale=(str, Field(description="One or two sentences: the decisive term and the threshold")),
    )
