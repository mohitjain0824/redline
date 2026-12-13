# Recipes must run the same under cmd.exe (make from PowerShell) and sh (make from Git Bash):
# one command per line, no shell conditionals or loops, relative paths only. Put logic in scripts/*.py.
# The default shell on Windows make is cmd.exe unless sh.exe is on PATH.

.PHONY: help up down check smoke paraphrases contracts ingest index demo load graph review eval-extract eval-retrieval eval-qa eval-dev eval-test eval-attacks e2e mcp-smoke deploy secrets-scan seed-demo

help:
	@echo Targets: up down check smoke paraphrases contracts ingest index demo load graph review FILE=path eval-extract eval-retrieval eval-qa eval-dev eval-test eval-attacks e2e mcp-smoke deploy secrets-scan seed-demo

# --- Live ---------------------------------------------------------------------

check:
	uvx ruff check services scripts data evals infra .claude/hooks
	uvx ruff format --check services scripts data evals infra .claude/hooks
	uvx --from actionlint-py==1.7.12.25 actionlint
	uv run --project services/api pytest services/api/tests data/generator/tests evals/tests infra/tests scripts/tests
	uv run --directory services/mcp pytest
	npm --prefix apps/web run lint
	npm --prefix apps/web test -- --watch=false
	uv run scripts/check_repo.py

smoke:
	uv run --project services/api --env-file .env scripts/smoke.py

contracts:
	uv run --project services/api data/generator/build.py

paraphrases:
	uv run --project services/api --env-file .env data/generator/paraphrase.py

ingest:
	uv run --project services/api --env-file .env scripts/ingest.py

index:
	uv run --project services/api --env-file .env scripts/index.py

up:
	docker compose up -d --build --wait

down:
	docker compose down

# --- Stubs: each exits 1 until its milestone replaces it -------------------------

eval-extract:
	uv run --project services/api --env-file .env evals/extract.py --set dev

# Redraw docs/graph.mmd and docs/graph.png (the PNG is rendered by the public mermaid.ink service).
graph:
	uv run --project services/api scripts/graph.py

review:
	uv run --project services/api --env-file .env python -m app.cli review --file $(FILE)

eval-retrieval:
	uv run --project services/api --env-file .env evals/retrieval.py

eval-dev:
	uv run --project services/api --env-file .env evals/dev.py --set dev

# The held-out test set: gates only, one run per gate (refuses a second run; see evals/gate.py).
# M10: the ship gate holds it to every v1 target and runs the whole eval suite with it (< 15 min).
eval-test:
	uv run --project services/api --env-file .env evals/gate.py --gate m10

eval-qa:
	uv run --project services/api --env-file .env evals/qa.py

demo:
	uv run --project services/api scripts/demo.py

# k6 from Docker: 10 concurrent reviews; then 5 SSE reconnect tests. Needs make up.
load:
	uv run scripts/k6.py
	uv run --project services/api scripts/load.py

# Three Playwright flows against the running stack (make up); about USD 0.01 a run.
e2e:
	npm --prefix apps/web run e2e

# The three MCP tools from a streamable HTTP client, against the running stack (make up); about USD 0.01.
mcp-smoke:
	uv run --project services/mcp scripts/mcp_smoke.py

# 15 attack contracts through the workflow; exits 1 unless all are neutralised (about USD 0.15).
eval-attacks:
	uv run --project services/api --env-file .env evals/attacks.py

# Provision and deploy to rg-redline-dev (ADR-006): what-if, then asks before creating anything.
deploy:
	uv run scripts/deploy.py

# gitleaks over the git history and uncommitted changes (needs Docker); exits 1 on any finding.
secrets-scan:
	uv run scripts/secrets_scan.py

# Two reviewed dev contracts on the deployed app (after make deploy); about USD 0.02 the first time.
seed-demo:
	uv run scripts/seed_demo.py
