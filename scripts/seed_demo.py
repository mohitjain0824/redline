# /// script
# requires-python = ">=3.12"
# dependencies = ["httpx>=0.27"]
# ///
"""make seed-demo: two reviewed dev contracts on the deployed app, so both demo users have something
to see: one finished (approved, with memo and DOCX) and one waiting for the Manager.

The address and the demo passwords are read from Azure (rg-redline-dev). With --api the passwords
come from DEMO_ANALYST_PASSWORD and DEMO_MANAGER_PASSWORD instead. Re-running skips contracts that
are already there. About USD 0.02 in model calls the first time.
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import demo
import httpx

RESOURCE_GROUP = "rg-redline-dev"
DEV = demo.ROOT / "data" / "contracts" / "dev"
# (contract, approve): True finishes the review as the Manager; False leaves it for them.
SEEDS = (("contract-01.pdf", True), ("contract-02.pdf", False))
PASSWORD_SECRETS = {
    "DEMO_ANALYST_PASSWORD": "demo-analyst-password",
    "DEMO_MANAGER_PASSWORD": "demo-manager-password",
}


def az(*args: str) -> Any:
    path = shutil.which("az")
    if path is None:
        raise demo.DemoError("the Azure CLI is needed (or pass --api)")
    done = subprocess.run(
        [path, *args, "--only-show-errors", "--output", "json"], capture_output=True, text=True, check=False
    )
    if done.returncode != 0:
        raise demo.DemoError(f"az {' '.join(args[:3])} failed: {done.stderr.strip()[-500:]}")
    return json.loads(done.stdout)


def from_azure() -> str:
    """Put the demo passwords in this process's environment and return the API's address."""
    vaults = az("keyvault", "list", "--resource-group", RESOURCE_GROUP)
    if len(vaults) != 1:
        raise demo.DemoError(f"expected one Key Vault in {RESOURCE_GROUP}: run make deploy first")
    for variable, secret in PASSWORD_SECRETS.items():
        shown = az("keyvault", "secret", "show", "--vault-name", vaults[0]["name"], "--name", secret)
        os.environ[variable] = shown["value"]
    api = az("containerapp", "show", "--name", "redline-api", "--resource-group", RESOURCE_GROUP)
    return f"https://{api['properties']['configuration']['ingress']['fqdn']}"


def seed(api: httpx.Client, path: Path, approve: bool) -> str:
    """One contract up to its wanted state. Returns what was done."""
    contracts = demo.check(api.get("/contracts"))
    found = next((c for c in contracts if c["filename"] == path.name), None)
    if found and found["latest_review_id"]:
        return f"{path.name}: already there ({found['latest_review_status']})"
    contract_id = found["id"] if found else demo.upload(api, path)
    body = {"contract_id": contract_id}
    review_id = demo.check(api.post("/reviews", json=body, headers=demo.ANALYST))["id"]
    follower = demo.Follower(api, review_id)
    if follower.until("review.paused", *demo.ENDED) != "review.paused":
        return f"{path.name}: finished without pausing, nothing to approve"
    if not approve:
        return f"{path.name}: waiting for the Manager"
    pending = demo.show_pending(demo.check(api.get(f"/reviews/{review_id}")))
    demo.decide(api, review_id, pending)
    ended = follower.until(*demo.ENDED)
    if ended != "review.done":
        raise demo.DemoError(f"{path.name}: the review ended with {ended}")
    return f"{path.name}: approved and done"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--api", help="an API address; default: the deployed one, read from Azure")
    args = parser.parse_args(argv)
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    try:
        url = args.api or from_azure()
        # A cold start, then document processing, take longer than a local stack.
        with httpx.Client(base_url=url, timeout=180.0) as api:
            demo.check(api.get("/health"))
            demo.sign_in(api)
            for name, approve in SEEDS:
                print(seed(api, DEV / name, approve))
    except (demo.DemoError, httpx.HTTPError) as err:
        print(f"FAIL {err}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
