"""The memo: what the model writes (MemoDraft) and what is stored and shown (Memo).

The model writes prose only. Clause numbers, rules, risk levels and what was decided come from the
database, so the memo cannot misstate them.
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, create_model


class DraftRisk(BaseModel):
    model_config = ConfigDict(extra="forbid")

    clause: int
    issue: str


class MemoDraft(BaseModel):
    model_config = ConfigDict(extra="forbid")

    headline: str
    summary: str
    risks: list[DraftRisk]
    recommendation: str


def memo_schema(clauses: list[int]) -> type[MemoDraft]:
    """A response schema whose risk entries can only name the flagged clauses."""
    allowed = Literal[tuple(clauses)]  # type: ignore[valid-type]
    risk = create_model(
        "MemoRisk",
        __base__=DraftRisk,
        clause=(allowed, Field(description="The clause number")),
        issue=(str, Field(description="One sentence on what the clause would let happen")),
    )
    return create_model("RiskMemoDraft", __base__=MemoDraft, risks=(list[risk], ...))


class KeyRisk(BaseModel):
    clause: int
    heading: str | None
    rule_id: str | None
    rule_title: str | None
    risk_level: str
    issue: str
    resolution: str


class Memo(BaseModel):
    # Starts with the signing position, which code decides: nothing may be open.
    headline: str
    ready_to_sign: bool
    highest_risk: str
    summary: str
    recommendation: str
    key_risks: list[KeyRisk]
    open_items: list[str]
    model: str | None
    prompt_version: str | None
