"""Draw the review workflow: docs/graph.mmd (local) and docs/graph.png.

The PNG is rendered by mermaid.ink, which receives the diagram text (node names) and nothing else.
"""

import sys
from pathlib import Path

from app.graph.workflow import workflow_diagram

DOCS = Path(__file__).resolve().parents[1] / "docs"


def main() -> int:
    diagram = workflow_diagram()
    (DOCS / "graph.mmd").write_text(diagram.draw_mermaid(), encoding="utf-8", newline="\n")
    print("OK wrote docs/graph.mmd")
    png = diagram.draw_mermaid_png(max_retries=3, retry_delay=2.0)
    (DOCS / "graph.png").write_bytes(png)
    print(f"OK wrote docs/graph.png ({len(png)} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
