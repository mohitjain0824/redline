"""Typed output of the redline agent."""

from pydantic import BaseModel, ConfigDict, Field


class RedlineDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")

    proposed_text: str = Field(description="Full replacement text for the clause body")
    change_summary: str = Field(description="One sentence: what changed and why")
