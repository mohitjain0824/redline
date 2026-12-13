"""make index: embed every rule chunk through the wrapper and rebuild the AI Search index."""

import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from app.llm.client import LLMClient
from app.rag import cache
from app.rag.chunks import RULES_JSON, load_chunks
from app.rag.retriever import EMBED_BATCH
from app.rag.search import VECTOR_FIELD, SearchClient


@dataclass
class IndexResult:
    index: str
    documents: int
    dimensions: int
    count: int


def build_index(
    llm: LLMClient,
    search: SearchClient,
    rules_path: Path = RULES_JSON,
    *,
    sleep: Callable[[float], None] = time.sleep,
    settle_attempts: int = 20,
) -> IndexResult:
    chunks = load_chunks(rules_path)
    vectors: list[list[float]] = []
    for start in range(0, len(chunks), EMBED_BATCH):
        batch = chunks[start : start + EMBED_BATCH]
        embedded, _ = llm.embed([c.content for c in batch], input_type="search_document")
        vectors.extend(embedded)
    dimensions = len(vectors[0])
    search.recreate_index(dimensions)
    docs = [{**c.search_document(), VECTOR_FIELD: v} for c, v in zip(chunks, vectors, strict=True)]
    uploaded = search.upload(docs)
    cache.clear()
    # Uploads become searchable after a short delay; wait until the count settles.
    count = search.count()
    for _ in range(settle_attempts):
        if count >= uploaded:
            break
        sleep(1.0)
        count = search.count()
    return IndexResult(index=search.index, documents=uploaded, dimensions=dimensions, count=count)
