import json

import pytest
from fakes import FakeRetriever, ScriptedChat, chat_response, scripted_llm

from app.agents.compliance import ClauseInput
from app.agents.redline import side
from app.graph import build_reviewer
from app.settings import Settings

CAP = ClauseInput(
    ordinal=11,
    heading="11. Liability",
    text="The Vendor's liability is capped at the fees paid in the one month before the claim.",
    clause_type="limitation_of_liability",
)
FALLBACK = "capped at the fees paid in the twelve (12) months before the claim"


def assessment(risk: str = "high") -> str:
    return json.dumps({"rule_id": "LOL-01", "risk_level": risk, "rationale": "One month is below six."})


def draft(text: str = FALLBACK) -> str:
    return json.dumps({"proposed_text": text, "change_summary": "Raised the cap to twelve months."})


def verdict(risk: str = "low", *issues: str) -> str:
    return json.dumps({"risk_level": risk, "issues": list(issues)})


def run(settings: Settings, *replies: str, clause: ClauseInput = CAP, **kw):
    script = ScriptedChat(*(chat_response(r) for r in replies))
    llm = scripted_llm(settings, script)
    compliance, reviewer = build_reviewer(llm, FakeRetriever(), **kw)
    return reviewer.review(clause), script, llm


def test_redline_passes_the_recheck_in_one_round(settings: Settings) -> None:
    finding, script, llm = run(settings, assessment(), draft(), verdict("low"))

    red = finding.redline
    assert (red.verified, red.rounds, red.error) == (True, 1, None)
    assert red.proposed_text == FALLBACK and red.rule_id == "LOL-01"
    assert red.prompt_version == "redline_v1" and red.verifier_prompt_version == "verifier_v1"
    assert side(red.diff, "original") == CAP.text and side(red.diff, "proposed") == FALLBACK
    assert [a["passes"] for a in red.attempts] == [True]
    assert len(script.bodies) == 3 and set(llm.ledger.by_step()) == {
        "compliance_v3",
        "redline_v1",
        "verifier_v1",
    }
    # the redline is drafted from the cited rule's approved fallback language, at temperature 0
    user = script.bodies[1]["messages"][1]["content"]
    assert "Approved fallback language: Subject to clauses" in user
    assert script.bodies[1]["temperature"] == 0
    assert "Clause heading (not part of the body): 11. Liability" in user
    assert f"<clause>\n{CAP.text}\n</clause>" in user


def test_failed_recheck_feeds_issues_into_a_second_round(settings: Settings) -> None:
    finding, script, _ = run(
        settings,
        assessment("critical"),
        draft("capped at six months"),
        verdict("high", "Cap is below twelve months."),
        draft(),
        verdict("low"),
    )
    red = finding.redline
    assert (red.verified, red.rounds) == (True, 2)
    assert [a["passes"] for a in red.attempts] == [False, True]
    assert red.proposed_text == FALLBACK
    second = script.bodies[3]["messages"][1]["content"]
    assert "did not pass the re-check" in second and "Cap is below twelve months." in second
    assert "capped at six months" in second


def test_loop_stops_after_two_rounds(settings: Settings) -> None:
    finding, script, _ = run(
        settings,
        assessment(),
        draft("one"),
        verdict("high", "still short"),
        draft("two"),
        verdict("medium", "within fallback only"),
    )
    red = finding.redline
    assert (red.verified, red.rounds, red.verifier_risk_level) == (False, 2, "medium")
    assert red.proposed_text == "two" and red.verifier_notes == "within fallback only"
    assert len(script.bodies) == 5


@pytest.mark.parametrize("risk", ["low"])
def test_low_clause_makes_no_redline_calls(settings: Settings, risk: str) -> None:
    finding, script, _ = run(settings, assessment(risk))
    assert finding.redline is None and len(script.bodies) == 1


def test_boilerplate_makes_no_calls_at_all(settings: Settings) -> None:
    other = ClauseInput(ordinal=1, text="Notices.", clause_type="other")
    finding, script, _ = run(settings, clause=other)
    assert finding.risk_level == "low" and finding.redline is None and script.bodies == []


def test_redline_can_be_turned_off(settings: Settings) -> None:
    finding, script, _ = run(settings, assessment(), redlines=False)
    assert finding.risk_level == "high" and finding.redline is None and len(script.bodies) == 1


def test_a_failing_redline_keeps_the_finding(settings: Settings) -> None:
    bad = chat_response("not json")
    script = ScriptedChat(chat_response(assessment()), bad, bad, bad, bad)
    llm = scripted_llm(settings, script)
    _, reviewer = build_reviewer(llm, FakeRetriever())
    finding = reviewer.review(CAP)

    assert finding.risk_level == "high" and finding.rule_id == "LOL-01"
    red = finding.redline
    assert not red.verified and red.proposed_text is None and "InvalidOutputError" in red.error


def test_roles_come_from_settings(settings: Settings) -> None:
    cheap = settings.model_copy(update={"redline_role": "cheap", "verifier_role": "cheap"})
    _, script, _ = run(cheap, assessment(), draft(), verdict("low"))
    models = [b["model"] for b in script.bodies]
    assert models == ["main-deployment", "cheap-deployment", "cheap-deployment"]


def test_a_repeated_heading_is_stripped_from_the_proposed_text(settings: Settings) -> None:
    finding, _, _ = run(settings, assessment(), draft(f"11. Liability {FALLBACK}"), verdict("low"))
    assert finding.redline.proposed_text == FALLBACK
