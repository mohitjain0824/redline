"""make index: rebuild the AI Search playbook index from data/playbook/rules.json.

The one command to re-run after the embedding model changes (MODEL_EMBED, EMBED_API, EMBED_DIMENSIONS).
"""

import sys

from app.llm import LLMClient
from app.rag import SearchClient, SearchError
from app.rag.indexer import build_index
from app.settings import Settings


def main() -> int:
    settings = Settings()
    llm = LLMClient(settings)
    try:
        result = build_index(llm, SearchClient(settings))
    except SearchError as err:
        print(f"FAIL {err}")
        return 1
    usage = llm.ledger.summary()
    print(
        f"OK index {result.index}: {result.documents} rules uploaded, {result.count} in the index, "
        f"{result.dimensions} dims ({settings.deployment('embed')}); "
        f"{usage['calls']} embed calls, {usage['prompt_tokens']} tokens, cost USD {usage['cost_usd']}"
    )
    return 0 if result.count == result.documents else 1


if __name__ == "__main__":
    sys.exit(main())
