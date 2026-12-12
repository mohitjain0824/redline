"""The Q&A answer the model writes. Its references are limited to what the tools actually returned."""

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, create_model


class Citation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["clause", "rule"]
    ref: str
    quote: str


class QAAnswer(BaseModel):
    model_config = ConfigDict(extra="forbid")

    answer: str
    answerable: bool
    citations: list[Citation]


def answer_schema(refs: list[str]) -> type[QAAnswer]:
    """A response schema whose citations can only name a clause number or rule ID in `refs`."""
    if not refs:
        return QAAnswer
    allowed = Literal[tuple(refs)]  # type: ignore[valid-type]
    citation = create_model(
        "QACitation",
        __base__=Citation,
        ref=(allowed, Field(description="A clause number or a rule ID from the evidence")),
    )
    return create_model("CitedAnswer", __base__=QAAnswer, citations=(list[citation], ...))
