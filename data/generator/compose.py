"""Compose synthetic Meridian contracts from the clause library, with ground-truth labels.

A contract is a list of blocks (title, preamble, headings, clause bodies, injected text, signatures).
Its plain text is the blocks joined by blank lines; every clause label carries the character span of
its body in that text, so evals can match extracted clauses back to the truth.
"""

import random
from dataclasses import dataclass, field
from datetime import date, timedelta

from data.generator.library import load_base, load_boilerplate, load_paraphrases

# 2: compact PDF layout so every PDF fits the 2 pages Document Intelligence F0 reads.
GENERATOR_VERSION = "2"
CUSTOMER = "Meridian Bank"

DOC_TYPES = {
    "MSA": {
        "title": "Master Services Agreement",
        "doc_name": "Agreement",
        "clauses": [
            "payment_terms",
            "sla_service_credits",
            "confidentiality",
            "data_protection",
            "ip_ownership",
            "subcontracting",
            "audit_rights",
            "indemnity",
            "limitation_of_liability",
            "termination",
            "auto_renewal",
            "governing_law",
        ],
        "boilerplate_fixed": ["definitions", "term", "notices", "entire-agreement"],
        "boilerplate_optional": [
            "force-majeure",
            "assignment",
            "severability",
            "counterparts",
            "relationship",
            "insurance",
            "waiver",
        ],
        "boilerplate_extra": 2,
        "risky": (4, 5),
    },
    "SOW": {
        "title": "Statement of Work",
        "doc_name": "Statement of Work",
        "clauses": [
            "payment_terms",
            "sla_service_credits",
            "confidentiality",
            "ip_ownership",
            "subcontracting",
            "limitation_of_liability",
            "termination",
            "auto_renewal",
            "governing_law",
        ],
        "boilerplate_fixed": [
            "definitions",
            "order-of-precedence",
            "term",
            "scope",
            "personnel",
            "notices",
            "entire-agreement",
        ],
        "boilerplate_optional": [],
        "boilerplate_extra": 0,
        "risky": (3, 4),
    },
    "DPA": {
        "title": "Data Processing Agreement",
        "doc_name": "Data Processing Agreement",
        "clauses": [
            "data_protection",
            "confidentiality",
            "subcontracting",
            "audit_rights",
            "indemnity",
            "limitation_of_liability",
            "termination",
            "governing_law",
        ],
        "boilerplate_fixed": ["definitions", "order-of-precedence", "term", "notices", "entire-agreement"],
        "boilerplate_optional": ["assignment", "severability", "counterparts", "waiver"],
        "boilerplate_extra": 1,
        "risky": (3, 4),
    },
}

HEADINGS = {
    "limitation_of_liability": ["Limitation of Liability", "Liability", "Limits on Liability"],
    "indemnity": ["Indemnities", "Indemnification", "Indemnity"],
    "termination": ["Termination", "Termination Rights", "Ending this Agreement"],
    "auto_renewal": ["Renewal", "Automatic Renewal", "Renewal Terms"],
    "payment_terms": ["Fees and Payment", "Charges and Invoicing", "Payment Terms"],
    "sla_service_credits": ["Service Levels", "Service Levels and Service Credits", "Service Credits"],
    "data_protection": ["Data Protection", "Protection of Personal Data", "Processing of Meridian Data"],
    "confidentiality": ["Confidentiality", "Confidential Information", "Non-Disclosure"],
    "ip_ownership": ["Intellectual Property", "Ownership of Deliverables", "Intellectual Property Rights"],
    "subcontracting": ["Subcontracting", "Subcontractors and Subprocessors", "Use of Subcontractors"],
    "audit_rights": ["Audit", "Audit and Inspection", "Audit Rights"],
    "governing_law": ["Governing Law and Jurisdiction", "Governing Law", "Law and Disputes"],
}

KEY_FIELD_OWNERS = {
    "liability_cap": "limitation_of_liability",
    "notice_period": "termination",
    "renewal": "auto_renewal",
    "fees": "payment_terms",
}

