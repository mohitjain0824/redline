"""make load, first half: the k6 load test (load/reviews.js) from the grafana/k6 Docker image.

10 reviews at once against the running stack (make up), about 10 minutes and USD 0.10 in model calls.
Nothing is installed on the machine; the summary is written to load/results/summary.json.
"""

import argparse
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
IMAGE = "grafana/k6:2.4.0"
CONTRACTS = ROOT / "data" / "contracts" / "dev"
LOAD = ROOT / "load"
# The API is bound to the host's loopback; Docker Desktop reaches it under this name.
DEFAULT_API = "http://host.docker.internal:8000"
PASSWORD_VARIABLES = ("DEMO_ANALYST_PASSWORD", "DEMO_MANAGER_PASSWORD")


def contract_files(folder: Path = CONTRACTS) -> list[str]:
    return sorted(p.name for p in folder.iterdir() if p.suffix in (".pdf", ".docx"))


def command(
    api: str, files: list[str], environ: dict[str, str], results: Path = LOAD / "results"
) -> list[str]:
    mounts = [(LOAD, "/load:ro"), (CONTRACTS, "/contracts:ro"), (results, "/results")]
    args = ["docker", "run", "--rm", "--add-host=host.docker.internal:host-gateway"]
    for source, target in mounts:
        args += ["--volume", f"{source}:{target}"]
    args += ["--env", f"API={api}", "--env", f"FILES={','.join(files)}"]
    # Named only, so a password never appears on a command line.
    for name in PASSWORD_VARIABLES:
        if environ.get(name):
            args += ["--env", name]
    return [*args, IMAGE, "run", "--quiet", "/load/reviews.js"]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--api", default=DEFAULT_API)
    args = parser.parse_args(argv)
    if shutil.which("docker") is None:
        print("FAIL docker is not installed or not on PATH")
        return 1
    results = LOAD / "results"
    results.mkdir(parents=True, exist_ok=True)
    return subprocess.run(
        command(args.api, contract_files(), dict(os.environ), results), check=False
    ).returncode


if __name__ == "__main__":
    sys.exit(main())
