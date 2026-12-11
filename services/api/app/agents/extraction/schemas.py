"""Typed outputs of the extraction agent, sent to the model as strict JSON-schema response formats."""

from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ClauseType(StrEnum):
    limitation_of_liability = "limitation_of_liability"
    indemnity = "indemnity"
    termination = "termination"
    auto_renewal = "auto_renewal"
    payment_terms = "payment_terms"
    sla_service_credits = "sla_service_credits"
    data_protection = "data_protection"
    confidentiality = "confidentiality"
    ip_ownership = "ip_ownership"
    subcontracting = "subcontracting"
    audit_rights = "audit_rights"
    governing_law = "governing_law"
    other = "other"


class ClauseLabel(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str = Field(description="The clause id exactly as given, e.g. c3")
    clause_type: ClauseType


class ClauseClassification(BaseModel):
    model_config = ConfigDict(extra="forbid")

    clauses: list[ClauseLabel]


class KeyFields(BaseModel):
    """The 7 key fields, plus the document type for the inbox."""

    model_config = ConfigDict(extra="forbid")

    doc_type: Literal["MSA", "SOW", "DPA", "other"]
    parties: list[str]
    effective_date: str | None = Field(description="YYYY-MM-DD")
    term: str | None
    renewal: str | None
    notice_period: str | None
    fees: str | None
    liability_cap: str | None

    def fields(self) -> dict[str, object]:
        return self.model_dump(exclude={"doc_type"})
