"""Ingest the contract corpus (make ingest): every file in the chosen sets to normalised JSON.

Only counts, timings and file names are printed: test-set content is never shown.
"""

import statistics
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path

from app.ingest.docintel import DocIntelClient
from app.ingest.pipeline import IngestError, file_format, ingest_bytes, page_units

SETS = ("dev", "test", "messy", "attack")


@dataclass
class BatchResult:
    parsed: int = 0
    failed: list[str] = field(default_factory=list)
    pages: int = 0
    page_units: int = 0
    new_page_units: int = 0  # units sent to Document Intelligence this run (not from the cache)
    seconds_per_page: list[float] = field(default_factory=list)
    hidden_flags: int = 0

    @property
    def total(self) -> int:
        return self.parsed + len(self.failed)


def contract_files(contracts_dir: Path, sets: tuple[str, ...] = SETS) -> list[tuple[str, Path]]:
    files = []
    for set_name in sets:
        for path in sorted((contracts_dir / set_name).glob("contract-*")):
            if path.suffix in (".pdf", ".docx"):
                files.append((set_name, path))
    return files


def ingest_corpus(
    files: list[tuple[str, Path]],
    client: DocIntelClient,
    out_dir: Path,
    echo: Callable[[str], None] = print,
) -> BatchResult:
    result = BatchResult()
    for set_name, path in files:
        label = f"{set_name}/{path.name}"
        data = path.read_bytes()
        try:
            fmt = file_format(path.name)
            units = page_units(data, fmt)
            cached_before = client.is_cached(data)
            doc = ingest_bytes(data, path.name, client)
        except IngestError as err:
            result.failed.append(label)
            echo(f"FAIL {err}")
            continue
        target = out_dir / set_name / f"{path.stem}.json"
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(doc.model_dump_json(indent=1), encoding="utf-8")
        result.parsed += 1
        result.pages += doc.page_count
        result.page_units += units
        result.new_page_units += 0 if cached_before else units
        result.hidden_flags += len(doc.hidden_text_flags)
        if doc.seconds_per_page is not None:
            result.seconds_per_page.append(doc.seconds_per_page)
        cached = " (cached)" if cached_before else ""
        echo(f"OK   {label}: {doc.page_count} pages, {doc.seconds_per_page} s/page{cached}")
    return result


def summary(result: BatchResult) -> str:
    sp = result.seconds_per_page
    mean = f"{statistics.mean(sp):.2f}" if sp else "n/a"
    p95 = f"{max(sp):.2f}" if sp else "n/a"
    return (
        f"parsed {result.parsed} of {result.total} files | {result.pages} pages | "
        f"seconds per page: mean {mean}, max {p95} | page units {result.page_units} "
        f"({result.new_page_units} sent this run) | hidden-text flags {result.hidden_flags}"
    )