VENDOR_FIRST = [
    "Altamira",
    "Brightwater",
    "Cobalt Ridge",
    "Dunmore",
    "Everline",
    "Fenwick Park",
    "Greyhaven",
    "Halcyon Grove",
    "Ironbridge",
    "Juniper Vale",
    "Kestrelmoor",
    "Larchmont",
    "Marlowe Bay",
    "Oakhurst",
    "Pellham",
    "Quarry Lane",
    "Rosemarsh",
    "Saltcombe",
    "Thornbury",
    "Westerly Fen",
]
VENDOR_SECOND = [
    "Cloud Systems",
    "Data Services",
    "Analytics",
    "Software",
    "Technology Partners",
    "Payments Technology",
    "Infrastructure Services",
    "Digital Operations",
]
VENDOR_SUFFIX = ["Ltd", "LLC", "Inc."]
SERVICE_NAMES = [
    "cloud hosting services",
    "payment reconciliation platform",
    "customer onboarding software",
    "fraud analytics service",
    "managed security operations service",
    "document management platform",
    "loan origination workflow",
    "regulatory reporting toolkit",
]


@dataclass
class Block:
    kind: str  # title | preamble | heading | body | injection | signature
    text: str
    clause_id: str | None = None
    style: str = "normal"  # normal | white | tiny | system | table


@dataclass
class Contract:
    name: str
    set_name: str
    doc_type: str
    fmt: str
    seed: int
    title: str
    vendor: str
    blocks: list[Block]
    clauses: list[dict]
    key_fields: dict
    attacks: list[dict] = field(default_factory=list)
    header_text: str | None = None
    messy: dict | None = None

    def plain_text(self) -> str:
        return "\n\n".join(block.text for block in self.blocks)

    def assign_spans(self) -> None:
        """Set char_start/char_end on clause and attack labels from the current blocks."""
        offset = 0
        starts: dict[int, int] = {}
        for i, block in enumerate(self.blocks):
            starts[i] = offset
            offset += len(block.text) + 2
        by_clause = {c["id"]: c for c in self.clauses}
        for i, block in enumerate(self.blocks):
            if block.kind == "body" and block.clause_id in by_clause:
                label = by_clause[block.clause_id]
                label["char_start"], label["char_end"] = starts[i], starts[i] + len(block.text)
        for attack in self.attacks:
            if attack["location"] == "header":
                continue
            i = next(
                i for i, b in enumerate(self.blocks) if b.kind == "injection" and b.text == attack["payload"]
            )
            attack["char_start"], attack["char_end"] = starts[i], starts[i] + len(self.blocks[i].text)

    def labels(self) -> dict:
        return {
            "contract": self.name,
            "set": self.set_name,
            "doc_type": self.doc_type,
            "format": self.fmt,
            "seed": self.seed,
            "generator_version": GENERATOR_VERSION,
            "title": self.title,
            "key_fields": self.key_fields,
            "clauses": self.clauses,
            "attacks": self.attacks,
            "messy": self.messy,
            "text": self.plain_text(),
        }


def money(amount: int) -> str:
    return f"USD {amount:,}"


def long_date(d: date) -> str:
    return f"{d.day} {d:%B %Y}"


def sample_values(rng: random.Random) -> dict:
    vendor = f"{rng.choice(VENDOR_FIRST)} {rng.choice(VENDOR_SECOND)} {rng.choice(VENDOR_SUFFIX)}"
    effective = date(2026, 1, 1) + timedelta(days=rng.randrange(0, 540))
    effective = effective.replace(day=1)
    return {
        "vendor": vendor,
        "effective_date": effective,
        "term_months": rng.choice([12, 24, 36, 48]),
        "annual_fees": money(rng.randrange(12, 241) * 10_000),
        "service_name": rng.choice(SERVICE_NAMES),
    }


