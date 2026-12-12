"""Find and mask personal data in free text (Presidio with spaCy's small English model).

Used on log lines. Names come from spaCy; emails, phone numbers, IBANs, card numbers, US social
security numbers and IP addresses from Presidio's pattern recognisers. Nothing here calls the network.
"""

import re
import threading

from presidio_analyzer import (
    AnalyzerEngine,
    Pattern,
    PatternRecognizer,
    RecognizerRegistry,
    RecognizerResult,
)
from presidio_analyzer.nlp_engine import NlpEngineProvider
from presidio_analyzer.predefined_recognizers import (
    CreditCardRecognizer,
    IbanRecognizer,
    IpRecognizer,
    PhoneRecognizer,
    SpacyRecognizer,
    UsSsnRecognizer,
)
from presidio_anonymizer import AnonymizerEngine

SPACY_MODEL = "en_core_web_sm"
ENTITIES = [
    "PERSON",
    "EMAIL_ADDRESS",
    "PHONE_NUMBER",
    "IBAN_CODE",
    "CREDIT_CARD",
    "US_SSN",
    "IP_ADDRESS",
]
SCORE_THRESHOLD = 0.3
# The fictional bank is not a person.
ALLOW = ["Meridian", "Meridian Bank"]
EMAIL = r"[A-Za-z0-9._+-]+(?:@|%40)[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+"
# Identifiers that look like numbers or names to a recogniser and must stay readable in logs.
IDENTIFIERS = re.compile(
    r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b"  # UUIDs
    r"|\b[0-9a-f]{32,64}\b"  # file hashes
    r"|\b[A-Z]{3}-\d{2}\b"  # playbook rule IDs
)

_lock = threading.Lock()
_engines: tuple[AnalyzerEngine, AnonymizerEngine] | None = None


def _build() -> tuple[AnalyzerEngine, AnonymizerEngine]:
    nlp = NlpEngineProvider(
        nlp_configuration={
            "nlp_engine_name": "spacy",
            "models": [{"lang_code": "en", "model_name": SPACY_MODEL}],
        }
    ).create_engine()
    registry = RecognizerRegistry(supported_languages=["en"])
    for recognizer in (
        SpacyRecognizer(supported_entities=["PERSON"]),
        # Our own pattern: it also finds addresses inside URLs, plain or percent-encoded, and it needs
        # no public-suffix list from the network.
        PatternRecognizer(supported_entity="EMAIL_ADDRESS", patterns=[Pattern("email", EMAIL, 1.0)]),
        PhoneRecognizer(),
        IbanRecognizer(),
        CreditCardRecognizer(),
        UsSsnRecognizer(),
        IpRecognizer(),
    ):
        registry.add_recognizer(recognizer)
    analyzer = AnalyzerEngine(registry=registry, nlp_engine=nlp, supported_languages=["en"])
    return analyzer, AnonymizerEngine()


def engines() -> tuple[AnalyzerEngine, AnonymizerEngine]:
    """Loaded on first use (the model takes a second or two) and shared by all threads."""
    global _engines
    if _engines is None:
        with _lock:
            if _engines is None:
                _engines = _build()
    return _engines


def _overlaps(result: RecognizerResult, spans: list[tuple[int, int]]) -> bool:
    return any(result.start < end and start < result.end for start, end in spans)


def redact(text: str) -> str:
    """`text` with every detected personal datum replaced by its type, such as <PERSON>."""
    if not text.strip():
        return text
    analyzer, anonymizer = engines()
    results = analyzer.analyze(
        text=text, language="en", entities=ENTITIES, score_threshold=SCORE_THRESHOLD, allow_list=ALLOW
    )
    keep = [match.span() for match in IDENTIFIERS.finditer(text)]
    results = [r for r in results if not _overlaps(r, keep)]
    return anonymizer.anonymize(text=text, analyzer_results=results).text if results else text
