"""The v1 report must answer every success metric in the spec."""

import check_repo


def test_every_spec_metric_is_found_and_the_report_answers_it() -> None:
    spec = (check_repo.ROOT / "docs" / "spec.md").read_text(encoding="utf-8")
    metrics = check_repo.spec_metrics(spec)

    assert len(metrics) == 17 and metrics[0] == "High and critical risk recall"
    assert check_repo.check_report() == []


def test_a_missing_metric_is_reported(monkeypatch, tmp_path) -> None:
    (tmp_path / "docs" / "evals").mkdir(parents=True)
    table = "## Success metrics\n| Metric | T |\n| --- | --- |\n| Recall | 1 |\n"
    (tmp_path / "docs" / "spec.md").write_text(table, encoding="utf-8")
    (tmp_path / "docs" / "evals" / "report-v1.md").write_text("| Other | 1 |", encoding="utf-8")
    monkeypatch.setattr(check_repo, "ROOT", tmp_path)
    assert check_repo.check_report() == ["report-v1.md: missing metric 'Recall'"]