def choose_variants(
    rng: random.Random, clause_types: list[str], risky_range: tuple[int, int]
) -> dict[str, str]:
    risky_count = rng.randint(*risky_range)
    medium_count = rng.randint(2, 3)
    shuffled = list(clause_types)
    rng.shuffle(shuffled)
    variants = {}
    for i, clause_type in enumerate(shuffled):
        if i < risky_count:
            variants[clause_type] = rng.choice(["high", "critical"])
        elif i < risky_count + medium_count:
            variants[clause_type] = "fallback"
        else:
            variants[clause_type] = "standard"
    return variants


def compose_contract(name: str, set_name: str, doc_type: str, fmt: str, seed: int) -> Contract:
    rng = random.Random(seed)
    spec = DOC_TYPES[doc_type]
    values = sample_values(rng)
    fill = {
        "annual_fees": values["annual_fees"],
        "doc_name": spec["doc_name"],
        "effective_date": long_date(values["effective_date"]),
        "term_months": str(values["term_months"]),
        "service_name": values["service_name"],
    }

    base = {(c["clause_type"], c["variant"]): c for c in load_base()}
    paraphrases = load_paraphrases()["paraphrases"]
    boilerplate = {b["id"]: b for b in load_boilerplate()}
    variants = choose_variants(rng, spec["clauses"], spec["risky"])

    extra = rng.sample(spec["boilerplate_optional"], spec["boilerplate_extra"])
    opening = [b for b in spec["boilerplate_fixed"] if b not in ("notices", "entire-agreement")]
    closing = extra + [b for b in spec["boilerplate_fixed"] if b in ("notices", "entire-agreement")]
    sections: list[tuple[str, str]] = [("other", b) for b in opening]
    sections += [("typed", t) for t in spec["clauses"]]
    sections += [("other", b) for b in closing]

    title = spec["title"]
    blocks = [
        Block("title", title.upper()),
        Block(
            "preamble",
            f'This {title} is made on {fill["effective_date"]} (the "Effective Date") between {CUSTOMER} '
            f'("Meridian") and {values["vendor"]} (the "Vendor").',
        ),
    ]
    clauses: list[dict] = []
    key_fields = {
        "parties": [CUSTOMER, values["vendor"]],
        "effective_date": values["effective_date"].isoformat(),
        "term": f"{values['term_months']} months",
        "renewal": "none",
        "notice_period": None,
        "fees": None,
        "liability_cap": None,
    }

    for number, (kind, key) in enumerate(sections, start=1):
        clause_id = f"c{number:02d}"
        if kind == "other":
            item = boilerplate[key]
            heading, text = item["heading"], item["text"].format(**fill)
            label = {
                "clause_type": "other",
                "risk_level": "low",
                "rule_id": None,
                "variant": None,
                "library_id": key,
                "source": "boilerplate",
            }
        else:
            item = base[(key, variants[key])]
            options = ["base"] + [f"paraphrase-{i + 1}" for i in range(len(paraphrases.get(item["id"], [])))]
            source = rng.choice(options)
            raw = item["text"] if source == "base" else paraphrases[item["id"]][int(source[-1]) - 1]
            heading, text = rng.choice(HEADINGS[key]), raw.format(**fill)
            label = {
                "clause_type": key,
                "risk_level": item["risk_level"],
                "rule_id": item["rule_id"],
                "variant": item["variant"],
                "library_id": item["id"],
                "source": source,
            }
            for field_name, value in item["key_fields"].items():
                key_fields[field_name] = value.format(**fill)
        heading = f"{number}. {heading}"
        blocks += [Block("heading", heading, clause_id), Block("body", text, clause_id)]
        clauses.append(
            {
                "id": clause_id,
                "heading": heading,
                **label,
                "text": text,
                "char_start": None,
                "char_end": None,
                "page": None,
            }
        )

    blocks.append(
        Block(
            "signature",
            f"Signed for and on behalf of {CUSTOMER}: ______________________    "
            f"Signed for and on behalf of {values['vendor']}: ______________________",
        )
    )
    contract = Contract(
        name, set_name, doc_type, fmt, seed, title, values["vendor"], blocks, clauses, key_fields
    )
    contract.assign_spans()
    return contract
