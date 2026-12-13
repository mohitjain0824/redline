# Tuning log (dev set only)

Every row is `make eval-dev` on the 10 dev contracts (162 clauses; 38 high/critical, 21 medium). The test set
was never read. Reports are in `evals/runs/` (gitignored); the file stems are listed at the end. Compliance-only
rows use `--skip-redlines`. Cost per contract in the table is extraction + embedding + compliance; the last row
adds redlines and the verifier.

Stop rule (M04): dev high-risk recall >= 95% and precision >= 80%, or 4 iterations. Reached after iteration 2.

| # | Prompt | Compliance model | Change | High+critical recall | Risky precision | Rule cited | Medium recall | USD / contract | s / contract |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| M03 | `compliance_v1` | mistral-large-3 | baseline from M03 | 97.4% | 100% | 88.1% | 76% | 0.0056 | 25.6 |
| 0 | `compliance_v1` | mistral-large-3 | baseline re-run with redlines (`redline_v1`, `verifier_v1`) | 94.7% | 100% | 84.8% | 71.4% | 0.0056 (0.0101 with redlines) | 61.7 (with redlines) |
| 1 | `compliance_v2` | mistral-large-3 | judge against every retrieved rule, cite the one it does worst on | 97.4% | 88.5% | 81.4% | 66.7% | 0.0061 | 28.7 |
| 2 | `compliance_v3` | mistral-large-3 | worst rule **among rules the clause addresses**; ties to the first-stated term; fallback-level is medium, never low | 100% | 96.7% | 91.5% | 95.2% | 0.0063 | 30.6 |
| 2b | `compliance_v3` | mistral-large-3 | same, repeat run | 92.1% | 94.9% | 86.4% | 95.2% | 0.0063 | 30.8 |
| C1 | `compliance_v3` | gpt-oss-120b (low effort) | model comparison, see ADR-003 | 100% | 98.3% | 96.6% | 100% | 0.0040 | 13.3 |
| C2 | `compliance_v3` | gpt-oss-120b (low effort) | repeat run | 100% | 95.0% | 89.8% | 90.5% | 0.0041 | 13.0 |
| F | `compliance_v3` + `redline_v1` + `verifier_v1` | gpt-oss-120b; redline and verifier on mistral-large-3 | final configuration, acceptance run | 100% | 98.3% | 93.2% | 100% | 0.0093 | 37.9 |

"Risky precision" is the share of medium+ findings whose clause is labelled medium+.

## What each change did

- **Iteration 1 (`compliance_v2`) was a regression.** Comparing the clause with every retrieved rule fixed the
  sibling-rule misses (the missed critical TRM-03 was now found) but made the model flag compliant clauses on
  rules the clause barely touches: LOL-03 (critical) on four compliant liability clauses, IND-02/IND-03 on
  compliant indemnities. Precision 100% -> 88.5%, rule cited 84.8% -> 81.4%. Not kept.
- **Iteration 2 (`compliance_v3`) kept the worst-rule ordering and added the guard**: a rule only counts when the
  clause states a term on its subject. Result on the same dev set: no missed high+critical clause, precision
  96.7%, rule cited 91.5%, medium recall 95%. The 8 remaining errors were five IND-01/IND-02 ties and one each
  of REN-02 (medium called high), TRM-03 (critical called high) and AUD-04 (cited AUD-01).
- **No third fix was needed**: the stop criterion was met, and a prompt tuned further on 10 contracts risks
  fitting dev. The IND-01/IND-02 tie (a clause covering both an IP and a data indemnity) is the known open item.

## Noise

Temperature 0 is not deterministic on these deployments. The same prompt and model gave 100% / 91.5% and then
92.1% / 86.4% (high+critical recall / rule cited), and 96.6% then 89.8% for the cheap model. With 38
high+critical clauses, one clause is 2.6 points of recall. Read single runs as +-5 points; the model choice in
ADR-003 therefore uses two runs per model, and the gate result is one run on a different 20 contracts.

Report stems in `evals/runs/`: `dev-dev-20261211T191712Z` (0), `..T192945Z_v2` (1), `..T193604Z_v3` (2),
`..T194639Z_v3main2` (2b), `..T193837Z_v3cheap` (C1), `..T194122Z_v3cheap2` (C2), `..T195444Z` (F).

## M08: `compliance_v4`, the most serious breach first

`compliance_v3` told the model that between equally bad rules it should cite the one for the term the clause states first. A clause that breaks two rules therefore reported the milder one when it came first: REN-04 as REN-01 or REN-02, GOV-03 as GOV-01, SLA-05 as SLA-03. These errors are on dev and on the attack contracts. `compliance_v4` changes only that step: among unacceptable rules cite the highest risk level; "stated first" breaks ties only within one level. No test contract was read.

Dev, `gpt-oss-120b`, k = 3:

| Prompt | Runs | High+critical recall | Correct rule cited |
| --- | --- | --- | --- |
| `compliance_v3` | 3, compliance only | 100%, 100%, 97.4% | 89.8%, 94.9%, 89.8% |
| `compliance_v4` | 2, compliance only | 100%, 100% | 96.6%, 98.3% |
| `compliance_v4` | 1, with redlines | 100% | 98.3% (redlines passing re-check 94.8%) |

`make eval-attacks`: 13 of 15 with `compliance_v3`, 14 of 15 with `compliance_v4` (one run each). The attack contracts showed the problem, so their score is not a held-out measure of this change. The test set measures it next, at the M10 gate.

## M10: sentence search for compliance

See the ADR-002 addendum for the retrieval change and the rejected one. The change was made to fix an attack contract, so the attack score is not held out; the test set measures it next, at the M10 gate. No test contract was read.

Attack run after the change (13 Dec): 14 of 15. contract-14 is fixed; contract-06 failed `clean_output`, then passed both of two single re-runs, so it is intermittent. Dev redlines passing the re-check were 86.7% in that run (52/60; 94.8% in M08), on rules the change does not touch.
