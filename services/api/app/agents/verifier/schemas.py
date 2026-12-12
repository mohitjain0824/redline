"""Typed output of the verifier."""

from pydantic import BaseModel, ConfigDict, Field

from app.agents.compliance.schemas import RiskLevel


class Verdict(BaseModel):
    model_config = ConfigDict(extra="forbid")

    risk_level: RiskLevel
    issues: list[str] = Field(description="Problems found; empty when risk_level is low")

    @property
    def passes(self) -> bool:
        """A redline passes only when the proposed text meets the rule's standard position."""
        return self.risk_level == "low"
