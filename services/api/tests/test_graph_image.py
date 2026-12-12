from fakes import REPO

from app.graph.workflow import workflow_diagram


def test_the_committed_diagram_matches_the_graph() -> None:
    committed = (REPO / "docs" / "graph.mmd").read_text(encoding="utf-8")
    assert committed.strip() == workflow_diagram().draw_mermaid().strip(), "run: make graph"
