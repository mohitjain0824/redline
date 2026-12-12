"""make seed-demo against a fake API: what it sends, and that a second run sends nothing."""

import json

import demo
import httpx
import pytest
import seed_demo

REVIEW = "22222222-2222-2222-2222-222222222222"


class FakeApi:
    def __init__(self, contracts: list[dict] | None = None) -> None:
        self.contracts = contracts or []
        self.posts: list[str] = []
        self.streams = 0

    def __call__(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if request.method == "POST":
            self.posts.append(path)
        if path == "/auth/login":
            user = json.loads(request.content)["username"]
            return httpx.Response(200, json={"access_token": user})
        if path == "/contracts" and request.method == "GET":
            return httpx.Response(200, json=self.contracts)
        if path == "/contracts":
            return httpx.Response(
                201, json={"id": "c1", "status": "ready", "page_count": 2, "clauses": [], "error": None}
            )
        if path == "/reviews":
            return httpx.Response(202, json={"id": REVIEW})
        if path.endswith("/events"):
            self.streams += 1
            kind = "review.paused" if self.streams == 1 else "review.done"
            data = {"pending": ["f1"]} if kind == "review.paused" else {}
            event = {"seq": self.streams, "type": kind, "data": data}
            return httpx.Response(200, text=f"data: {json.dumps(event)}\n\n")
        if path.endswith("/approval"):
            analyst = request.headers["authorization"] == "Bearer arun"
            return httpx.Response(403 if analyst else 200, json={})
        finding = {
            "id": "f1",
            "clause_ordinal": 1,
            "risk_level": "high",
            "rule_id": "LOL-01",
            "rationale": "One month.",
            "redline": {"proposed_text": "Twelve months.", "verified": True},
        }
        return httpx.Response(200, json={"findings": [finding], "pending_approvals": ["f1"]})


def client(api: FakeApi) -> httpx.Client:
    http = httpx.Client(base_url="https://api.example", transport=httpx.MockTransport(api))
    demo.sign_in(http)
    return http


@pytest.fixture(autouse=True)
def passwords(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("DEMO_ANALYST_PASSWORD", "a")
    monkeypatch.setenv("DEMO_MANAGER_PASSWORD", "m")


def test_the_finished_contract_is_uploaded_reviewed_and_approved() -> None:
    api = FakeApi()

    done = seed_demo.seed(client(api), seed_demo.DEV / "contract-01.pdf", approve=True)

    assert done == "contract-01.pdf: approved and done"
    assert api.posts[2:] == [
        "/contracts",
        "/reviews",
        f"/reviews/{REVIEW}/findings/f1/approval",  # refused as the Analyst
        f"/reviews/{REVIEW}/findings/f1/approval",  # decided as the Manager
    ]


def test_the_waiting_contract_is_left_for_the_manager() -> None:
    api = FakeApi()

    done = seed_demo.seed(client(api), seed_demo.DEV / "contract-02.pdf", approve=False)

    assert done == "contract-02.pdf: waiting for the Manager"
    assert not [p for p in api.posts if p.endswith("/approval")]


def test_a_second_run_changes_nothing() -> None:
    api = FakeApi(
        [
            {
                "id": "c1",
                "filename": "contract-01.pdf",
                "latest_review_id": REVIEW,
                "latest_review_status": "done",
            }
        ]
    )

    done = seed_demo.seed(client(api), seed_demo.DEV / "contract-01.pdf", approve=True)

    assert done == "contract-01.pdf: already there (done)"
    assert api.posts == ["/auth/login", "/auth/login"]


def test_the_seeds_are_dev_contracts_that_exist() -> None:
    for name, _ in seed_demo.SEEDS:
        assert (seed_demo.DEV / name).is_file()
