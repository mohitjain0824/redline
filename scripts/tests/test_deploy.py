"""make deploy's guards and pure parts. Nothing here reaches Azure."""

import json

import deploy
import pytest

API = "https://redline-api.example.azurecontainerapps.io"
WEB = "https://redline.example.azurestaticapps.net"


def test_only_the_project_resource_group_is_accepted() -> None:
    assert deploy.check_resource_group("rg-redline-dev") == "rg-redline-dev"
    with pytest.raises(deploy.DeployError, match="only to rg-redline-dev"):
        deploy.check_resource_group("rg-production")
    assert deploy.main(["--resource-group", "rg-production"]) == 1


def test_infrastructure_cannot_be_deployed_without_a_question() -> None:
    assert deploy.main(["--yes"]) == 1


@pytest.mark.parametrize(("answer", "expected"), [("y", True), (" YES ", True), ("", False), ("n", False)])
def test_only_yes_confirms(answer: str, expected: bool) -> None:
    assert deploy.confirm("?", lambda _q: answer) is expected


def test_a_closed_input_is_a_no() -> None:
    def closed(_question: str) -> str:
        raise EOFError

    assert deploy.confirm("?", closed) is False


def test_refusing_the_what_if_creates_nothing(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[str, ...]] = []

    def fake_az_json(*args: str, env=None):
        calls.append(args)
        return {"changes": [{"changeType": "Create", "resourceId": "/x/providers/Microsoft.App/a/b"}]}

    monkeypatch.setattr(deploy, "az_json", fake_az_json)

    with pytest.raises(deploy.DeployError, match="not confirmed"):
        deploy.bicep_stage("rg-redline-dev", "redline-apps", {}, ask=lambda _q: "n")

    assert [c[2] for c in calls] == ["what-if"]


def test_what_if_summary_lists_changes_and_counts_the_rest() -> None:
    text = deploy.summarize_what_if(
        {
            "changes": [
                {"changeType": "Create", "resourceId": "/s/providers/Microsoft.KeyVault/vaults/kv"},
                {"changeType": "Ignore", "resourceId": "/s/providers/Microsoft.Search/searchServices/x"},
            ]
        }
    )

    assert "Create   Microsoft.KeyVault/vaults/kv" in text and "searchServices" not in text
    assert "1 Create, 1 Ignore" in text


def test_the_deployed_build_points_at_the_deployed_api() -> None:
    ts = deploy.environment_ts(f"{API}/", WEB)

    assert f"apiUrl: '{API}'" in ts and f"redirectUri: '{WEB}'" in ts and "localhost" not in ts


@pytest.mark.parametrize("url", ["http://redline.example.io", "https://localhost:8000", ""])
def test_a_deployed_address_must_be_https_and_public(url: str) -> None:
    with pytest.raises(deploy.DeployError):
        deploy.environment_ts(url, WEB)


def test_the_content_security_policy_allows_only_the_api() -> None:
    template = (deploy.ROOT / "apps" / "web" / "staticwebapp.config.json").read_text(encoding="utf-8")

    config = json.loads(deploy.swa_config(template, API))

    policy = config["globalHeaders"]["Content-Security-Policy"]
    assert f"connect-src 'self' {API}" in policy and "__API_ORIGIN__" not in policy
    assert config["navigationFallback"]["rewrite"] == "/index.html"


def test_image_contexts_hold_only_what_the_images_copy(tmp_path) -> None:
    for image, (_, dockerfile, _) in deploy.CONTEXTS.items():
        context = deploy.stage_context(image, tmp_path / image)
        names = [p.name for p in context.rglob("*")]

        assert (context / dockerfile).exists()
        assert not [n for n in names if n.startswith(".env") or n in ("tests", ".venv", ".cache")]


def test_generated_secrets_differ_and_are_long() -> None:
    made = deploy.generated_secrets()

    assert set(made) == {
        "postgres-password",
        "demo-analyst-password",
        "demo-manager-password",
        "demo-signing-key",
    }
    assert made["demo-analyst-password"]() != made["demo-analyst-password"]()
    assert len(made["postgres-password"]()) >= 32
    assert "BEGIN " + "PRIVATE KEY" in made["demo-signing-key"]()


@pytest.mark.parametrize(
    ("override", "signed_in", "expected"),
    [
        ("alerts@example.com", "me@example.com", "alerts@example.com"),
        ("", "me@example.com\n", "me@example.com"),
        ("", "me_example.com#EXT#@tenant.onmicrosoft.com", ""),
        ("", "b1946ac9", ""),
    ],
)
def test_the_budget_address(override: str, signed_in: str, expected: str) -> None:
    assert deploy.budget_email(override, signed_in) == expected
