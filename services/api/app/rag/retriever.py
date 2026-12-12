"""Clause → playbook rules: embed the clause through the LLM wrapper, then query AI Search."""

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from opentelemetry import trace

from app.llm.client import LLMClient
from app.rag import cache
from app.rag.chunks import RULES_JSON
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
        """One vector per text; only texts not seen before are sent to the model, in one go."""
        keys = [(*self._model(), cache.text_key(t)) for t in texts]
        known = {k: v for k in keys if (v := cache.embeddings.get(k)) is not None}
        missing = {k: t for k, t in zip(keys, texts, strict=True) if k not in known}
        pending = list(missing.items())
        for start in range(0, len(pending), EMBED_BATCH):
            chunk = pending[start : start + EMBED_BATCH]
            vectors, _ = self.llm.embed([t for _, t in chunk], input_type="search_query")
            for (key, _), vector in zip(chunk, vectors, strict=True):
                cache.embeddings.put(key, vector)
                known[key] = vector
        trace.get_current_span().set_attribute("redline.embed_cache_hits", len(texts) - len(pending))
        return [known[k] for k in keys]

    def _model(self) -> tuple[str, int | None]:
        settings = self.search.settings
        return settings.deployment("embed"), settings.embed_dimensions

    def retrieve(
        self,
        text: str,
        clause_type: str | None,
        *,
        vector: list[float] | None = None,
        mode: RetrievalMode | None = None,
    ) -> list[RetrievedRule]:
        settings = self.search.settings
        key = (
            settings.search_endpoint,
            self.search.index,
            cache.rules_version(Path(settings.playbook_rules_path or RULES_JSON)),
            *self._model(),
            mode or self.mode,
            self.k,
            clause_type,
            cache.text_key(text),
        )
        ttl = settings.retrieval_cache_ttl_seconds
        if ttl > 0 and (cached := cache.results.get(key, ttl)) is not None:
            trace.get_current_span().set_attribute("redline.retrieval_cache_hit", True)
            return list(cached)
        if vector is None:
            vector = self.embed_queries([text])[0]
        hits = self.search.search(mode or self.mode, text, vector, self.k, clause_type)
        rules = [RetrievedRule.from_hit(h) for h in hits]
        # An empty answer is not kept: it is what a half-rebuilt index returns.
        if ttl > 0 and rules:
            cache.results.put(key, tuple(rules))
        return rules
