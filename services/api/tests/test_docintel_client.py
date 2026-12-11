import hashlib
import json
from pathlib import Path

import httpx
import pytest
from fakes import layout_result
from pydantic import SecretStr

from app.ingest.docintel import DocIntelClient, DocIntelError, NotConfiguredError
from app.settings import Settings

ENDPOINT = "https://di.cognitiveservices.azure.com/"
OPERATION = "https://di.cognitiveservices.azure.com/documentintelligence/analyzeResults/abc"
RESULT = layout_result([("1. Fees", "sectionHeading", 1), ("Pay monthly.", None, 1)])


@pytest.fixture
def di_settings(settings: Settings) -> Settings:
    return settings.model_copy(update={"docintel_endpoint": ENDPOINT, "docintel_key": SecretStr("di-key")})


def client_with(settings: Settings, handler, cache_dir: Path | None = None) -> DocIntelClient:
    http = httpx.Client(transport=httpx.MockTransport(handler))
    return DocIntelClient(settings, http_client=http, cache_dir=cache_dir, sleep=lambda _s: None)


def scripted(responses: list[httpx.Response], seen: list[httpx.Request]):
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return responses.pop(0)

    return handler


def accepted() -> httpx.Response:
    return httpx.Response(202, headers={"Operation-Location": OPERATION})


def test_posts_base64_and_polls_until_succeeded(di_settings: Settings) -> None:
    seen: list[httpx.Request] = []
    responses = [
        accepted(),
        httpx.Response(200, json={"status": "running"}),
        httpx.Response(200, json={"status": "succeeded", "analyzeResult": RESULT}),
    ]
    client = client_with(di_settings, scripted(responses, seen))
    result, stats = client.analyze(b"%PDF-1", "sha")
    assert result == RESULT and stats.pages == 1 and not stats.cached
    post = seen[0]
    assert post.method == "POST"
    assert "prebuilt-layout:analyze?api-version=2024-11-30" in str(post.url)
    assert post.headers["Ocp-Apim-Subscription-Key"] == "di-key"
    assert json.loads(post.content) == {"base64Source": "JVBERi0x"}
    assert [r.method for r in seen[1:]] == ["GET", "GET"] and str(seen[1].url) == OPERATION
    assert client.parser == "docintel/prebuilt-layout/2024-11-30"


def test_retries_429_then_succeeds(di_settings: Settings) -> None:
    seen: list[httpx.Request] = []
    responses = [
        httpx.Response(429, headers={"Retry-After": "1"}),
        accepted(),
        httpx.Response(200, json={"status": "succeeded", "analyzeResult": RESULT}),
    ]
    result, _ = client_with(di_settings, scripted(responses, seen)).analyze(b"x", "sha")
    assert result == RESULT
    assert [r.method for r in seen] == ["POST", "POST", "GET"]


def test_failed_analysis_raises(di_settings: Settings) -> None:
    responses = [accepted(), httpx.Response(200, json={"status": "failed", "error": {"message": "bad"}})]
    with pytest.raises(DocIntelError, match="bad"):
        client_with(di_settings, scripted(responses, [])).analyze(b"x", "sha")


def test_rejected_request_raises(di_settings: Settings) -> None:
    responses = [httpx.Response(400, json={"error": {"message": "InvalidContent"}})]
    with pytest.raises(DocIntelError, match="InvalidContent"):
        client_with(di_settings, scripted(responses, [])).analyze(b"x", "sha")


def test_cache_hit_makes_no_call(di_settings: Settings, tmp_path: Path) -> None:
    seen: list[httpx.Request] = []
    responses = [accepted(), httpx.Response(200, json={"status": "succeeded", "analyzeResult": RESULT})]
    client = client_with(di_settings, scripted(responses, seen), cache_dir=tmp_path)
    data = b"%PDF-1 file"
    sha = hashlib.sha256(data).hexdigest()
    assert not client.is_cached(data)
    client.analyze(data, sha)
    assert client.is_cached(data)

    again, stats = client.analyze(data, sha)
    assert again == RESULT and stats.cached and stats.seconds >= 0
    assert len(seen) == 2  # the second analyze made no request


def test_missing_configuration(settings: Settings) -> None:
    with pytest.raises(NotConfiguredError):
        client_with(settings, scripted([], [])).analyze(b"x", "sha")
