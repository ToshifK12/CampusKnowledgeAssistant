# Native hybrid evaluation results

Completed (UTC): 2026-12-08T04:04:18.066298+00:00
Index: `campus-lab-chunks-v1`; indexed passages: 967.

Weights are keyword/vector. Candidate depth and MRR cutoff are 20.
Normalization: min_max; combination: arithmetic_mean. RRF baseline: k=60.

## Exact (n=20)

| Method | Recall@5 | MRR@20 |
|---|---:|---:|
| Keyword | 95.00% | 0.6835 |
| Vector | 65.00% | 0.4187 |
| RRF | 85.00% | 0.6151 |
| Native 0.5/0.5 | 90.00% | 0.5609 |
| Native 0.7/0.3 | 100.00% | 0.6283 |
| Native 0.3/0.7 | 80.00% | 0.4885 |

## Paraphrased (n=10)

| Method | Recall@5 | MRR@20 |
|---|---:|---:|
| Keyword | 30.00% | 0.1428 |
| Vector | 40.00% | 0.2436 |
| RRF | 60.00% | 0.3168 |
| Native 0.5/0.5 | 60.00% | 0.2750 |
| Native 0.7/0.3 | 50.00% | 0.2519 |
| Native 0.3/0.7 | 50.00% | 0.2708 |

## All (n=30)

| Method | Recall@5 | MRR@20 |
|---|---:|---:|
| Keyword | 73.33% | 0.5032 |
| Vector | 56.67% | 0.3603 |
| RRF | 76.67% | 0.5156 |
| Native 0.5/0.5 | 80.00% | 0.4656 |
| Native 0.7/0.3 | 83.33% | 0.5029 |
| Native 0.3/0.7 | 70.00% | 0.4160 |

## Interpretation and limits

Native 0.7/0.3 had the highest overall Recall@5 (25/30). RRF had the highest overall MRR@20.
On paraphrases, RRF and native 0.5/0.5 tied on Recall@5 (6/10), with RRF higher on MRR@20.
On original queries, native 0.7/0.3 found all designated chunks in the top five, while BM25 placed them earlier on average (higher MRR).

This development set has 20 original-style questions and 10 paired paraphrases, sharing designated evidence chunks.
The exact label means original terminology-aligned wording, not literal exact matching.
The groups differ in size and question mix. Alternate supporting passages were not exhaustively judged.
These are retrieval metrics, not factual-answer accuracy or a representative benchmark.
No original application, PostgreSQL records, or project dependencies were modified.
The run made 30 query-embedding requests; vectors are now cached locally for unchanged questions.
