"""make load, second half: 5 SSE reconnect tests (the first half is k6, scripts/k6.py).

It starts 5 reviews, follows their event streams, approves each paused review as a Manager, drops every
connection a few times, reconnects with Last-Event-ID, and compares what it received with the server's
event log. It also times the first streamed event. It exits non-zero at an error rate of 1% or more, on
any lost event, or when the median first event takes 2 s or more.

Needs the stack up (make up). About 5 minutes and USD 0.05 in model calls.
"""

import argparse
import json
import statistics
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx
from demo import ANALYST, ENDED, MANAGER, ROOT, sign_in

CONTRACTS = ROOT / "data" / "contracts" / "dev"
RECONNECT_TESTS = 5
MAX_FIRST_EVENT_SECONDS = 2.0
# Where the tested streams drop: after this many events, again after this many, and once more.
DROPS = ((2, 10, 30), (5, 25, 45), (8, 15, 40), (3, 35, 55), (12, 20, 50))
OFFLINE_SECONDS = 3.0  # long enough for events to pile up while disconnected
TIMEOUT_SECONDS = 45 * 60
MAX_ERROR_RATE = 0.01
TYPES = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}


class Tally:
    """HTTP requests made and failed, across threads."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.requests = 0
        self.failures: list[str] = []

    def add(self, failure: str | None = None) -> None:
        with self.lock:
            self.requests += 1
            if failure:
                self.failures.append(failure)


class Api:
    def __init__(self, client: httpx.Client, tally: Tally) -> None:
        self.client, self.tally = client, tally

    def call(self, method: str, url: str, **kwargs: Any) -> Any:
        try:
            response = self.client.request(method, url, **kwargs)
        except httpx.TransportError as err:
            self.tally.add(f"{method} {url}: {type(err).__name__}")
            raise
        failed = response.is_error
        self.tally.add(f"{method} {url}: {response.status_code} {response.text[:200]}" if failed else None)
        response.raise_for_status()
        return response.json()


@dataclass
class Run:
    name: str
    drops: tuple[int, ...] = ()
    review_id: str = ""
    status: str = "not started"
    error: str | None = None
    received: list[int] = field(default_factory=list)
    reconnects: int = 0
    lost: int = 0
    repeated: int = 0
    redline_errors: int = 0
    unassessed: int = 0
    findings: int = 0
    seconds: float = 0.0
    cost_usd: float = 0.0
    begun: float = 0.0
    first_event: float | None = None


def say(started: float, message: str) -> None:
    print(f"{time.monotonic() - started:7.1f}s  {message}", flush=True)


def upload(api: Api, path: Path, deadline: float) -> str:
    with path.open("rb") as handle:
        contract = api.call(
            "POST", "/contracts", files={"file": (path.name, handle.read(), TYPES[path.suffix])}
        )
    while contract["status"] not in ("ready", "failed"):
        if time.monotonic() > deadline:
            raise TimeoutError(f"{path.name} was not processed: is the worker running?")
        time.sleep(2)
        contract = api.call("GET", f"/contracts/{contract['id']}")
    if contract["status"] == "failed":
        raise RuntimeError(f"{path.name}: {contract['error']}")
    return contract["id"]


def approve(api: Api, review_id: str) -> int:
    pending = api.call("GET", f"/reviews/{review_id}")["pending_approvals"]
    for finding_id in pending:
        url = f"/reviews/{review_id}/findings/{finding_id}/approval"
        api.call("POST", url, json={"decision": "approve"}, headers=MANAGER)
    return len(pending)


def follow(api: Api, run: Run, started: float, deadline: float) -> None:
    """Read the review's stream to its end, approving at the pause and dropping where `run.drops` says."""
    drops = list(run.drops)
    seen = 0
    ended = False
    while not ended and time.monotonic() < deadline:
        dropped = False
        url = f"/reviews/{run.review_id}/events"
        try:
            with api.client.stream(
                "GET", url, headers={"Last-Event-ID": str(seen)}, timeout=httpx.Timeout(30.0, read=60.0)
            ) as response:
                api.tally.add(f"GET {url}: {response.status_code}" if response.is_error else None)
                response.raise_for_status()
                if response.status_code == 204:
                    return
                for line in response.iter_lines():
                    if not line.startswith("data: "):
                        continue
                    event = json.loads(line.removeprefix("data: "))
                    if run.first_event is None:
                        run.first_event = time.monotonic() - run.begun
                    seen = event["seq"]
                    run.received.append(seen)
                    if event["type"] == "review.paused":
                        say(started, f"{run.name} paused, approving {approve(api, run.review_id)}")
                    if event["type"] in ENDED:
                        ended = True
                        break
                    if drops and len(run.received) >= drops[0]:
                        drops.pop(0)
                        dropped = True
                        break
        except httpx.HTTPError as err:
            api.tally.add(f"stream {url}: {type(err).__name__}")
            time.sleep(1)
        if dropped:
            run.reconnects += 1
            time.sleep(OFFLINE_SECONDS)


