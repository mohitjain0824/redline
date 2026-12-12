# ADR-004: A fixed workflow with a human gate, run as a durable job (M05)

## Status

Accepted, 2026-12-12.

## Context

A review takes many model calls, must cite the playbook for every finding, and must not close a high-risk item without a Manager. It can wait days for that decision, and the process running it can die at any point. The choice is between agents that decide their own next step and a fixed graph in which the model only fills typed slots.

## Decision

**A fixed LangGraph graph, not free agents** (`docs/graph.png`):

```text
ingest -> extract -> prepare -> clause subgraph per clause (Send) -> collect
       -> approval_gate -> summary -> finalize
```

The model never chooses the route. Code does, from typed output: a clause's risk level decides whether it is redlined, and whether the review pauses.

**Autonomy is allowed in two places only**, both bounded:

| Where | What the model decides | Bound |
| --- | --- | --- |
| Redline and verify loop | The wording of the replacement text, then whether it meets the cited rule | At most 2 rounds; drafts start from the rule's approved fallback; the result is a proposal a person accepts or rejects |
| Contract Q&A (M06) | Which of three read-only tools to call | No tool writes anything; answers carry citations |

**The approval gate** is an `interrupt()` after every clause has finished, not one per clause, so the Manager gets the whole queue at once and the parallel clause work is never held up. The node reads the decisions from the database each time it runs: a resume only wakes it, so decisions can arrive in any order, and it pauses again while any is missing.

- **High and critical** findings pause. **Medium** findings are redlined and left to the Analyst.
- **Unassessed** clauses (retrieval or model failure) also pause. Their risk is unknown, so they fail closed.
- The summary runs only after the gate, so a memo can never describe an undecided high-risk item.

**The API never runs a review.** It queues a job in Postgres; a worker claims it with `SELECT ... FOR UPDATE SKIP LOCKED` on a 30 second lease, renewed every 10 seconds. An advisory lock keeps one job per contract at a time. The graph is checkpointed in Postgres under the review's ID.

**A step that runs twice must be harmless**, because a lease can expire and a process can die between a commit and its checkpoint:

- ingest and extraction are skipped when the contract already has them;
- a finding is stored once per clause and review (unique index), and a stored clause is not assessed again;
- events carry a key, so a re-run step does not repeat them;
- review totals are summed from the `llm.call` events, so a crash loses no spend.

What is repeated: a model call that was in flight when the worker died, and one batched embedding call for the clauses not yet stored.

**Checkpoints are data.** The serialiser loads only the five types the graph keeps in state (`app/graph/checkpoint.py`); anything else in a checkpoint row is refused rather than imported.

**Postgres as the queue, not a broker.** The expected load is tens of reviews an hour. Jobs, findings, events and checkpoints share one database, so a review's state changes in one transaction and there is no extra service to run or pay for.

## Consequences

- The path of any review is readable from the graph and its event log, which is what an auditor needs.
- A new behaviour is a code change to the graph, not a prompt change. That is intended.
- Changing the graph's shape while reviews are paused can strand them: a checkpoint names the node to resume. Release such a change only when no review is awaiting approval, or keep the old node names.
- Changing a state type needs the serialiser's list and `tests/test_workflow.py` updated together.
- The checkpoint tables belong to LangGraph (`PostgresSaver.setup()` creates and upgrades them), not to Alembic.
- Beyond a few workers, polling the jobs table would give way to `LISTEN/NOTIFY` or a broker.
