"""Redline agent: draft replacement text from the cited rule's approved fallback language."""

from app.agents.redline.schemas import RedlineDraft
from app.llm.client import CallStats, LLMClient
from app.prompts import redline_v1
from app.prompts.redline_v1 import RuleLike
from app.settings import Settings

PROMPT_VERSION = redline_v1.PROMPT_VERSION


class RedlineAgent:
    def __init__(self, llm: LLMClient, settings: Settings | None = None) -> None:
        self.llm = llm
        self.role = (settings or llm.settings).redline_role

    def draft(
        self,
        heading: str | None,
        text: str,
        rationale: str,
        rule: RuleLike,
        *,
        previous: str | None = None,
        issues: list[str] | None = None,
    ) -> tuple[RedlineDraft, CallStats]:
        draft, stats = self.llm.chat_structured(
            self.role,
            redline_v1.build_messages(heading, text, rationale, rule, previous=previous, issues=issues),
            RedlineDraft,
            prompt_version=PROMPT_VERSION,
            temperature=0.0,
        )
        proposed = draft.proposed_text.strip()
        if heading and proposed.startswith(heading.strip()):  # the model sometimes repeats the heading
            proposed = proposed[len(heading.strip()) :].strip()
        return RedlineDraft(proposed_text=proposed, change_summary=draft.change_summary.strip()), stats
