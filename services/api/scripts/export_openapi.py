"""Write the API's OpenAPI document to apps/web/openapi.json (input for npm run gen:api)."""

import json
import sys
from pathlib import Path

from app.main import create_app
from app.settings import Settings

ROOT = Path(__file__).resolve().parents[3]
TARGET = ROOT / "apps" / "web" / "openapi.json"


def render() -> str:
    spec = create_app(Settings(_env_file=None)).openapi()
    return json.dumps(spec, indent=2, ensure_ascii=False) + "\n"


def main() -> int:
    TARGET.write_text(render(), encoding="utf-8", newline="\n")
    print(f"OK wrote {TARGET.relative_to(ROOT).as_posix()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
