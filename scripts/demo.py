"""make demo: one review through the API and the worker, from upload to a redlined DOCX.

It uploads a contract, queues a review, prints its live event stream until it pauses on high risk,
decides each item as a Manager, follows the stream to the end and saves the memo and the DOCX in
.cache/demo/. Needs the stack up (make up). Costs about USD 0.01 in model calls.
"""

import argparse
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parents[1]
CONTRACT = ROOT / "data" / "contracts" / "dev" / "contract-01.pdf"
OUTPUT = ROOT / ".cache" / "demo"
TIMEOUT_SECONDS = 15 * 60
ENDED = ("review.done", "review.failed", "review.cancelled")
# Authorization headers for the two seeded demo users, filled by sign_in().
ANALYST: dict[str, str] = {}
MANAGER: dict[str, str] = {}
# The stack's local-only defaults (docker-compose.yml); set the same variables to override both.
PASSWORDS = {
    "arun": ("DEMO_ANALYST_PASSWORD", "analyst-local-only"),
    "priya": ("DEMO_MANAGER_PASSWORD", "manager-local-only"),
}
EXTRA_WORDING = " Any change to this clause needs Meridian's written consent."


class DemoError(RuntimeError):
    pass


def check(response: httpx.Response) -> Any:
    if response.is_error:
        response.read()
        request = response.request
        raise DemoError(f"{request.method} {request.url.path}: {response.status_code} {response.text[:300]}")
    return response.json()


def sign_in(api: httpx.Client) -> None:
    """Sign in as both demo users; the Analyst's token becomes the client's default."""
    for username, headers in (("arun", ANALYST), ("priya", MANAGER)):
        variable, default = PASSWORDS[username]
        body = {"username": username, "password": os.environ.get(variable) or default}
        token = check(api.post("/auth/login", json=body))["access_token"]
        headers.clear()
        headers["Authorization"] = f"Bearer {token}"
    api.headers.update(ANALYST)


def upload(api: httpx.Client, path: Path) -> str:
    with path.open("rb") as handle:
        contract = check(api.post("/contracts", files={"file": (path.name, handle, "application/pdf")}))
    deadline = time.monotonic() + TIMEOUT_SECONDS
    while contract["status"] not in ("ready", "failed"):
        if time.monotonic() > deadline:
            raise DemoError("the contract was not processed in time: is the worker running?")
        time.sleep(1)
        contract = check(api.get(f"/contracts/{contract['id']}"))
    if contract["status"] == "failed":
        raise DemoError(f"the contract could not be processed: {contract['error']}")
    print(f"Uploaded {path.name}: {contract['page_count']} pages, {len(contract['clauses'])} clauses")
    return contract["id"]


def describe(event: dict[str, Any]) -> str:
    data = event["data"]
    match event["type"]:
        case "step.started" | "step.finished":
            extra = ", ".join(f"{k} {v}" for k, v in data.items() if k not in ("step", "by_risk"))
            if risks := data.get("by_risk"):
                extra = ", ".join(f"{level} {n}" for level, n in risks.items() if n)
            return f"{data['step']:<12} {extra}"
        case "clause.assessed":
            return f"clause {data['clause']:<3} {data['risk_level']:<10} {data['rule_id'] or '-'}"
        case "redline.drafted":
            return f"clause {data['clause']:<3} draft {data['round']} of {data['rule_id']}"
        case "redline.verified":
            verdict = "passes" if data["passed"] else "does not pass"
            return f"clause {data['clause']:<3} draft {data['round']} {verdict} the re-check"
        case "llm.call":
            cost = data.get("cost_usd")
            return (
                f"{data['agent']:<12} {data['model']:<22} {data['prompt_tokens']:>5} in "
                f"{data['completion_tokens']:>4} out {data['latency_ms']:>6} ms"
                + (f"  USD {cost:.5f}" if cost is not None else "")
            )
        case "review.paused":
            return f"{len(data['pending'])} item(s) wait for a Manager"
        case "approval.decided":
            return f"clause {data['clause']:<3} {data['decision']} by {data['by']}, {data['remaining']} left"
        case _:
            return ", ".join(f"{k} {v}" for k, v in data.items())


class Follower:
    """Prints a review's event stream, reconnecting with Last-Event-ID, until a given event."""

    def __init__(self, api: httpx.Client, review_id: str) -> None:
        self.api, self.review_id = api, review_id
        self.seen = 0
        self.started = time.monotonic()

    def until(self, *types: str) -> str:
        deadline = time.monotonic() + TIMEOUT_SECONDS
        while time.monotonic() < deadline:
            try:
                if found := self._read(types):
                    return found
            except httpx.TransportError:  # the API may be restarting: nothing is lost
                time.sleep(1)
        raise DemoError(f"no {' or '.join(types)} after {TIMEOUT_SECONDS} s: is the worker running?")

    def _read(self, types: tuple[str, ...]) -> str | None:
        with self.api.stream(
            "GET",
            f"/reviews/{self.review_id}/events",
            headers={"Last-Event-ID": str(self.seen)},
            timeout=httpx.Timeout(30.0, read=60.0),
        ) as response:
            if response.status_code == 204:
                raise DemoError(f"the review ended before {' or '.join(types)}")
            if response.is_error:
                check(response)
            for line in response.iter_lines():
                if not line.startswith("data: "):
                    continue
                event = json.loads(line.removeprefix("data: "))
                self.seen = event["seq"]
                elapsed = time.monotonic() - self.started
                print(f"{elapsed:7.1f}s  {event['type']:<17} {describe(event)}", flush=True)
                if event["type"] in types:
                    return event["type"]
        return None


