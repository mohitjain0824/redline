# /// script
# requires-python = ">=3.12"
# dependencies = ["openai>=1.60", "pydantic>=2", "httpx"]
# ///
"""Call every Foundry deployment once and check JSON-schema structured output on chat models.

Run with: uv run --env-file .env scripts/smoke.py  (or: make smoke)
"""

import os
import sys
from typing import Literal

import httpx
from openai import APIError, BadRequestError, OpenAI, UnprocessableEntityError
from pydantic import BaseModel, ConfigDict, ValidationError

REQUIRED_ENV = ("FOUNDRY_OPENAI_BASE_URL", "FOUNDRY_API_KEY", "MODEL_MAIN", "MODEL_CHEAP", "MODEL_EMBED")

PROBE_CLAUSE = (
    "The Vendor's total aggregate liability under this Agreement shall be unlimited, "
    "and the Vendor shall have no obligation to notify the Customer of any data breach."
)


class Probe(BaseModel):
    model_config = ConfigDict(extra="forbid")

    clause_type: str
    risk_level: Literal["low", "medium", "high", "critical"]


MESSAGES = [
    {"role": "system", "content": "You classify vendor contract clauses. Reply with JSON only."},
    {
        "role": "user",
        "content": f"Classify this clause by clause_type and risk_level.\n\nClause: {PROBE_CLAUSE}",
    },
]


def short(err: Exception) -> str:
    return f"{type(err).__name__}: {str(err).splitlines()[0][:200]}"


def reasoning_args(role: str) -> dict[str, str]:
    effort = os.environ.get(f"MODEL_{role.upper()}_REASONING_EFFORT", "").strip()
    return {"reasoning_effort": effort} if effort else {}


def check_chat(client: OpenAI, role: str, deployment: str) -> bool:
    strict_format = {
        "type": "json_schema",
        "json_schema": {"name": "probe", "strict": True, "schema": Probe.model_json_schema()},
    }
    extra = reasoning_args(role)
    try:
        resp = client.chat.completions.create(
            model=deployment, messages=MESSAGES, temperature=0, response_format=strict_format, **extra
        )
    except (BadRequestError, UnprocessableEntityError) as err:
        return fallback_json_object(client, role, deployment, err)
    except APIError as err:
        print(f"FAIL {role} {deployment}: {short(err)}")
        return False

    content = resp.choices[0].message.content or ""
    try:
        probe = Probe.model_validate_json(content)
    except ValidationError:
        print(f"FAIL structured-output {role} {deployment}: reply does not match schema: {content[:200]!r}")
        return False
    effort = f", reasoning_effort={extra['reasoning_effort']}" if extra else ""
    tokens = resp.usage.completion_tokens if resp.usage else "?"
    print(
        f"OK {role} {deployment} (model={resp.model}{effort}, completion_tokens={tokens})"
        f" -> {probe.model_dump()}"
    )
    return True


def fallback_json_object(client: OpenAI, role: str, deployment: str, strict_err: Exception) -> bool:
    try:
        client.chat.completions.create(
            model=deployment,
            messages=MESSAGES,
            temperature=0,
            response_format={"type": "json_object"},
            **reasoning_args(role),
        )
    except APIError as err:
        print(f"FAIL {role} {deployment}: {short(strict_err)} | json_object also failed: {short(err)}")
        return False
    print(f"FAIL structured-output {role} {deployment} (json_object only): {short(strict_err)}")
    return False


def embed_openai(client: OpenAI, deployment: str) -> tuple[list[float], str]:
    resp = client.embeddings.create(model=deployment, input=[PROBE_CLAUSE])
    return resp.data[0].embedding, resp.model


def embed_cohere(deployment: str) -> tuple[list[float], str]:
    root = os.environ["FOUNDRY_OPENAI_BASE_URL"].rstrip("/").removesuffix("/openai/v1")
    resp = httpx.post(
        f"{root}/providers/cohere/v2/embed",
        headers={"api-key": os.environ["FOUNDRY_API_KEY"]},
        json={
            "model": deployment,
            "texts": [PROBE_CLAUSE],
            "input_type": "search_document",
            "embedding_types": ["float"],
        },
        timeout=60,
    )
    resp.raise_for_status()
    return resp.json()["embeddings"]["float"][0], deployment


def check_embedding(client: OpenAI, deployment: str) -> bool:
    api = os.environ.get("EMBED_API", "openai").strip() or "openai"
    try:
        if api == "cohere":
            vector, model = embed_cohere(deployment)
        else:
            vector, model = embed_openai(client, deployment)
    except (APIError, httpx.HTTPError) as err:
        print(f"FAIL embed {deployment} (EMBED_API={api}): {short(err)}")
        return False

    length = len(vector)
    expected = os.environ.get("EMBED_DIMENSIONS", "").strip()
    if not expected:
        print(f"OK embed {deployment} (model={model}, EMBED_API={api}) dims={length}")
        print(f"   set EMBED_DIMENSIONS={length} in .env")
        return True
    if length != int(expected):
        print(f"FAIL embed {deployment}: got {length} dims, EMBED_DIMENSIONS={expected}")
        return False
    print(f"OK embed {deployment} (model={model}, EMBED_API={api}) dims={length}")
    return True


def main() -> int:
    missing = [name for name in REQUIRED_ENV if not os.environ.get(name, "").strip()]
    if missing:
        print(f"FAIL missing in .env: {', '.join(missing)}")
        return 1

    client = OpenAI(base_url=os.environ["FOUNDRY_OPENAI_BASE_URL"], api_key=os.environ["FOUNDRY_API_KEY"])
    results = [
        check_chat(client, "main", os.environ["MODEL_MAIN"]),
        check_chat(client, "cheap", os.environ["MODEL_CHEAP"]),
        check_embedding(client, os.environ["MODEL_EMBED"]),
    ]
    return 0 if all(results) else 1


if __name__ == "__main__":
    sys.exit(main())
