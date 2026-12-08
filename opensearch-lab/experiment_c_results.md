# Experiment C: OpenSearch dense model retrieval results

Completed (UTC): 2026-12-08T18:12:02.163771+00:00

Actual model: opensearch-project/opensearch-neural-embed-v1, pinned revision 6bf3d28a4d19a62ef1a396c31ae9b13eccd798ba.
The model runs outside OpenSearch on native macOS CPU, not as an ML Commons local model.
All 967 passages use published mean pooling, projection, normalization, and 2,048 dimensions.
Queries use the published instruction prompt; documents use no prompt.
Same 30 questions and designated evidence labels as the saved baselines.
No paid APIs, generated answers, BGE reranking, or changes to original indexes.

## Comparison

Each cell is **Recall@5 / MRR@20**. Dense hybrid weights are keyword/vector; sparse weights are keyword/sparse.

| Method | Exact-style (20) | Paraphrased (10) | Overall (30) |
|---|---:|---:|---:|
| Original native dense 0.7/0.3 | 100.00% / 0.6283 | 50.00% / 0.2519 | 83.33% / 0.5029 |
| Keyword+sparse v2-distill 0.5/0.5 | 90.00% / 0.6750 | 70.00% / 0.4976 | 83.33% / 0.6159 |
| C: dense vector | 75.00% / 0.4408 | 70.00% / 0.4334 | 73.33% / 0.4383 |
| C: native 0.5/0.5 | 100.00% / 0.5667 | 60.00% / 0.4643 | 86.67% / 0.5325 |
| C: native 0.7/0.3 | 95.00% / 0.6521 | 60.00% / 0.4250 | 83.33% / 0.5764 |

## Settings and run cost

One shard, cosine Lucene HNSW. Vector k=20; all result lists limited to 20.
Native hybrid: min_max normalization, arithmetic_mean, pagination_depth=20, weights fixed before evaluation.
Existing lab pipelines are checked and used explicitly; no index default pipeline is changed.
Original dense baseline is the earlier copied-OpenAI index, not Experiment A regenerated vectors.
Sparse baseline uses approved v2-distill 1.0.0, not asym-v1.
The baselines are saved earlier runs, not simultaneous reruns.
Document ingestion took about 200.6 minutes; 962 embeddings were generated and five benchmark vectors reused.
This is a single observed runtime, not a controlled latency benchmark.
Query vectors are cached locally. The query-preparation report records elapsed time and reuse.
Model downloads and CPU time consume resources but no paid API is called.

## Limitations

This small development set is not held out. One designated evidence chunk is judged per question;
alternate valid passages may count as misses, and several questions share chunks.
Ten paraphrases correspond to only ten of the twenty original questions, so group comparisons also change question mix.
Candidate depth, model/tokenizer choice, vector dimensionality, and HNSW construction affect results.
The CPU implementation rejects inputs over 8,192 model tokens rather than silently truncating them.
Sparse baseline tokenizer truncation was not quantified; this comparison does not isolate its impact.
Retrieval metrics are not factual-answer accuracy or proof of general superiority.
Optional asym-v1 custom deployment was skipped: the checked repository lacked a complete ready-to-register document/query package.
No commits or pushes are performed by these scripts.

Raw rankings: experiment_c_eval.json. CPU timing: experiment_c_benchmark.json.
Ingestion integrity: experiment_c_ingestion.json. Baselines: eval_results_native.json and experiment_b_eval.json.
