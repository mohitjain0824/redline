"""Generate 3 paraphrases per base clause through the LLM wrapper and save them to paraphrases.json.

Run once with: make paraphrases. Clauses that already have 3 paraphrases are skipped, so a re-run
resumes after a failure and never regenerates saved text. Use --force to regenerate everything.
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from app.llm import LLMClient  # noqa: E402
from app.prompts.paraphrase_v1 import PROMPT_VERSION, Paraphrases, build_messages  # noqa: E402
from app.settings import Settings  # noqa: E402

from data.generator.library import (  # noqa: E402
    PARAPHRASES_JSON,
    PARAPHRASES_PER_CLAUSE,
    load_base,
    load_paraphrases,
    paraphrase_problems,
)

TEMPERATURE = 0.8
MAX_ATTEMPTS = 4


class ParaphraseError(RuntimeError):
    pass


def paraphrase_clause(client, clause: dict, count: int = PARAPHRASES_PER_CLAUSE) -> tuple[list[str], int]:
    """Return `count` valid paraphrases and the number of rejected candidates."""
    kept: list[str] = []
    rejected = 0
    for _ in range(MAX_ATTEMPTS):
        result, _stats = client.chat_structured(
            "main",
            build_messages(clause["text"], clause["clause_type"], count),
            Paraphrases,
            prompt_version=PROMPT_VERSION,
            temperature=TEMPERATURE,
        )
        for candidate in result.paraphrases:
            candidate = " ".join(candidate.split())
            if problems := paraphrase_problems(clause["text"], candidate, kept):
                rejected += 1
                print(f"   rejected {clause['id']}: {'; '.join(problems)}", file=sys.stderr)
                continue
            kept.append(candidate)
            if len(kept) == count:
                return kept, rejected
    raise ParaphraseError(f"{clause['id']}: only {len(kept)} valid paraphrases after {MAX_ATTEMPTS} attempts")


def merge_usage(previous: dict | None, run: dict) -> dict:
    if not previous:
        return run
    merged = {key: previous[key] + run[key] for key in ("calls", "prompt_tokens", "completion_tokens")}
    costs = (previous.get("cost_usd"), run.get("cost_usd"))
    merged["cost_usd"] = None if None in costs else round(sum(costs), 6)
    return merged


def save(data: dict) -> None:
    text = json.dumps(data, indent=2, ensure_ascii=False) + "\n"
    PARAPHRASES_JSON.write_text(text, encoding="utf-8", newline="\n")


def main(force: bool = False) -> int:
    settings = Settings()
    client = LLMClient(settings)
    data = {"paraphrases": {}} if force else load_paraphrases()
    data.update(
        prompt_version=PROMPT_VERSION,
        model=settings.model_main,
        temperature=TEMPERATURE,
    )
    store: dict[str, list[str]] = data.setdefault("paraphrases", {})
    rejected_total = data.get("rejected", 0)

    for clause in load_base():
        if len(store.get(clause["id"], [])) == PARAPHRASES_PER_CLAUSE:
            continue
        texts, rejected = paraphrase_clause(client, clause)
        store[clause["id"]] = texts
        rejected_total += rejected
        data["rejected"] = rejected_total
        save(data)
        print(f"OK {clause['id']}: {len(texts)} paraphrases ({rejected} rejected)")

    usage = client.ledger.summary()
    if usage["calls"]:
        data["usage"] = merge_usage(data.get("usage"), usage)
        save(data)
    total = sum(len(v) for v in store.values())
    print(f"paraphrases: {total} texts for {len(store)} clauses | this run: {usage}")
    return 0


if __name__ == "__main__":
    sys.exit(main(force="--force" in sys.argv))
