"""make ingest: parse every contract with Document Intelligence into data/ingested/<set>/<name>.json.

Results are cached in .cache/docintel/ by file hash, so a re-run spends no F0 page quota.
Usage: uv run --project services/api --env-file .env scripts/ingest.py [--set dev ...]
"""

import argparse
import logging
import sys
from pathlib import Path

from app.ingest.batch import SETS, contract_files, ingest_corpus, summary
from app.ingest.docintel import DocIntelClient
from app.settings import Settings

ROOT = Path(__file__).resolve().parent.parent


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--set", dest="sets", action="append", choices=SETS, help="default: all sets")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(name)s: %(message)s")

    settings = Settings()
    client = DocIntelClient(settings, cache_dir=ROOT / ".cache" / "docintel")
    files = contract_files(ROOT / "data" / "contracts", tuple(args.sets or SETS))
    result = ingest_corpus(files, client, ROOT / "data" / "ingested")
    print(summary(result))
    return 0 if result.parsed == result.total and result.total else 1


if __name__ == "__main__":
    sys.exit(main())
