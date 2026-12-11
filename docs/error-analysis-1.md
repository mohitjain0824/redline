# Error analysis 1: M04 baseline on dev

Run: `make eval-dev`, 2026-12-11 19:17Z, `compliance_v1` + `redline_v1` + `verifier_v1`, all on `mistral-large-3`
(report `evals/runs/dev-dev-20261211T191712Z.{json,md}`, gitignored). Dev only: the test set was not read.

Baseline: high+critical recall 94.7%, risky-finding precision 100%, rule cited 84.8%, medium recall 71.4%,
redlines passing the re-check 94.2% (49 of 52), 1.19 rounds on average, USD 0.0101 and 62 s per contract.
The M03 baseline was 97.4% / 100% / 88.1%: the same prompt differs by a few clauses between runs even at
temperature 0, so one run is not precise to better than about 3 points on 38 high+critical clauses.

## The 11 errors, by failure mode

| Failure mode | Count | Clauses (contract/clause: label → prediction) | Cause |
| --- | --- | --- | --- |
| Fallback-level clause called low, **sibling rule cited** | 6 | 06/c03 PAY-01→PAY-02, 07/c04 SLA-01→SLA-04, 08/c05 CNF-01→CNF-05, 08/c09 LOL-01→LOL-02, 04/c09 LOL-01 high→LOL-02 low, 05/c14 GOV-01 medium→low | The prompt said to cite "the rule that governs the clause's main term". The model picked a retrieved rule the clause satisfies fully (LOL-02 super-cap, PAY-02 interest) and scored low |
| Clause covers two rules, **wrong one cited** | 3 | 03/c08, 04/c08, 09/c10 IND-01 → IND-02 (all medium) | One indemnity clause gives an IP indemnity limited to named jurisdictions (IND-01 fallback) and a data indemnity under the super-cap (IND-02 fallback). Both are medium; the label names the first-stated term, the model picked the higher-risk rule |
| **Critical missed** | 1 | 03/c10 TRM-03 critical → TRM-01 low | A 30-day termination for convenience by either party plus vendor suspension without notice. Judged against Meridian's own termination right (TRM-01, met) instead of the vendor's (TRM-03, unacceptable) |
| Overcall | 1 | 02/c13 REN-02 medium → high | A 90-day notice window with no reminder: the model used the rule's risk level instead of medium |

By clause type, 9 of the 11 errors cite a sibling rule of the same clause type (IND, LOL, PAY, SLA, CNF,
TRM). None is a retrieval miss: every cited rule was retrieved (dev hit@3 is 92.9%), so the model is choosing
among the right rules. The other two (GOV-01 called low, REN-02 called high) cite the right rule with the wrong level.

Redline failures (3 of 52): 04/c07 (AUD-04, notice period still above the fallback), 04/c08 and 09/c10
(IND-02: the draft kept the super-cap where the verifier wanted unlimited). All three stopped at 2 rounds; the
verifier's issue text was specific and correct. The IND-02 cases come from the same IND-01/IND-02 confusion above.

## Fixes planned (one at a time, re-run after each)

1. **Rank retrieved rules by how badly the clause does on them** (`compliance_v2`): compare the clause with every
   retrieved rule; cite the rule it falls shortest on. Targets the 6 sibling-rule errors and the TRM-03 miss.
2. **Only rules the clause addresses count, ties go to the first-stated term, fallback-level is medium** (`compliance_v3`),
   if fix 1 over-flags. Targets the IND-01/IND-02 tie and false alarms.
3. Reserved: a clause-type specific note for indemnification. Not needed (see the tuning log).