def server_seqs(api: Api, review_id: str) -> list[int]:
    seqs: list[int] = []
    while True:
        batch = api.call("GET", f"/reviews/{review_id}/events/log", params={"after": seqs[-1] if seqs else 0})
        if not batch:
            return seqs
        seqs += [event["seq"] for event in batch]


def review(api: Api, run: Run, contract_id: str, started: float, deadline: float) -> None:
    begun = run.begun = time.monotonic()
    try:
        run.review_id = api.call("POST", "/reviews", json={"contract_id": contract_id}, headers=ANALYST)["id"]
        follow(api, run, started, deadline)
        detail = api.call("GET", f"/reviews/{run.review_id}")
        run.status, run.error = detail["status"], detail["error"]
        run.findings = detail["finding_count"]
        run.cost_usd = detail["cost_usd"] or 0.0
        run.unassessed = sum(f["risk_level"] == "unassessed" for f in detail["findings"])
        run.redline_errors = sum(bool((f["redline"] or {}).get("error")) for f in detail["findings"])
        logged = server_seqs(api, run.review_id)
        run.lost = len(set(logged) - set(run.received))
        run.repeated = len(run.received) - len(set(run.received))
    except Exception as err:  # one review's failure is a result, not the end of the test
        run.status, run.error = "failed", f"{type(err).__name__}: {err}"
    run.seconds = time.monotonic() - begun
    say(started, f"{run.name} {run.status} after {run.seconds:.0f} s")


def report(runs: list[Run], tally: Tally, seconds: float) -> int:
    header = f"{'contract':<16} {'status':<9} {'flagged':>7} {'events':>6} {'reconn':>6}"
    print(f"\n{header} {'lost':>4} {'secs':>5}")
    for r in runs:
        print(
            f"{r.name:<16} {r.status:<9} {r.findings:>7} {len(r.received):>6} {r.reconnects:>6} "
            f"{r.lost:>4} {r.seconds:>5.0f}"
        )
    failed = [r for r in runs if r.status != "done"]
    for r in failed:
        print(f"FAILED {r.name}: {r.error}")
    for failure in tally.failures[:10]:
        print(f"REQUEST {failure}")

    operations = tally.requests + len(runs)
    errors = len(tally.failures) + len(failed)
    rate = errors / operations if operations else 1.0
    tested = [r for r in runs if r.drops]
    lost = sum(r.lost for r in runs)
    reconnected = sum(r.reconnects > 0 for r in tested)
    print(
        f"\n{len(runs) - len(failed)}/{len(runs)} reviews done in {seconds / 60:.1f} min, "
        f"USD {sum(r.cost_usd for r in runs):.4f}"
    )
    print(f"error rate {rate:.2%} ({errors} of {operations}: requests plus reviews)")
    print(
        f"lost events {lost}, repeated {sum(r.repeated for r in runs)}, "
        f"{reconnected}/{len(tested)} reconnect tests ran ({sum(r.reconnects for r in tested)} reconnects)"
    )
    firsts = [r.first_event for r in runs if r.first_event is not None]
    first = statistics.median(firsts) if firsts else float("inf")
    print(f"first streamed event p50 {first:.2f} s, max {max(firsts, default=float('inf')):.2f} s")
    print(
        f"redline errors {sum(r.redline_errors for r in runs)}, "
        f"unassessed clauses {sum(r.unassessed for r in runs)}"
    )
    passed = (
        rate < MAX_ERROR_RATE
        and lost == 0
        and reconnected == len(tested) == RECONNECT_TESTS
        and first < MAX_FIRST_EVENT_SECONDS
    )
    print("PASS" if passed else "FAIL")
    return 0 if passed else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api", default="http://localhost:8000")
    args = parser.parse_args()
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")

    paths = sorted(p for p in CONTRACTS.iterdir() if p.suffix in TYPES)
    paths = paths[:RECONNECT_TESTS]
    runs = [Run(name=p.name, drops=DROPS[i]) for i, p in enumerate(paths)]
    started = time.monotonic()
    deadline = started + TIMEOUT_SECONDS
    tally = Tally()
    limits = httpx.Limits(max_connections=40, max_keepalive_connections=20)
    with httpx.Client(base_url=args.api, timeout=60.0, limits=limits) as client:
        api = Api(client, tally)
        try:
            api.call("GET", "/health")
            sign_in(client)
            with ThreadPoolExecutor(len(paths)) as pool:
                contract_ids = list(pool.map(lambda p: upload(api, p, deadline), paths))
                say(started, f"{len(contract_ids)} contracts ready; starting their reviews")
                jobs = zip(runs, contract_ids, strict=True)
                list(pool.map(lambda job: review(api, *job, started, deadline), jobs))
        except (httpx.HTTPError, RuntimeError, TimeoutError) as err:
            print(f"FAIL {type(err).__name__}: {err}")
            return 1
    return report(runs, tally, time.monotonic() - started)


if __name__ == "__main__":
    sys.exit(main())
