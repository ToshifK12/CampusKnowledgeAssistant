# Experiments A and B: retrieval comparison

Sparse evaluation completed (UTC): 2026-12-08T08:19:28.011454+00:00

## What was tested

- Original: saved six-method baseline on copied PostgreSQL embeddings.
- A: same dense model and 967 passages, with document embeddings generated through an OpenSearch ingest pipeline.
- B: local v2-distill learned sparse search and fixed 50/50 keyword+sparse native hybrid.
- The requested asym-v1 was not used; the user explicitly approved the documented v2-distill substitute.
- Same 30 questions, designated evidence labels, Recall@5, and MRR@20.
- Original and A results are saved earlier runs; this is not a simultaneous rerun of every method.
- Sparse hybrid weights are keyword/sparse, chosen before scoring; no weight sweep was conducted.
- New sparse evaluation made zero paid API calls. Experiment A ingestion incurred OpenAI document-embedding usage.

## Results

Each cell is **Recall@5 / MRR@20**. Native dense weights are keyword/vector.

| Index / method | Exact-style (20) | Paraphrased (10) | Overall (30) |
|---|---:|---:|---:|
| Original / Keyword | 95.00% / 0.6835 | 30.00% / 0.1428 | 73.33% / 0.5032 |
| Original / Vector | 65.00% / 0.4187 | 40.00% / 0.2436 | 56.67% / 0.3603 |
| Original / RRF | 85.00% / 0.6151 | 60.00% / 0.3168 | 76.67% / 0.5156 |
| Original / Native 0.5/0.5 | 90.00% / 0.5609 | 60.00% / 0.2750 | 80.00% / 0.4656 |
| Original / Native 0.7/0.3 | 100.00% / 0.6283 | 50.00% / 0.2519 | 83.33% / 0.5029 |
| Original / Native 0.3/0.7 | 80.00% / 0.4885 | 50.00% / 0.2708 | 70.00% / 0.4160 |
| A: ingest dense / Keyword | 95.00% / 0.6835 | 30.00% / 0.1428 | 73.33% / 0.5032 |
| A: ingest dense / Vector | 65.00% / 0.4187 | 40.00% / 0.2436 | 56.67% / 0.3603 |
| A: ingest dense / RRF | 85.00% / 0.6151 | 60.00% / 0.3168 | 76.67% / 0.5156 |
| A: ingest dense / Native 0.5/0.5 | 95.00% / 0.5921 | 60.00% / 0.2750 | 83.33% / 0.4864 |
| A: ingest dense / Native 0.7/0.3 | 100.00% / 0.6200 | 40.00% / 0.2347 | 80.00% / 0.4916 |
| A: ingest dense / Native 0.3/0.7 | 80.00% / 0.5094 | 60.00% / 0.2885 | 73.33% / 0.4358 |
| B: sparse / Sparse v2-distill | 85.00% / 0.6010 | 70.00% / 0.4750 | 80.00% / 0.5590 |
| B: sparse / Keyword+sparse 0.5/0.5 | 90.00% / 0.6750 | 70.00% / 0.4976 | 83.33% / 0.6159 |

## Settings and integrity

All indexes contain the same 967 passage IDs, text, and source metadata. Sparse vectors are stored in rank_features.
Sparse ingestion: sparse_encoding, v2-distill 1.0.0, max_ratio pruning at 0.1.
Sparse retrieval: neural_sparse with query_text and the same deployed local model. No two-phase search pipeline is configured.
Keyword+sparse: native hybrid query, normalization-processor, min_max normalization, arithmetic_mean combination, weights [0.5, 0.5].
Result size and MRR cutoff: 20. Hybrid pagination_depth: 20 per clause on the single shard.
No BGE reranking, generated answers, PostgreSQL changes, or updates to the original index.

## Interpretation and limitations

This is a small development set, not a held-out benchmark. Only one designated answer chunk per question is judged;
alternate valid evidence can be scored as a miss. Some questions share chunks. Ten paraphrases pair with only ten
of the twenty original questions, so aggregate group differences also change the question mix.
Retrieval scores are not answer correctness or a measure of production reliability.
The sparse model differs from the OpenAI dense model and may truncate long inputs with its own tokenizer.
The original chunk boundaries were retained; truncation counts and lost answer spans were not measured.
Sparse pruning may remove useful terms. This run does not isolate model, pruning, truncation, or fusion effects.
No latency, memory, storage, or monetary-cost benchmark was conducted.
Raw per-question sparse rankings and dataset/index fingerprints are in experiment_b_eval.json.
Original baseline: eval_results_native.json. Experiment A: experiment_a_eval.json.
The actual sparse model must always be reported as v2-distill, not asym-v1.
