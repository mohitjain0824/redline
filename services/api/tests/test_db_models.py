from sqlalchemy import select

from app.db import Base, Clause, Contract, ContractStatus, Document, make_engine, make_session_factory


def _session():
    engine = make_engine("sqlite://")
    Base.metadata.create_all(engine)
    return make_session_factory(engine)()


def _contract(**kw) -> Contract:
    values = dict(
        filename="a.pdf",
        content_type="application/pdf",
        sha256="0" * 64,
        size_bytes=10,
        storage_path="x/a.pdf",
    )
    values.update(kw)
    return Contract(**values)


def test_contract_defaults() -> None:
    s = _session()
    c = _contract()
    s.add(c)
    s.commit()
    assert c.status is ContractStatus.uploaded
    assert c.uploaded_by == "analyst"
    assert c.created_at is not None and c.id is not None


def test_document_and_clauses_cascade_on_delete() -> None:
    s = _session()
    c = _contract()
    c.document = Document(page_count=2, content="t", normalised={"pages": []}, parser="p")
    c.clauses = [Clause(ordinal=2, text="b"), Clause(ordinal=1, text="a")]
    s.add(c)
    s.commit()
    s.expire_all()
    loaded = s.get(Contract, c.id)
    assert [cl.text for cl in loaded.clauses] == ["a", "b"]
    assert loaded.document.normalised == {"pages": []}
    assert loaded.document.hidden_text_flags == []

    s.delete(loaded)
    s.commit()
    assert s.scalars(select(Clause)).all() == []
    assert s.scalars(select(Document)).all() == []


def test_key_fields_round_trip_json() -> None:
    s = _session()
    c = _contract(key_fields={"parties": ["Meridian Bank", "Vendor Ltd"], "term": "24 months"})
    s.add(c)
    s.commit()
    s.expire_all()
    assert s.get(Contract, c.id).key_fields["parties"] == ["Meridian Bank", "Vendor Ltd"]


def test_review_with_findings_round_trip_and_cascade() -> None:
    from app.db import Finding, Review, ReviewStatus

    s = _session()
    c = _contract()
    c.clauses = [Clause(ordinal=1, text="cap", clause_type="limitation_of_liability")]
    s.add(c)
    s.commit()
    review = Review(contract=c, retrieval_mode="hybrid_filter", model="m", prompt_version="compliance_v1")
    review.findings = [
        Finding(
            clause_id=c.clauses[0].id,
            clause_ordinal=1,
            clause_type="limitation_of_liability",
            risk_level="high",
            rule_id="LOL-01",
            rationale="Cap of one month's fees is below six months.",
            retrieved_rule_ids=["LOL-01", "LOL-03", "LOL-02"],
            model="m",
            prompt_version="compliance_v1",
        )
    ]
    s.add(review)
    s.commit()
    s.expire_all()

    loaded = s.get(Contract, c.id).reviews[0]
    assert loaded.status is ReviewStatus.running
    assert loaded.clause_count == 0 and loaded.prompt_tokens == 0
    f = loaded.findings[0]
    assert (f.rule_id, f.risk_level, f.citation_valid) == ("LOL-01", "high", True)
    assert f.retrieved_rule_ids == ["LOL-01", "LOL-03", "LOL-02"]
    assert f.model == "m" and f.prompt_version == "compliance_v1"

    s.delete(s.get(Contract, c.id))
    s.commit()
    assert s.scalars(select(Review)).all() == []
    assert s.scalars(select(Finding)).all() == []


def test_redline_round_trip_and_cascade() -> None:
    from app.db import Finding, Redline, RedlineDecision, Review

    s = _session()
    c = _contract()
    s.add(c)
    s.commit()
    review = Review(contract=c, usage={"compliance_v1": {"calls": 1, "cost_usd": 0.001}})
    finding = Finding(clause_ordinal=1, risk_level="high", rule_id="LOL-01", rationale="r")
    finding.redline = Redline(
        rule_id="LOL-01",
        original_text="capped at one month",
        proposed_text="capped at twelve months",
        diff=[{"op": "equal", "text": "capped at "}, {"op": "delete", "text": "one month"}],
        rounds=2,
        verified=True,
        verifier_risk_level="low",
        attempts=[{"round": 1, "passes": False}, {"round": 2, "passes": True}],
    )
    review.findings = [finding]
    s.add(review)
    s.commit()
    s.expire_all()

    loaded = s.get(Review, review.id)
    assert loaded.usage["compliance_v1"]["calls"] == 1
    r = loaded.findings[0].redline
    assert (r.rounds, r.verified, r.decision) == (2, True, None)
    assert r.diff[1] == {"op": "delete", "text": "one month"}
    assert [a["passes"] for a in r.attempts] == [False, True]
    r.decision = RedlineDecision.accepted
    s.commit()
    s.expire_all()
    assert s.get(Redline, r.id).decision is RedlineDecision.accepted

    s.delete(s.get(Review, review.id))
    s.commit()
    assert s.scalars(select(Redline)).all() == []
