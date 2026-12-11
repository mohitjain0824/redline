"""Clause → playbook rules: embed the clause through the LLM wrapper, then query AI Search."""

from dataclasses import dataclass
from typing import Any

from app.llm.client import LLMClient
from app.rag.search import RetrievalMode, SearchClient

EMBED_BATCH = 96  # Cohere v2 embed accepts at most 96 texts per call


@dataclass(frozen=True)
class RetrievedRule:
    rule_id: str
    clause_type: str
    risk_level: str
    title: str
    standard_position: str
    acceptable_fallback: str
    unacceptable_position: str
    approved_fallback_text: str
    score: float

    @classmethod
    def from_hit(cls, hit: dict[str, Any]) -> "RetrievedRule":
        return cls(
            rule_id=hit["rule_id"],
            clause_type=hit["clause_type"],
            risk_level=hit["risk_level"],
            title=hit["title"],
            standard_position=hit["standard_position"],
            acceptable_fallback=hit["acceptable_fallback"],
            unacceptable_position=hit["unacceptable_position"],
            approved_fallback_text=hit["approved_fallback_text"],
            score=float(hit.get("@search.score", 0.0)),
        )


class Retriever:
    def __init__(self, llm: LLMClient, search: SearchClient, mode: RetrievalMode, k: int = 3) -> None:
        self.llm, self.search, self.mode, self.k = llm, search, mode, k

    def embed_queries(self, texts: list[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for start in range(0, len(texts), EMBED_BATCH):
            batch, _ = self.llm.embed(texts[start : start + EMBED_BATCH], input_type="search_query")
            vectors.extend(batch)
        return vectors

    def retrieve(
        self,
        text: str,
        clause_type: str | None,
        *,
        vector: list[float] | None = None,
        mode: RetrievalMode | None = None,
    ) -> list[RetrievedRule]:
        if vector is None:
            vector = self.embed_queries([text])[0]
        hits = self.search.search(mode or self.mode, text, vector, self.k, clause_type)
        return [RetrievedRule.from_hit(h) for h in hits]
