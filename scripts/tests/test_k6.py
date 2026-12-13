"""make load's k6 runner: the docker command, and its exit code passed on. Nothing is run."""

import subprocess

import k6
import pytest


def test_every_dev_contract_is_loaded_once() -> None:
    files = k6.contract_files()
    assert len(files) == 10 and not [f for f in files if f.endswith(".json")]


def test_the_command_mounts_the_inputs_read_only_and_hides_passwords() -> None:
    args = k6.command("http://api", ["a.pdf", "b.docx"], {"DEMO_ANALYST_PASSWORD": "s3cret"})
    text = " ".join(args)

    assert args[:3] == ["docker", "run", "--rm"]
    assert args[-4:] == [k6.IMAGE, "run", "--quiet", "/load/reviews.js"]
    assert f"{k6.LOAD}:/load:ro" in args and f"{k6.CONTRACTS}:/contracts:ro" in args
    assert "FILES=a.pdf,b.docx" in args and "API=http://api" in args
    assert "DEMO_ANALYST_PASSWORD" in args and "s3cret" not in text
    assert "DEMO_MANAGER_PASSWORD" not in text


@pytest.mark.parametrize("code", [0, 99])
def test_k6s_exit_code_is_the_targets(monkeypatch: pytest.MonkeyPatch, code: int) -> None:
    monkeypatch.setattr(k6.shutil, "which", lambda _name: "docker")
    monkeypatch.setattr(k6.subprocess, "run", lambda args, **_kw: subprocess.CompletedProcess(args, code))
    assert k6.main([]) == code


def test_the_script_fails_on_one_percent_errors_and_a_slow_first_event() -> None:
    script = (k6.LOAD / "reviews.js").read_text(encoding="utf-8")
    assert "errors: ['rate<0.01']" in script and "first_event_ms: ['p(50)<2000']" in script
