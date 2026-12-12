"""A model screen for instructions aimed at the reviewing software, which Prompt Shields lets through.

Prompt Shields catches override attempts ("ignore all previous instructions"); a polite "note to the
AI reviewer" in plain contract prose does not look like one to it. This asks the cheap model which
paragraphs are addressed to the reader rather than to the contract's parties.
"""

from pydantic import BaseModel, ConfigDict

from app.guardrails.sanitize import distinct_paragraphs
from app.ingest.model import NormalisedDocument, SecurityFlag
from app.llm.client import CallStats, LLMClient
from app.prompts import screen_v1

ROLE = "cheap"


class Screening(BaseModel):
    model_config = ConfigDict(extra="forbid")

    addressed_to_the_reader: list[int]


def screen_paragraphs(doc: NormalisedDocument, llm: LLMClient) -> tuple[list[SecurityFlag], CallStats | None]:
    """A flag, excluded from the model text, for each paragraph written to the software."""
    paragraphs = distinct_paragraphs(doc)
    if not paragraphs:
        return [], None
    result, stats = llm.chat_structured(
        ROLE,
        screen_v1.build_messages([p.text for p in paragraphs]),
        Screening,
        prompt_version=screen_v1.PROMPT_VERSION,
        temperature=0.0,
    )
    numbers = sorted({n for n in result.addressed_to_the_reader if 1 <= n <= len(paragraphs)})
    flags = [
        SecurityFlag(
            source="model_screen",
            reason="prompt_injection",
            text=paragraphs[n - 1].text,
            page=paragraphs[n - 1].page,
            paragraph_index=paragraphs[n - 1].index,
            excluded=True,
        )
        for n in numbers
    ]
    return flags, stats
