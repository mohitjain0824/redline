"""Azure AI Content Safety Prompt Shields over REST, for document text and users' questions.

The Foundry resource serves it at /contentsafety/text:shieldPrompt, so by default the endpoint and key
are the Foundry ones. A failed call raises after its retries: nothing unchecked goes on to a model.
"""

import logging
import time
from collections.abc import Sequence
from typing import Any
from urllib.parse import urlsplit

import httpx

from app.observability.tracing import span
from app.settings import Settings

log = logging.getLogger("app.guardrails")

API_VERSION = "2024-09-01"
# Request limits: a prompt of 10,000 characters; up to 5 documents of 10,000 characters in total.
MAX_PROMPT_CHARS = 10_000
MAX_DOCUMENTS = 5
MAX_DOCUMENT_CHARS = 1_900
RECORD_CHARS = 1_000  # billing unit
RETRYABLE = {429, 500, 502, 503, 504}


class ShieldError(RuntimeError):
    """Prompt Shields could not be asked."""


class PromptShields:
    def __init__(
        self,
        endpoint: str,
        key: str,
        *,
        http_client: httpx.Client | None = None,
        max_retries: int = 4,
        sleep: Any = time.sleep,
    ) -> None:
        self.url = f"{endpoint.rstrip('/')}/contentsafety/text:shieldPrompt"
        self._key = key
        self._http = http_client or httpx.Client(timeout=30.0)
        self.max_retries = max_retries
        self._sleep = sleep
        self.requests = 0
        self.records = 0  # text records sent, the billing unit

    def _post(self, prompt: str, documents: Sequence[str]) -> dict[str, Any]:
        records = sum(-(-len(t) // RECORD_CHARS) for t in (prompt, *documents) if t)
        with span("guardrails.shield_prompt", attributes={"redline.text_records": records}):
            for attempt in range(self.max_retries + 1):
                try:
                    response = self._http.post(
                        self.url,
                        params={"api-version": API_VERSION},
                        headers={"Ocp-Apim-Subscription-Key": self._key},
                        json={"userPrompt": prompt, "documents": list(documents)},
                    )
                except httpx.TransportError as err:
                    if attempt == self.max_retries:
                        raise ShieldError(f"Prompt Shields unreachable: {type(err).__name__}") from err
                    self._sleep(2**attempt)
                    continue
                if response.status_code == 200:
                    self.requests += 1
                    self.records += records
                    return response.json()
                if response.status_code not in RETRYABLE or attempt == self.max_retries:
                    raise ShieldError(f"Prompt Shields returned {response.status_code}")
                wait = response.headers.get("retry-after")
                self._sleep(float(wait) if wait and wait.isdigit() else 2**attempt)
        raise AssertionError("unreachable")

    def attack_in_prompt(self, text: str) -> bool:
        """Whether a user's message tries to override the system's instructions."""
        body = self._post(text[:MAX_PROMPT_CHARS], [])
        return bool(body["userPromptAnalysis"]["attackDetected"])

    def attacks_in_documents(self, documents: Sequence[str]) -> list[bool]:
        """One answer per document (third-party text of at most MAX_DOCUMENT_CHARS each)."""
        found: list[bool] = []
        for start in range(0, len(documents), MAX_DOCUMENTS):
            batch = documents[start : start + MAX_DOCUMENTS]
            analysis = self._post("", batch)["documentsAnalysis"]
            found += [bool(a["attackDetected"]) for a in analysis]
        return found


def endpoint_and_key(settings: Settings) -> tuple[str, str]:
    """CONTENT_SAFETY_* when set, else the Foundry resource's own host and key."""
    endpoint = settings.content_safety_endpoint
    key = settings.content_safety_key.get_secret_value()
    if not endpoint and (base := settings.foundry_openai_base_url):
        parts = urlsplit(base)
        endpoint = f"{parts.scheme}://{parts.netloc}"
    return endpoint, key or settings.foundry_api_key.get_secret_value()


def make_shields(settings: Settings) -> PromptShields | None:
    if settings.prompt_shields == "off":
        log.warning("prompt shields are off: document text and questions are not screened")
        return None
    endpoint, key = endpoint_and_key(settings)
    if not endpoint or not key:
        log.warning("prompt shields are not configured: document text and questions are not screened")
        return None
    return PromptShields(endpoint, key)
