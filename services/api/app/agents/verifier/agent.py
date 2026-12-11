"""Verifier: re-check a redline against the same rule that flagged the clause."""

from app.agents.verifier.schemas import Verdict
from app.llm.client import CallStats, LLMClient
from app.prompts import verifier_v1
from app.prompts.redline_v1 import RuleLike
from app.settings import Settings

PROMPT_VERSION = verifier_v1.PROMPT_VERSION


class Verifier:
    def __init__(self, llm: LLMClient, settings: Settings | None = None) -> None:
        self.llm = llm
        self.role = (settings or llm.settings).verifier_role

    def check(self, rule: RuleLike, proposed_text: str) -> tuple[Verdict, CallStats]:
        return self.llm.chat_structured(
            self.role,
            verifier_v1.build_messages(rule, proposed_text),
            Verdict,
            prompt_version=PROMPT_VERSION,
            temperature=0.0,
        )
