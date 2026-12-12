"""make demo: one review through the API and the worker, with its progress printed from the event log.

Needs the stack up (make up). Costs about USD 0.01 in model calls.
"""

import argparse
import sys
import time
from pathlib import Path
from typing import Any

import httpx

ROOT = Path(__file__).resolve().parents[1]
CONTRACT = ROOT / "data" / "contracts" / "dev" / "contract-01.pdf"
TIMEOUT_SECONDS = 15 * 60
PAUSED_OR_ENDED = ("review.paused", "review.done", "review.failed", "review.cancelled")


class DemoError(RuntimeError):
    pass


def check(response: httpx.Response) -> Any:
    if response.is_error:
        raise DemoError(f"{response.request.method} {response.request.url.path}: {response.status_code} "
                        f"{response.text[:300]}")  # fmt: skip
    return response.json()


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
        case _:
            return ", ".join(f"{k} {v}" for k, v in data.items())


class Follower:
    """Prints a review's events as they arrive, until it pauses or ends."""

    def __init__(self, api: httpx.Client, review_id: str) -> None:
        self.api, self.review_id = api, review_id
        self.seen = 0
        self.started = time.monotonic()

    def until(self, *types: str) -> str:
        deadline = time.monotonic() + TIMEOUT_SECONDS
        while time.monotonic() < deadline:
            path = f"/reviews/{self.review_id}/events/log"
            try:
                batch = check(self.api.get(path, params={"after": self.seen}))
            except httpx.TransportError:  # the API may be restarting: the log is still there
                batch = []
            for event in batch:
                self.seen = event["seq"]
                elapsed = time.monotonic() - self.started
                print(f"{elapsed:7.1f}s  {event['type']:<17} {describe(event)}", flush=True)
                if event["type"] in types:
                    return event["type"]
            if not batch:
                time.sleep(0.5)
        raise DemoError(f"no {' or '.join(types)} after {TIMEOUT_SECONDS} s: is the worker running?")


def show_pending(review: dict[str, Any]) -> list[dict[str, Any]]:
    pending = [f for f in review["findings"] if f["id"] in review["pending_approvals"]]
    print(f"\nPAUSED for approval: {len(pending)} high-risk item(s)")
    for f in pending:
        redline = f["redline"] or {}
        state = "redline passes the re-check" if redline.get("verified") else "no verified redline"
        print(f"  clause {f['clause_ordinal']:<3} {f['risk_level']:<9} {f['rule_id'] or '-':<7} {state}")
        print(f"      {f['rationale'][:150]}")
    return pending


def run(api: httpx.Client, path: Path) -> int:
    contract_id = upload(api, path)
    review_id = check(api.post("/reviews", json={"contract_id": contract_id}))["id"]
    print(f"Review {review_id} queued\n")
    follower = Follower(api, review_id)
    ended = follower.until(*PAUSED_OR_ENDED)
    review = check(api.get(f"/reviews/{review_id}"))
    if ended != "review.paused":
        print(f"FAIL the review did not pause on high risk (status {review['status']}: {review['error']})")
        return 1
    show_pending(review)
    print(f"\nReview {review_id}: {review['clause_count']} clauses, cost so far USD {review['cost_usd']}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api", default="http://localhost:8000")
    parser.add_argument("--file", type=Path, default=CONTRACT)
    args = parser.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    if "test" in args.file.resolve().parts:
        print("REFUSED: the held-out test set runs only at the gates")
        return 2
    with httpx.Client(base_url=args.api, timeout=30.0) as api:
        try:
            check(api.get("/health"))
            return run(api, args.file)
        except httpx.TransportError:
            print(f"FAIL no API at {args.api}: run make up first")
            return 1
        except DemoError as err:
            print(f"FAIL {err}")
            return 1


if __name__ == "__main__":
    sys.exit(main())
