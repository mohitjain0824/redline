"""Paraphrase a clause-library clause without changing its legal effect (corpus building, M01)."""

from pydantic import BaseModel, ConfigDict

PROMPT_VERSION = "paraphrase_v1"

SYSTEM = (
    "You are a commercial contracts lawyer rewriting vendor contract clauses for a synthetic test corpus. "
    "Rewrite the clause so that it reads as if drafted by a different law firm, "
    "while keeping its legal effect exactly the same. Rules:\n"
    "- Keep every obligation, right, condition, exception and party exactly as it is. Do not add or remove "
    "any term, and do not make the clause more or less favourable to either party.\n"
    "- Keep every number and digit exactly as written, including numbers in brackets such as (30).\n"
    "- Keep every placeholder in curly braces, such as {annual_fees}, exactly as written.\n"
    "- Keep the defined terms Meridian and Vendor, and capitalised defined terms such as Services.\n"
    "- Vary the sentence structure and vocabulary substantially; do not copy whole sentences.\n"
    "- Use plain contract English. No headings, numbering or commentary.\n"
    "Return JSON only."
)


class Paraphrases(BaseModel):
    model_config = ConfigDict(extra="forbid")

    paraphrases: list[str]


def build_messages(text: str, clause_type: str, count: int) -> list[dict[str, str]]:
    return [
        {"role": "system", "content": SYSTEM},
        {
            "role": "user",
            "content": (
                f"Clause type: {clause_type}\n"
                f"Write {count} different paraphrases of this clause.\n\n"
                f"Clause:\n{text}"
            ),
        },
    ]
