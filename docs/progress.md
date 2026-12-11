# Progress

**Status:** Day 0. The spec pack is in place; no app code yet.

| Milestone | Date | Status | Numbers | Open issues |
| --- | --- | --- | --- | --- |
| Day 0 setup | Fri 11 Dec | In progress | `make smoke`: pending (needs endpoint and key in `.env`) | GNU make must be installed (`winget install ezwinports.make`) |
| M01 Foundation and corpus | Sat 12 Dec | Not started | | |
| M02 Ingestion and extraction | Sun 13 Dec | Not started | | |
| M03 Retrieval and compliance | Mon 14 Dec | Not started | | |
| M04 Redlines and quality gate | Tue 15 Dec | Not started | | |
| M05 Workflow (parts 1 and 2) | Wed 16 to Thu 17 Dec | Not started | | |
| M06 Workbench end to end | Fri 18 Dec | Not started | | |
| M07 Auth and governance | Sat 19 Dec | Not started | | |
| M08 Safety, MCP, tracing | Sun 20 Dec | Not started | | |
| M09 Deploy | Mon 21 Dec | Not started | | |
| M10 Harden and ship | Tue 22 Dec | Not started | | |
| Buffer | Wed 23 to Thu 24 Dec | | | |

## Log

Newest first. Three lines per day: what shipped, the numbers, and what blocked.

- **Fri 11 Dec (Day 0):**
  - Shipped: `CLAUDE.md`, `Makefile` (check and smoke live, the rest stubbed), `docs/spec.md`, `docs/architecture.md`, `docs/milestones/M01`–`M10`, Claude settings and lint hook.
  - Numbers: `make check` green.
  - Blocked: `make smoke` needs the endpoint and key in `.env`.

## Next

Finish Day 0:
1. Close this session and move the repo to `C:\MJ\Projects\PersonalProjects\RedlineAIApp\redline` (no spaces). Reopen the session on the new path.
2. Install make.
3. Fill in `.env` and get three OK lines from `make smoke`.
4. Add `.mcp.json` (Azure MCP, Microsoft Learn MCP, Playwright MCP).
5. Push.

Then M01, step A1.
