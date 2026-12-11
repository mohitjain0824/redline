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
