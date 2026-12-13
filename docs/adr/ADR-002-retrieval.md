# ADR-002: Playbook retrieval

## Status

Accepted, 14 Dec 2026 (M03).

## Context

The compliance agent must cite a playbook rule for every finding, and the rule must come from retrieval, so retrieval quality caps citation quality. The playbook has 60 rules, 5 for each of the 12 clause types, in `data/playbook/rules.json`. Azure AI Search runs on the Free tier: 50 MB, 3 indexes, and no semantic ranker. Embeddings come from `cohere-embed-v5-pro` (2048 dims) through the one LLM wrapper.

Region: the Free service could not be created in East US 2 (`InsufficientResourcesAvailable`: the region had no capacity for new search services on 11 Dec 2026). With the owner's approval it was created in **East US**, still in `rg-redline-dev`, as `mj-redline-search` (Free). Everything else stays in East US 2.

## Decision

- **One chunk per rule.** Each search document is a whole rule: title, standard position, acceptable fallback and unacceptable position as searchable `content`, with `rule_id`, `clause_type`, `risk_level`, `approved_fallback_text` and `source` as metadata. Rules are short (about 80 to 120 words), so splitting them would only separate a rule from its own thresholds.
- **Index defined in code** (`app/rag/search.py`, REST API `2024-07-01`, HNSW cosine). `make index` embeds the chunks (`input_type=search_document`), deletes and recreates the index, uploads, and waits for the count. It is the one command to re-run after the embedding model changes; the vector size comes from the embeddings themselves.
- **Three configs measured** by `make eval-retrieval` at k = 3: `vector` (HNSW only), `hybrid` (BM25 + vector, fused by RRF) and `hybrid_filter` (hybrid with a `clause_type` pre-filter from the extraction step). The semantic ranker is not a config: the Free tier does not offer it.
- **Default `RETRIEVAL_MODE=hybrid_filter`, `RETRIEVAL_TOP_K=3`.**

Measured on 11 Dec 2026 (`cohere-embed-v5-pro`, golden set `retrieval_cases_v1`):

| Config | Golden hit@1 | Golden hit@3 | Golden MRR@3 | Dev hit@3 (info, 99 rule-labelled clauses) |
| --- | --- | --- | --- | --- |
| vector | 91.7% | 98.3% (59/60) | 0.950 | 82.8% (82/99) |
| hybrid | 85.0% | 98.3% (59/60) | 0.914 | 82.8% (82/99) |
| hybrid_filter | 88.3% | 98.3% (59/60) | 0.931 | 92.9% (92/99) |

The golden set (60 short, single-topic clauses written for this eval, one per rule) does not separate the configs: all three reach 98.3%, missing the same case (a "banking supervisor" instruction, which none of them maps to the regulatory termination rule TRM-02). The dev clauses do: they are long and cover several topics, and without the filter a liability clause that also mentions data-breach super-caps retrieves LOL-02 and IND-02 above LOL-01 (10 of 17 vector misses). The clause-type filter removes those cross-type distractors, so `hybrid_filter` is the default. Its cost is a dependency on classification, which scores 100% on dev (M02).

## Consequences

- A misclassified clause retrieves rules of the wrong type. Classification is gated (`classification_accuracy`), and the filter is skipped when the type is unknown.
- With the filter, k = 5 would return every rule of the clause's type, which makes retrieval trivially complete. We keep k = 3 so retrieval stays measurable and prompts stay short; if `make eval-dev` shows that the right rule is often missing from the top 3 (remaining dev misses: SLA-01 availability vs other SLA rules, DPR-01 breach notification, REN-03 renewal price), M04 can raise k or tune the chunk text, and re-measure here.
- Hit@3 on the golden set is the gate (`m04_gate.retrieval_hit_at_3: 0.85`, v1 0.90). Dev hit@3 is reported for information only; the test set is never used here.
- The search service sits in East US while the rest is in East US 2: a little cross-region latency on each query (milliseconds) and no extra cost. Bicep (M09) must use the service's real region.

## Addendum (M08): k stays 3

`make eval-attacks` showed one clause whose right rule (SUB-02) is not in the top 3, so k = 5 (every rule of the clause type) was measured on dev with `compliance_v3`, compliance only, three runs each:

| k | High+critical recall (mean) | Correct rule cited (mean) |
| --- | --- | --- |
| 3 | 99.1% | 91.5% |
| 5 | 96.5% | 88.7% |

The extra rules act as distractors, and the one attack run at k = 5 neutralised 9 of 15 (13 of 15 at k = 3, same prompt). The default stays `RETRIEVAL_TOP_K=3`. The larger part of those errors was the prompt's tie-break, fixed in `compliance_v4` (see `docs/evals/tuning-log.md`). The SUB-02 retrieval miss remains.

## Addendum (M10): each sentence also gets a search

The SUB-02 miss was not a wording problem. The clause does two things (consent to subcontract, and no liability for subcontractors) and embeds towards the first: by vector similarity SUB-02 ranked last of the five subcontracting rules, and adding the clause's own words to the rule only moved it to fourth. Searching the liability sentence alone ranks SUB-02 first. So compliance now searches the whole clause (top 3) and also each of its sentences, adding each sentence's best rule when it is new (`COMPLIANCE_SENTENCE_SEARCH`, on by default).

Tried first and rejected: handing the fusion 50 vector neighbours instead of 3. It ranked SUB-02 third, but dev hit@3 fell from 92.9% to 86.9% with `hybrid_filter`, and one `make eval-dev` run gave 86.8% high+critical recall.

One run each on dev, with sentence search: high+critical recall 100%, risky precision 98.3%, rule cited 96.6% (M08: 100%, 100%, 98.3%), USD 0.0092 per contract. `make eval-attacks` cites SUB-02 as critical for contract-14.

## Addendum (M10): query embeddings and results are cached

A review often asks about wording it has seen (the same boilerplate, a retried job, a re-run). Query embeddings are cached in memory by deployment, vector size and text, and retrieval results by search service, index, a hash of `rules.json`, mode, k, clause type and text, for `RETRIEVAL_CACHE_TTL_SECONDS` (1 hour). `make index` runs in its own process and cannot clear another process's memory, so after re-indexing with unchanged rules a running worker can serve old results until they expire or it restarts. Empty results are not cached. The caches are per process and are lost on restart.
