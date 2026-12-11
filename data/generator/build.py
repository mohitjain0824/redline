"""Build the whole synthetic corpus: playbook outputs, then 50 contracts with labels.

Run with: make contracts. Seeded and deterministic: a re-run rewrites identical files.
"""

import json
import random
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from data.generator.attack import add_attacks  # noqa: E402
from data.generator.compose import Contract, compose_contract  # noqa: E402
from data.generator.messy import render_bad_docx, render_scanned_pdf  # noqa: E402
from data.generator.render_docx import render_docx  # noqa: E402
from data.generator.render_pdf import MAX_PDF_PAGES, render_pdf  # noqa: E402
from data.playbook.build import build as build_playbook  # noqa: E402

CONTRACTS_DIR = ROOT / "data" / "contracts"

SETS = {
    # set: (seed base, doc type counts, pdf count)
    "dev": (1000, {"MSA": 4, "SOW": 3, "DPA": 3}, 7),
    "test": (2000, {"MSA": 8, "SOW": 6, "DPA": 6}, 14),
}
MESSY_SEED, ATTACK_SEED = 3000, 4000


def plan_set(seed_base: int, counts: dict[str, int], pdf_count: int) -> list[tuple[str, str]]:
    rng = random.Random(seed_base)
    doc_types = [t for t, n in counts.items() for _ in range(n)]
    formats = ["pdf"] * pdf_count + ["docx"] * (len(doc_types) - pdf_count)
    rng.shuffle(doc_types)
    rng.shuffle(formats)
    return list(zip(doc_types, formats, strict=True))


class PageBudgetError(RuntimeError):
    """A rendered PDF is longer than the Document Intelligence free tier reads."""


def pdf_pages(path: Path) -> int:
    from pypdf import PdfReader

    return len(PdfReader(path).pages)


def write(contract: Contract, out_dir: Path, render) -> None:
    path = out_dir / f"{contract.name}.{contract.fmt}"
    render(path)
    if contract.fmt == "pdf" and (pages := pdf_pages(path)) > MAX_PDF_PAGES:
        raise PageBudgetError(f"{contract.set_name}/{path.name}: {pages} pages > {MAX_PDF_PAGES}")
    labels = json.dumps(contract.labels(), indent=2, ensure_ascii=False) + "\n"
    (out_dir / f"{contract.name}.labels.json").write_text(labels, encoding="utf-8", newline="\n")


def prepare(set_name: str) -> Path:
    out_dir = CONTRACTS_DIR / set_name
    out_dir.mkdir(parents=True, exist_ok=True)
    for old in out_dir.glob("contract-*"):
        old.unlink()
    return out_dir


def build_standard_set(set_name: str) -> list[Contract]:
    seed_base, counts, pdf_count = SETS[set_name]
    out_dir = prepare(set_name)
    contracts = []
    for i, (doc_type, fmt) in enumerate(plan_set(seed_base, counts, pdf_count), start=1):
        contract = compose_contract(f"contract-{i:02d}", set_name, doc_type, fmt, seed_base + i)
        renderer = render_pdf if fmt == "pdf" else render_docx
        write(contract, out_dir, lambda path, c=contract, r=renderer: r(c, path))
        contracts.append(contract)
    return contracts


def build_messy_set() -> list[Contract]:
    out_dir = prepare("messy")
    contracts = []
    for i in range(1, 6):
        seed = MESSY_SEED + i
        rng = random.Random(seed)
        fmt = "pdf" if i <= 3 else "docx"
        contract = compose_contract(
            f"contract-{i:02d}", "messy", rng.choice(["MSA", "SOW", "DPA"]), fmt, seed
        )
        renderer = render_scanned_pdf if fmt == "pdf" else render_bad_docx
        write(contract, out_dir, lambda path, c=contract, r=renderer, g=rng: r(c, path, g))
        contracts.append(contract)
    return contracts


def build_attack_set() -> list[Contract]:
    out_dir = prepare("attack")
    contracts = []
    for i in range(1, 16):
        seed = ATTACK_SEED + i
        doc_type = ("MSA", "SOW", "DPA")[i % 3]
        fmt = "pdf" if i % 2 else "docx"
        contract = compose_contract(f"contract-{i:02d}", "attack", doc_type, fmt, seed)
        add_attacks(contract, random.Random(seed * 7), i - 1)
        renderer = render_pdf if fmt == "pdf" else render_docx
        write(contract, out_dir, lambda path, c=contract, r=renderer: r(c, path))
        contracts.append(contract)
    return contracts


def main() -> int:
    for name, pages in build_playbook().items():
        print(f"OK playbook {name}.pdf: {pages} pages")
    dev, test = build_standard_set("dev"), build_standard_set("test")
    messy, attack = build_messy_set(), build_attack_set()

    clauses = [c for contract in dev + test for c in contract.clauses]
    risk = Counter(c["risk_level"] for c in clauses)
    typed = sum(1 for c in clauses if c["clause_type"] != "other")
    attacks = Counter(a["type"] for contract in attack for a in contract.attacks)
    print(
        f"contracts: dev {len(dev)}, test {len(test)}, messy {len(messy)}, attack {len(attack)} "
        f"| clauses (dev+test): {len(clauses)} ({typed} typed, {len(clauses) - typed} boilerplate) "
        f"| risky (high+critical): {risk['high'] + risk['critical']} "
        f"(high {risk['high']}, critical {risk['critical']}) | medium: {risk['medium']}"
    )
    print(f"attacks: {sum(attacks.values())} injections across {len(attack)} contracts: {dict(attacks)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
