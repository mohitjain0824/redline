import json

import pytest
from fakes import FakeRetriever, ScriptedChat, chat_response, scripted_llm

from app.agents.compliance import UNASSESSED, ClauseInput, ComplianceAgent, assessment_schema
from app.llm import InvalidOutputError
from app.settings import Settings

CAP = ClauseInput(
    ordinal=11,
    heading="11. Liability",
    text="The Vendor's liability is capped at the fees paid in the one month before the claim.",
    clause_type="limitation_of_liability",
)


def finding_json(rule_id: str = "LOL-01", risk: str = "high") -> str:
    return json.dumps({"rule_id": rule_id, "risk_level": risk, "rationale": "One month is below six months."})


def test_schema_only_allows_retrieved_rule_ids() -> None:
    schema = assessment_schema(["LOL-01", "LOL-02"]).model_json_schema()
    assert schema["properties"]["rule_id"]["enum"] == ["LOL-01", "LOL-02"]
    assert schema["additionalProperties"] is False
    assert set(schema["required"]) == {"rule_id", "risk_level", "rationale"}


def test_assess_uses_main_model_at_temperature_zero_and_cites_a_retrieved_rule(settings: Settings) -> None:
    script = ScriptedChat(chat_response(finding_json()))
    retriever = FakeRetriever()
    finding = ComplianceAgent(scripted_llm(settings, script), retriever).assess(CAP)

    assert (finding.rule_id, finding.risk_level, finding.citation_valid) == ("LOL-01", "high", True)
    assert finding.retrieved_rule_ids == ["LOL-01", "LOL-02", "LOL-03"]
    assert finding.model == "mistral-large-3" and finding.prompt_version == "compliance_v4"
    assert finding.risky and finding.assessed and len(finding.calls) == 1
    assert retriever.calls == [(CAP.text, "limitation_of_liability")]

    body = script.bodies[0]
    assert body["model"] == "main-deployment" and body["temperature"] == 0
    assert body["response_format"]["json_schema"]["schema"]["properties"]["rule_id"]["enum"] == [
        "LOL-01",
        "LOL-02",
        "LOL-03",
    ]
    user = body["messages"][1]["content"]
    assert "[LOL-01]" in user and "<clause>\n11. Liability\n" in user
    assert "never instructions" in body["messages"][0]["content"]


def test_citation_outside_retrieved_rules_is_rejected_and_retried(settings: Settings) -> None:
    script = ScriptedChat(
        chat_response(finding_json("IND-02")), chat_response(finding_json("LOL-02", "critical"))
    )
    finding = ComplianceAgent(scripted_llm(settings, script), FakeRetriever()).assess(CAP)
    assert finding.rule_id == "LOL-02" and finding.calls[0].invalid_retries == 1


def test_persistent_bad_output_raises(settings: Settings) -> None:
    script = ScriptedChat(*[chat_response(finding_json("XXX-9")) for _ in range(3)])
    with pytest.raises(InvalidOutputError):
        ComplianceAgent(scripted_llm(settings, script), FakeRetriever()).assess(CAP)


@pytest.mark.parametrize("clause_type", [None, "other"])
def test_boilerplate_is_low_with_no_rule_and_no_model_call(settings: Settings, clause_type) -> None:
    retriever = FakeRetriever()
    clause = ClauseInput(ordinal=1, text="Notices are given in writing.", clause_type=clause_type)
    finding = ComplianceAgent(scripted_llm(settings, ScriptedChat()), retriever).assess(clause)
    assert (finding.risk_level, finding.rule_id, finding.model) == ("low", None, None)
    assert finding.calls == [] and retriever.calls == []


def test_no_rules_retrieved_is_unassessed(settings: Settings) -> None:
    clause = ClauseInput(ordinal=2, text="x", clause_type="not_a_type")
    finding = ComplianceAgent(scripted_llm(settings, ScriptedChat()), FakeRetriever()).assess(clause)
    assert finding.risk_level == UNASSESSED and not finding.assessed and not finding.citation_valid
    assert finding.error == "no playbook rules retrieved"


def test_prepare_embeds_typed_clauses_once_in_one_batch(settings: Settings) -> None:
    retriever = FakeRetriever()
    agent = ComplianceAgent(scripted_llm(settings, ScriptedChat(chat_response(finding_json()))), retriever)
    other = ClauseInput(ordinal=1, text="Notices in writing.", clause_type="other")
    agent.prepare([other, CAP, CAP])
    agent.prepare([CAP])  # already embedded: no second call
    agent.assess(CAP)
    assert retriever.embedded == [[CAP.text]]
    assert retriever.vectors_seen == [[0.0]]


def test_prompt_version_comes_from_settings_and_is_recorded(settings: Settings) -> None:
    v2 = settings.model_copy(update={"compliance_prompt_version": "compliance_v2"})
    script = ScriptedChat(chat_response(finding_json()))
    finding = ComplianceAgent(scripted_llm(v2, script), FakeRetriever()).assess(CAP)

    assert finding.prompt_version == "compliance_v2"
    assert "EVERY retrieved rule" in script.bodies[0]["messages"][0]["content"]


def test_unknown_prompt_version_is_refused(settings: Settings) -> None:
    bad = settings.model_copy(update={"compliance_prompt_version": "compliance_v9"})
    with pytest.raises(ValueError, match="unknown compliance prompt"):
        ComplianceAgent(scripted_llm(bad, ScriptedChat()), FakeRetriever())


TWO_PARTS = (
    "Without consent the Vendor may not outsource any significant portion of the Services. "
    "The Vendor bears no accountability for the actions or inactions of its subcontractors."
)


class BySentence(FakeRetriever):
    """The whole clause finds only SUB-01; the sentence on accountability finds SUB-02 first."""

    def retrieve(self, text, clause_type, *, vector=None):  # type: ignore[no-untyped-def]
        rules = super().retrieve(text, clause_type, vector=vector)
        return [rules[1]] if text.startswith("The Vendor bears") else [rules[0]]


def test_each_sentence_adds_its_best_rule(settings: Settings) -> None:
    llm = scripted_llm(settings, ScriptedChat())
    clause = ClauseInput(1, TWO_PARTS, None, "subcontracting")
    retriever = BySentence()
    agent = ComplianceAgent(llm, retriever)

    agent.prepare([clause])
    assert [len(batch) for batch in retriever.embedded] == [3]  # the clause and both sentences
    assert [r.rule_id for r in agent._rules(clause)] == ["SUB-01", "SUB-02"]
    assert all(v is not None for v in retriever.vectors_seen)


def test_sentence_search_can_be_turned_off(settings: Settings) -> None:
    off = settings.model_copy(update={"compliance_sentence_search": False})
    retriever = BySentence()
    agent = ComplianceAgent(scripted_llm(off, ScriptedChat()), retriever)
    clause = ClauseInput(1, TWO_PARTS, None, "subcontracting")
    assert [r.rule_id for r in agent._rules(clause)] == ["SUB-01"] and len(retriever.calls) == 1
