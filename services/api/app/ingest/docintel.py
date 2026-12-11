"""Azure AI Document Intelligence layout model over REST (httpx), with a result cache.

The free F0 tier reads only the first 2 pages of a PDF and silently drops the rest, so a PDF over
DOCINTEL_MAX_PAGES is refused before the call, and every result is checked for missing pages.
Raw results are cached by file SHA-256: re-ingesting a file costs no page quota.
"""

import base64
import hashlib
import json
import logging
import random
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx

from app.settings import Settings

log = logging.getLogger("app.ingest")

MODEL_ID = "prebuilt-layout"
RETRYABLE = {408, 429, 500, 502, 503, 504}


class DocIntelError(RuntimeError):
    """Document Intelligence could not analyse the file."""


class NotConfiguredError(DocIntelError):
    """DOCINTEL_ENDPOINT or DOCINTEL_KEY is missing."""


@dataclass
class AnalyzeStats:
    seconds: float
    cached: bool
    pages: int


class DocIntelClient:
    def __init__(
        self,
        settings: Settings,
        *,
        http_client: httpx.Client | None = None,
        cache_dir: Path | None = None,
        sleep: Any = time.sleep,
        poll_interval: float = 1.0,
        max_retries: int = 5,
    ) -> None:
        self.settings = settings
        self._http = http_client or httpx.Client(timeout=30.0)
        self._cache_dir = cache_dir
        self._sleep = sleep
        self._poll_interval = poll_interval
        self._max_retries = max_retries

    @property
    def parser(self) -> str:
        return f"docintel/{MODEL_ID}/{self.settings.docintel_api_version}"

    def analyze(self, data: bytes, sha256: str) -> tuple[dict[str, Any], AnalyzeStats]:
        cached = self._cache_get(sha256)
        if cached is not None:
            result = cached["analyzeResult"]
            pages = len(result.get("pages", []))
            return result, AnalyzeStats(seconds=cached["seconds"], cached=True, pages=pages)

        endpoint = self.settings.docintel_endpoint.rstrip("/")
        key = self.settings.docintel_key.get_secret_value()
        if not endpoint or not key:
            raise NotConfiguredError("Set DOCINTEL_ENDPOINT and DOCINTEL_KEY in .env")

        started = time.perf_counter()
        url = (
            f"{endpoint}/documentintelligence/documentModels/{MODEL_ID}:analyze"
            f"?api-version={self.settings.docintel_api_version}"
        )
        body = {"base64Source": base64.b64encode(data).decode("ascii")}
        resp = self._request("POST", url, key, json=body)
        if resp.status_code != 202 or "operation-location" not in resp.headers:
            raise DocIntelError(f"analyze returned {resp.status_code}: {_error_text(resp)}")
        operation = resp.headers["operation-location"]

        deadline = started + self.settings.docintel_timeout_seconds
        while True:
            self._sleep(self._poll_interval)
            poll = self._request("GET", operation, key)
            if poll.status_code != 200:
                raise DocIntelError(f"poll returned {poll.status_code}: {_error_text(poll)}")
            payload = poll.json()
            state = payload.get("status")
            if state == "succeeded":
                result = payload["analyzeResult"]
                break
            if state == "failed":
                raise DocIntelError(f"analysis failed: {payload.get('error', {}).get('message', 'unknown')}")
            if time.perf_counter() > deadline:
                raise DocIntelError("analysis timed out")

        seconds = time.perf_counter() - started
        self._cache_put(sha256, {"seconds": seconds, "analyzeResult": result})
        return result, AnalyzeStats(seconds=seconds, cached=False, pages=len(result.get("pages", [])))

    def _request(self, method: str, url: str, key: str, **kwargs: Any) -> httpx.Response:
        headers = {"Ocp-Apim-Subscription-Key": key}
        for attempt in range(self._max_retries + 1):
            try:
                resp = self._http.request(method, url, headers=headers, **kwargs)
            except httpx.TransportError:
                if attempt == self._max_retries:
                    raise
            else:
                if resp.status_code not in RETRYABLE or attempt == self._max_retries:
                    return resp
                log.warning("document intelligence %s returned %s, retrying", method, resp.status_code)
                retry_after = resp.headers.get("retry-after")
                if retry_after and retry_after.isdigit():
                    self._sleep(float(retry_after))
                    continue
            self._sleep(min(30.0, 1.0 * 2**attempt) * (0.5 + random.random() / 2))
        raise AssertionError("unreachable")

    def is_cached(self, data: bytes) -> bool:
        path = self._cache_path(hashlib.sha256(data).hexdigest())
        return bool(path and path.exists())

    def _cache_path(self, sha256: str) -> Path | None:
        return self._cache_dir / f"{sha256}.json" if self._cache_dir else None

    def _cache_get(self, sha256: str) -> dict[str, Any] | None:
        path = self._cache_path(sha256)
        if path and path.exists():
            return json.loads(path.read_text(encoding="utf-8"))
        return None

    def _cache_put(self, sha256: str, result: dict[str, Any]) -> None:
        path = self._cache_path(sha256)
        if path:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(result), encoding="utf-8")


def _error_text(resp: httpx.Response) -> str:
    try:
        return resp.json().get("error", {}).get("message", resp.text[:200])
    except ValueError:
        return resp.text[:200]