def show_pending(review: dict[str, Any]) -> list[dict[str, Any]]:
    pending = [f for f in review["findings"] if f["id"] in review["pending_approvals"]]
    print(f"\nPAUSED for approval: {len(pending)} high-risk item(s)")
    for f in pending:
        redline = f["redline"] or {}
        state = "redline passes the re-check" if redline.get("verified") else "no verified redline"
        print(f"  clause {f['clause_ordinal']:<3} {f['risk_level']:<9} {f['rule_id'] or '-':<7} {state}")
        print(f"      {f['rationale'][:150]}")
    return pending


def decisions(pending: list[dict[str, Any]]) -> list[tuple[dict[str, Any], dict[str, str]]]:
    """Approve, edit and reject in turn, so the demo shows all three."""
    plan = []
    for n, finding in enumerate(pending):
        choice = ("approve", "edit", "reject")[n % 3]
        body = {"decision": choice}
        if choice == "edit":
            proposed = (finding["redline"] or {}).get("proposed_text") or finding["rationale"]
            body["edited_text"] = proposed + EXTRA_WORDING
        if choice == "reject":
            body["comment"] = "Demo: the vendor will not move on this; escalate."
        plan.append((finding, body))
    return plan


def decide(api: httpx.Client, review_id: str, pending: list[dict[str, Any]]) -> None:
    print("\nDeciding as demo-manager:")
    for finding, body in decisions(pending):
        url = f"/reviews/{review_id}/findings/{finding['id']}/approval"
        refused = api.post(url, json=body, headers=ANALYST)
        if refused.status_code != 403:
            raise DemoError(f"an Analyst must be refused, got {refused.status_code}")
        check(api.post(url, json=body, headers=MANAGER))
        print(f"  clause {finding['clause_ordinal']:<3} {body['decision']}")
    print()


def memo_text(review: dict[str, Any]) -> str:
    memo = review["memo"]
    lines = [
        f"# Risk memo: review {review['id']}",
        "",
        f"**{memo['headline']}**",
        "",
        f"Highest risk: {memo['highest_risk']}",
        "",
        memo["summary"],
        "",
        "## Key risks",
        "",
    ]
    for r in memo["key_risks"]:
        lines.append(f"- Clause {r['clause']} ({r['risk_level']}, {r['rule_id']}): {r['issue']}")
        lines.append(f"  {r['resolution']}")
    lines += ["", "## Recommendation", "", memo["recommendation"], "", "## Open items", ""]
    lines += [f"- {item}" for item in memo["open_items"]] or ["- None"]
    return "\n".join(lines) + "\n"


def save_outputs(api: httpx.Client, review: dict[str, Any]) -> None:
    OUTPUT.mkdir(parents=True, exist_ok=True)
    memo_path = OUTPUT / f"memo-{review['id'][:8]}.md"
    memo_path.write_text(memo_text(review), encoding="utf-8")
    response = api.get(f"/reviews/{review['id']}/export.docx", headers=ANALYST)
    if response.is_error:
        check(response)
    docx_path = OUTPUT / f"review-{review['id'][:8]}-redlines.docx"
    docx_path.write_bytes(response.content)
    print(f"Memo: {memo_path.relative_to(ROOT).as_posix()}")
    print(f"DOCX: {docx_path.relative_to(ROOT).as_posix()} ({len(response.content)} bytes)")


def run(api: httpx.Client, path: Path, approve: bool) -> int:
    contract_id = upload(api, path)
    review_id = check(api.post("/reviews", json={"contract_id": contract_id}, headers=ANALYST))["id"]
    print(f"Review {review_id} queued\n")
    follower = Follower(api, review_id)
    ended = follower.until("review.paused", *ENDED)
    review = check(api.get(f"/reviews/{review_id}"))
    if ended != "review.paused":
        print(f"FAIL the review did not pause on high risk (status {review['status']}: {review['error']})")
        return 1
    pending = show_pending(review)
    if not approve:
        print(f"\nLeft paused. Review {review_id}: cost so far USD {review['cost_usd']}")
        return 0

    decide(api, review_id, pending)
    follower.until(*ENDED)
    review = check(api.get(f"/reviews/{review_id}"))
    if review["status"] != "done" or not review["memo"]:
        print(f"FAIL the review ended {review['status']}: {review['error']}")
        return 1
    print(f"\n{review['memo']['headline']}")
    print(f"{review['memo']['recommendation']}\n")
    save_outputs(api, review)
    audit = check(api.get(f"/reviews/{review_id}/audit"))
    print("Audit log: " + ", ".join(f"{e['action']} ({e['actor']})" for e in audit))
    print(
        f"\nDONE review {review_id}: {review['clause_count']} clauses, {review['finding_count']} flagged, "
        f"USD {review['cost_usd']}"
    )
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api", default="http://localhost:8000")
    parser.add_argument("--file", type=Path, default=CONTRACT)
    parser.add_argument("--no-approve", action="store_true", help="stop at the approval pause")
    args = parser.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if "test" in args.file.resolve().parts:
        print("REFUSED: the held-out test set runs only at the gates")
        return 2
    with httpx.Client(base_url=args.api, timeout=30.0) as api:
        try:
            check(api.get("/health"))
            sign_in(api)
            return run(api, args.file, not args.no_approve)
        except httpx.TransportError as err:
            print(f"FAIL no API at {args.api} ({type(err).__name__}): run make up first")
            return 1
        except DemoError as err:
            print(f"FAIL {err}")
            return 1


if __name__ == "__main__":
    sys.exit(main())
