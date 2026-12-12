import io
import json
import re

import httpx
import pytest
from fakes import CONTRACTS, FakeDocIntel, FakeRetriever, chat_response, result_from_labels

from app.cli import HeldOutFileRefused, check_not_test_set, main, print_review, review_file
from app.db import Base, Contract, make_engine, make_session_factory
from app.llm import LLMClient
from app.settings import Settings

CONTRACT = CONTRACTS / "dev" / "contract-01.pdf"
KEY_FIELDS = {
    "doc_type": "SOW",
    "parties": ["Meridian Bank", "Vendor Ltd"],
    "effective_date": "2027-01-01",
    "term": "24 months",
    "renewal": None,
    "notice_period": "90 days",
    "fees": "USD 1",
    "liability_cap": "12 months of fees",
}


def answer(request: httpx.Request) -> httpx.Response:
    """Replies by schema: classify odd clauses as termination, even as other; assess as high."""
    body = json.loads(request.content)
    fmt = body["response_format"]["json_schema"]
    if fmt["name"] == "ClauseClassification":
        ids = re.findall(r"\[(c\d+)\]", body["messages"][1]["content"])
        labels = [{"id": i, "clause_type": "termination" if int(i[1:]) % 2 else "other"} for i in ids]
        return chat_response(json.dumps({"clauses": labels}), model="gpt-oss-120b")
    if fmt["name"] == "KeyFields":
        return chat_response(json.dumps(KEY_FIELDS), model="gpt-oss-120b")
    if fmt["name"] == "RedlineDraft":
        draft = {"proposed_text": "Meridian may terminate on 90 days' notice.", "change_summary": "Shorter."}
        return chat_response(json.dumps(draft))
    if fmt["name"] == "Verdict":
        return chat_response(json.dumps({"risk_level": "low", "issues": []}))
    rule = fmt["schema"]["properties"]["rule_id"]["enum"][0]
    return chat_response(
        json.dumps({"rule_id": rule, "risk_level": "high", "rationale": "Too long a notice."})
    )


@pytest.fixture
def deps(settings: Settings):
    llm = LLMClient(
        settings, http_client=httpx.Client(transport=httpx.MockTransport(answer)), sleep=lambda _: None
    )
    docintel = FakeDocIntel(settings)
    labels = json.loads((CONTRACTS / "dev" / "contract-01.labels.json").read_text(encoding="utf-8"))
    docintel.add(CONTRACT.read_bytes(), result_from_labels(labels))
    return {"settings": settings, "llm": llm, "docintel": docintel, "retriever": FakeRetriever()}


def test_review_prints_findings_with_rule_ids(deps) -> None:
    run = review_file(CONTRACT, **deps)
    out = io.StringIO()
    print_review(run, deps["llm"], out)
    text = out.getvalue()

    typed = [f for f in run.result.findings if f.clause_type == "termination"]
    assert typed and all(f.rule_id == "TRM-01" and f.risk_level == "high" for f in typed)
    assert "Review of contract-01.pdf" in text and "TRM-01" in text and "HIGH" in text
    assert "Compliance: mistral-large-3 (compliance_v4), retrieval hybrid_filter" in text
    assert "Extraction: gpt-oss-120b (classify_v1, keyfields_v1)" in text
    assert "Redlines (verified" in text and "Meridian may terminate on 90 days' notice." in text
    assert all(f.redline.verified and f.redline.rounds == 1 for f in typed)
    assert "By step:" in text and "redline_v1" in text and "verifier_v1" in text


def test_save_stores_contract_review_and_findings(deps) -> None:
    engine = make_engine("sqlite://")
    Base.metadata.create_all(engine)
    session = make_session_factory(engine)()
    review_file(CONTRACT, session=session, **deps)

    contract = session.query(Contract).one()
    review = contract.reviews[0]
    assert len(review.findings) == len(contract.clauses) > 0
    by_ordinal = {c.ordinal: c.id for c in contract.clauses}
    assert all(f.clause_id == by_ordinal[f.clause_ordinal] for f in review.findings)
    assert review.finding_count == sum(f.risk_level != "low" for f in review.findings)
    redlined = [f for f in review.findings if f.redline]
    assert redlined and all(f.risk_level == "high" for f in redlined)
    red = redlined[0].redline
    assert red.verified and red.proposed_text.startswith("Meridian may terminate")
    assert red.original_text and any(op["op"] == "insert" for op in red.diff)
    assert {"redline_v1", "verifier_v1"} <= set(review.usage)


def test_test_set_files_are_refused(tmp_path) -> None:
    held_out = tmp_path / "data" / "contracts" / "test" / "contract-11.pdf"
    with pytest.raises(HeldOutFileRefused):
        check_not_test_set(held_out)
    check_not_test_set(CONTRACT)  # dev is fine
    held_out.parent.mkdir(parents=True)
    held_out.write_bytes(b"%PDF")
    assert main(["review", "--file", str(held_out)]) == 2


def test_missing_file_fails(tmp_path) -> None:
    assert main(["review", "--file", str(tmp_path / "nope.pdf")]) == 2
