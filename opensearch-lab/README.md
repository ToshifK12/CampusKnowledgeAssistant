# OpenSearch retrieval experiment

## New: Search Relevance Workbench Hybrid Optimizer

The completed SRW experiment is documented in [srw_results.md](srw_results.md).
It imported the same 30 questions and existing designated evidence labels,
then completed two 82-setting sweeps (2,460 query-variants each). The installed
OpenSearch 3.10.0 Search Relevance plugin was already available; no Compose
changes or enabling flag were required. Existing corpus indexes were not written.

SRW supplies scored variants. Our explicit selection rule was highest macro
NDCG@20, then MRR@20, then a deterministic parameter-string tie-break:

- OpenAI dense on Experiment A: **l2 / arithmetic_mean / keyword-neural 0.5/0.5**.
- Local v2-distill sparse: **RRF, rank_constant=20, equal clause weights**.

Independent evaluation uses the existing Python metrics, cached dense query
vectors through `knn`, and live local `neural_sparse`. Each cell is
**Recall@5 / MRR@20**:

| Method | Exact (20) | Paraphrased (10) | Overall (30) |
|---|---:|---:|---:|
| Saved original OpenAI native 0.7/0.3 | 100.00% / 0.6283 | 50.00% / 0.2519 | 83.33% / 0.5029 |
| Saved keyword+sparse 0.5/0.5 | 90.00% / 0.6750 | 70.00% / 0.4976 | 83.33% / 0.6159 |
| SRW dense pick, cached-vector recheck | 95.00% / 0.7088 | 60.00% / 0.3136 | 83.33% / 0.5771 |
| SRW sparse pick, local recheck | 90.00% / 0.6937 | 60.00% / 0.5549 | 80.00% / 0.6475 |

These picks improve MRR against the requested saved comparators, but neither
improves overall Recall@5. Dense SRW live-neural scoring was **80.00% / 0.5734**;
the cached-vector recheck differed on four queries. Both are reported, not
presented as identical executions. Sparse aggregate scores matched exactly.
The dense optimizer used the Experiment A regenerated document vectors, whereas
the original hand-tuned dense baseline used copied PostgreSQL vectors. The full
report also includes the saved Experiment A 70/30 same-index comparator.

Dense ML Commons predictions increased by **2,460**. Estimated query embedding
cost was **$0.00081508** at $0.02/million input tokens, not a billing receipt.
Sparse and the independent cached-vector recheck made no paid calls.
No held-out evaluation: tuning and scoring reuse this small development set.
Only designated positives are labeled; alternate valid evidence remains
incompletely judged. The original extraction and tokenizer limitations remain.

Preparation: `prepare_srw.py`, `prepare_srw_configs.py`. Explicit launch/status:
`run_srw_optimizer.py`. Collection: `collect_srw_results.py`. Independent scoring:
`eval_srw.py`. Report rendering: `write_srw_report.py`. Run instructions and
cluster-specific resource-ID cautions are in [srw_results.md](srw_results.md).
Git publication is handled separately from these experiment scripts.

An isolated search experiment using the Campus Knowledge Assistant's university
PDF passages. It compares keyword search, semantic search, rank fusion, and
OpenSearch's native weighted hybrid search against PDF-verified evidence.

**Corpus:** 967 passages from three public Minot State documents, with existing
1,536-dimensional `text-embedding-3-small` embeddings and source/page metadata.
**Evaluation:** 20 original terminology-aligned questions and 10 student-style
paraphrases. No answer generation or BGE reranking is included.

## Search setup

| Method | Implementation |
|---|---|
| Keyword | OpenSearch BM25; analyzed text matching with OR semantics |
| Vector | Lucene HNSW approximate nearest neighbors with cosine similarity |
| RRF | Client-side fusion of rankings, summing `1 / (60 + rank)` |
| Native hybrid | OpenSearch `hybrid` query plus a search pipeline using `normalization-processor`, `min_max`, and `arithmetic_mean` |

Native weights are **keyword/vector**: **0.5/0.5**, **0.7/0.3**, and **0.3/0.7**.
Each input method retrieves up to 20 candidates. Native hybrid uses
`pagination_depth=20` and vector `k=20` on one shard. Its three named pipelines
are lab-prefixed and do not become the index's default pipeline.

## Results

Each cell reports **Recall@5 / MRR@20**. `exact` is the original query-style
label; it does not mean literal phrase matching.

| Method | Exact-style (20) | Paraphrased (10) | Overall (30) |
|---|---:|---:|---:|
| Keyword | 95.00% / 0.6835 | 30.00% / 0.1428 | 73.33% / 0.5032 |
| Vector | 65.00% / 0.4187 | 40.00% / 0.2436 | 56.67% / 0.3603 |
| RRF | 85.00% / 0.6151 | 60.00% / 0.3168 | 76.67% / 0.5156 |
| Native 0.5/0.5 | 90.00% / 0.5609 | 60.00% / 0.2750 | 80.00% / 0.4656 |
| Native 0.7/0.3 | 100.00% / 0.6283 | 50.00% / 0.2519 | 83.33% / 0.5029 |
| Native 0.3/0.7 | 80.00% / 0.4885 | 50.00% / 0.2708 | 70.00% / 0.4160 |

- **Recall@5:** fraction of labeled evidence chunks retrieved in the top five,
  averaged over questions. With one designated chunk per question, this is a hit rate.
- **MRR@20:** average reciprocal rank of the first designated chunk within 20
  results; a missing chunk scores zero. Higher values reward earlier placement.

### Takeaways and limitations

- Native **0.7/0.3** had the highest overall Recall@5: **25/30** questions.
- **RRF** had the highest overall MRR@20. On paraphrases, RRF and native
  0.5/0.5 tied at **6/10** top-five evidence hits; RRF placed evidence earlier.
- BM25 performed strongly on terminology-aligned questions, but its Recall@5
  fell to 30% on paraphrases. No method won every metric and question group.
- This is a small development set, not a held-out benchmark. The 10 paraphrases
  pair with only 10 of the 20 originals; group comparisons also change question
  mix. Questions share chunks. Alternate valid evidence is not exhaustively
  labeled and may count as a miss. These scores are **not answer accuracy**.
- Native fusion can differ from the client-side RRF candidate collection and tie
  handling. Normalization depends on candidate depth. No controlled performance
  or quality comparison against PostgreSQL was conducted.
- Source extraction limitations remain, including excluded catalog page 84.
  Indexing does not repair the original passages or their citation attribution.

Raw rankings, configuration, dataset fingerprint, index UUID/count, and run time
are recorded in [eval_results_native.json](eval_results_native.json).
[eval_results_native.md](eval_results_native.md) contains separate result tables.

## Isolation and files

Everything for this experiment lives in `opensearch-lab/`. The existing
application code, dependencies, configuration, schema, and PostgreSQL records
are unchanged. Indexing enforces a **read-only PostgreSQL transaction** and
writes copies only into the lab's OpenSearch index. Search/evaluation never
connect to PostgreSQL. Original application modules are not imported.

| File | Purpose |
|---|---|
| `docker-compose.yml` | OpenSearch and Dashboards 3.10.0 on an isolated network |
| `requirements.txt` | Separate lab Python dependencies |
| `index_docs.py` | Preview/copy existing chunks and vectors; resolve filenames from the inventory |
| `search.py` | Print top-five BM25, vector, and client-side RRF results |
| `native_hybrid.py` | Define the three lab-only normalization pipelines and queries |
| `eval.py` | Evaluate all six methods, split by question type |
| `eval_questions.json` | 30 questions, labels, expected facts, and source verification metadata |
| `evaluation_evidence.json` | Public passage snapshots for reviewing evidence |
| `eval_verification.md` | Original PDF verification record for the 20 base questions |

Runtime data, embedding caches, temporary renders, virtual environments, and
`.env` files are ignored. Host CPU, memory, disk, and Docker Desktop are shared
resources even though application files and database writes are isolated.

## How to run

Prerequisites: Docker Desktop running, Python 3, and an existing copy of the
Campus Knowledge Assistant corpus/database with its document inventory.
The lab is not a standalone document downloader or parser.

From the repository root:

```bash
cd opensearch-lab
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
docker compose config --quiet
docker compose up -d
```

These commands install packages only into the lab environment and start two
background services. OpenSearch is at http://127.0.0.1:9200 and Dashboards at
http://127.0.0.1:5601. Security is disabled **for local development only**; both
ports bind to localhost. No OpenAI calls occur during startup.

### Index the existing corpus

The existing PostgreSQL service must be available. Configuration is read from
the parent project's `.env`, optionally overridden by a lab `.env`, then shell
environment variables. Required names are `POSTGRES_DB`, `POSTGRES_USER`, and
`POSTGRES_PASSWORD`; host/port default to `127.0.0.1:5432`. Do not commit values.

```bash
.venv/bin/python index_docs.py          # preview only
.venv/bin/python index_docs.py --write  # copy to the lab index
curl --fail http://127.0.0.1:9200/campus-lab-chunks-v1/_count
```

No embeddings are regenerated and no OpenAI calls are made. Repeated indexing
replaces the same chunk IDs instead of duplicating them, but does not remove
stale IDs deleted from the source. An interrupted bulk run can leave a partial
index. Reindexing is unnecessary for repeating searches.

### Search and evaluate

Set `OPENAI_API_KEY` locally for vector/hybrid comparisons. Code reads the same
configuration layers; it never prints the key. Only questions are sent to the
embedding API; passages stay local. Do not paste credentials into source files.

```bash
.venv/bin/python search.py "CSCI 160" --keyword-only
.venv/bin/python search.py "How do I drop a class?" --full-text
.venv/bin/python eval.py
.venv/bin/python eval.py --review Q21
.venv/bin/python eval.py --run
```

Keyword-only search and evaluation preview/review make no paid calls. A normal
search comparison makes one paid embedding request. A full evaluation makes
**up to 30 paid embedding requests**, sharing each question vector across all
methods. It creates/updates only lab-prefixed search pipelines and saves results
inside this folder. Query vectors are cached under `.cache/eval_embeddings/`
(ignored by Git), so subsequent unchanged questions reuse them. A fresh clone
has no cache and requests all 30 embeddings. No automatic API retries occur.

The evaluator checks source filename, page, excerpt, and passage fingerprint
before paid requests. Changed evidence requires review. A completed run replaces
`eval_results_native.json`; a failed run leaves any previous completed file intact.
Check its timestamp and dataset fingerprint before interpreting it as a new run.

### Stop or troubleshoot

```bash
docker compose logs --tail=80 opensearch
docker compose exec opensearch df -h /usr/share/opensearch/data
curl --fail 'http://127.0.0.1:9200/_cluster/state/blocks?pretty'
docker compose down
```

`down` removes only the lab containers/network; data under `.data/opensearch/`
persists and the existing `campus-db` service is unaffected. Never use Docker-wide
cleanup to reset this experiment. Docker Desktop should have at least 4 GB
available; the 512 MB Java heap is only part of OpenSearch's memory footprint.

During setup, the host disk reported about 95% usage. The lab therefore uses
minimum-free-space thresholds: low **8 GB**, high **6 GB**, flood stage **4 GB**.
Disk protection remains enabled, but these thresholds are less conservative than
the defaults and do not free storage. They apply only to the lab cluster. If disk
pressure blocks indexing, inspect capacity and logs rather than disabling protection.

## References

- [OpenSearch Docker setup](https://docs.opensearch.org/latest/install-and-configure/install-opensearch/docker/)
- [Native normalization processor](https://docs.opensearch.org/latest/search-plugins/search-pipelines/normalization-processor/)
- [Hybrid query](https://docs.opensearch.org/latest/query-dsl/compound/hybrid/)
- [OpenAI embeddings API](https://developers.openai.com/api/reference/resources/embeddings/methods/create)

## Experiment A: one-passage embed-at-ingest sample

Status: **sample passed; full ingestion and evaluation not run**.
`ingest_openai_sample.py` reads chunk 467 from the existing lab index, removes
its old embedding, and sends only its text/metadata to a **new** index,
`campus-lab-ingest-openai-v1`. Its `text_embedding` ingest pipeline invokes an
ML Commons remote OpenAI connector for `text-embedding-3-small`, explicitly
requesting 1,536 float dimensions. OpenSearch stores the resulting vector.
The original `campus-lab-chunks-v1` is not written; it remained at 967 passages.
The sample target contains one passage. See `experiment_a_sample.json`.

```bash
.venv/bin/python ingest_openai_sample.py                 # preview, no requests
.venv/bin/python ingest_openai_sample.py --write-sample  # setup + one paid embedding
```

The successful sample used one paid document-embedding request and no local
model downloads. The initial connector validation rejected punctuation in its
description before any inference; correcting the description resolved it.
Connector retry count is zero. Existing sample IDs are not overwritten by this
script, preventing an accidental duplicate paid sample request.

The API key is read from dotenv/environment configuration at runtime, never
hardcoded, printed, or saved into script/state/report files. ML Commons receives
and stores the connector credential internally in the lab's ignored runtime
data; `.env` is therefore not its only storage location. The cluster is local
and security-disabled: other clients that can reach it can use the connector.
Do not expose its ports or commit/back up runtime data as public artifacts.
Connector/model IDs alone are saved in ignored `.cache/experiment_a_state.json`.
The lab cluster trusts only the exact OpenAI embeddings endpoint for connectors.
No connector, index, pipeline, or model setting in the main Postgres app changes.

This changes embedding orchestration, not the embedding model. It does not
establish a retrieval-quality improvement. Full passage ingestion would incur
additional OpenAI costs and is intentionally deferred to a separate step.
Experiment B deployment is also not started: the named asym-v1 model exists
but is not in the documented pretrained ML Commons catalog; fallback choices
and constrained local memory require review before downloads.

### Experiment A: full ingestion completed

After the successful one-passage sample, `ingest_openai_corpus.py` generated
embeddings for the remaining **966 passages** through OpenSearch's
`text_embedding` processor. The new `campus-lab-ingest-openai-v1` index now has
**967 passages**, each with a valid 1,536-dimensional embedding. It uses the
same `text-embedding-3-small` model as the original corpus. Document embeddings
were requested in processor batches of 16; passage count is not HTTP-call count.
These are paid OpenAI operations. No local model weights were downloaded.

```bash
.venv/bin/python ingest_openai_corpus.py          # read-only preview
.venv/bin/python ingest_openai_corpus.py --write  # paid embeddings for missing IDs
```

The script skips already present, valid passages; it rejects changed metadata,
invalid existing vectors, and unknown target IDs. It sends text/metadata without
old embeddings, uses create operations in the new index, and does not delete or
overwrite existing target passages. No automatic retries are performed. An
interrupted run can leave partial target progress; preview before rerunning.

Verification covered all IDs, passage text, metadata, vector dimensions, finite
nonzero vectors, and a before/after fingerprint of the entire original index
snapshot (including its vectors). The original fingerprint was unchanged.
PostgreSQL was not accessed. See `experiment_a_ingestion.json` for the report.

**Next step remains evaluation**: this ingestion result is not a claim of
better retrieval. The new index has not yet been evaluated on the 30 questions.
Experiment B has not been deployed. Original baseline results remain unchanged.

### Experiment A: 30-question evaluation completed

`eval_ingest_openai.py` evaluated the new index using the same dataset,
PDF-verified labels, cached query embeddings, candidate depth, and metrics.
It runs read-only queries and refuses to generate a new query embedding if the
cache is missing. No new paid calls were made during this evaluation.

```bash
.venv/bin/python eval_ingest_openai.py
```

The new comparison is saved in `experiment_a_eval.md`, alongside per-question
rankings in `experiment_a_eval.json`. The saved baseline files are untouched.

Overall new-index results (Recall@5 / MRR@20): BM25 73.33% / 0.5032;
vector 56.67% / 0.3603; RRF 76.67% / 0.5156; native 0.5/0.5
83.33% / 0.4864; native 0.7/0.3 80.00% / 0.4916; native 0.3/0.7
73.33% / 0.4358. Exact/paraphrased splits and the original results appear
side by side in the report.

BM25, standalone vector, and RRF aggregate metrics matched the saved baseline.
Some native-hybrid rankings changed. Regenerated vectors, HNSW construction,
normalization, and ties may affect rankings; these observations do not isolate
a cause or establish that moving embedding orchestration improves quality.
The embedding model is unchanged. This is not a latency or cost benchmark.
Experiment B is still pending; no sparse model has been downloaded or deployed.

## Experiment B: approved sparse-model substitute

The requested `opensearch-neural-sparse-encoding-asym-v1` model exists, but it
was not in the documented pretrained ML Commons catalog when checked. Its
published Python examples use separate document and query towers. The user
approved trying `amazon/neural-sparse/opensearch-neural-sparse-encoding-v2-distill`
version 1.0.0 instead. Results from this substitute must not be labeled asym-v1.

`sparse_sample.py` registers a roughly 269 MB TorchScript model, deploys it on
the lab's single data node, and tests one passage in a NEW index. Registration
is asynchronous: its task ID and model ID are saved inside ignored `.cache/`.
Local inference requires CPU, native runtime memory, and potentially additional
runtime downloads. It makes no OpenAI requests. Memory and disk protections
remain enabled. Only the lab's `only_run_on_ml_node` setting is changed to allow
local inference on its single node.

```bash
.venv/bin/python sparse_sample.py                  # preview only
.venv/bin/python sparse_sample.py --deploy-sample  # download/deploy + one passage test
```

The sample uses `sparse_encoding` to turn text into token-weight pairs stored
in a `rank_features` field. `neural_sparse` encodes query text using the same
v2-distill model. The new index is `campus-lab-sparse-v2-distill-v1`; both dense
indexes remain unchanged. Pruning uses `max_ratio` with a ratio of 0.1. The
sample is chunk 469: a short course passage chosen to keep the first mechanics
test small. A one-document match verifies wiring, not retrieval quality.

The sparse model can truncate text at its own tokenizer limit; the existing
500-token chunks use a different tokenizer, so later evaluation must document
that potential loss of evidence. Full sparse ingestion, sparse-plus-keyword
hybrid search, and the 30-question comparison are separate later steps.

References:
- https://docs.opensearch.org/latest/vector-search/ai-search/neural-sparse-custom/
- https://docs.opensearch.org/latest/ml-commons-plugin/pretrained-models/
- https://huggingface.co/opensearch-project/opensearch-neural-sparse-encoding-asym-v1

### Sparse sample outcome

The approved v2-distill model successfully registered and deployed locally.
The `sparse_encoding` processor stored 143 weighted terms for chunk 469,
and a `neural_sparse` query returned that passage. No OpenAI calls were made.
The original index fingerprint still matched its prior snapshot, and the
Experiment A index remained at 967 documents. This is only a one-passage
mechanics check. See `experiment_b_sample.json`; full ingestion and evaluation
have not run. The actual model is v2-distill, not the requested asym-v1.

### Full sparse ingestion script

`ingest_sparse_corpus.py` copies text and metadata from the original lab index
into the separate sparse index and runs the deployed v2-distill model locally.
It sends neither dense embeddings nor precomputed sparse vectors. It skips
already-present valid target passages and rejects unknown IDs or changed data.

```bash
.venv/bin/python ingest_sparse_corpus.py          # read-only preview
.venv/bin/python ingest_sparse_corpus.py --write  # local inference for remaining passages
```

This makes no OpenAI requests and does not access PostgreSQL. Small bulk
requests contain four passages; the sparse processor's inference batch size is
one to limit memory pressure. It uses `max_ratio` pruning with ratio 0.1.
Local inference can take several minutes on the Mac. A failed run can leave
partial progress; preview before restarting. On success,
`experiment_b_ingestion.json` records counts, text/metadata equality, sparse
vector checks, and before/after original-index fingerprints.

The existing passage boundaries are retained for comparison. Sparse tokenization
can truncate long inputs; no re-chunking or truncation count measurement is
included. This limits interpretation of later retrieval metrics. Corpus
construction is a separate step from the sparse/hybrid evaluation.

### Full sparse corpus verified

The local v2-distill ingest run completed: **967 sparse-encoded passages**
(one existing sample plus 966 new passages). Every ID, original text, and
metadata field matched the source; every sparse vector contained finite
positive term weights. Term counts ranged from 15 to 300, averaging about
160.45 per passage after pruning. The original index fingerprint was unchanged
and the Experiment A dense index remained at 967 passages. No paid API calls
or PostgreSQL access occurred. See `experiment_b_ingestion.json`.

Sparse retrieval and sparse-plus-keyword evaluation on the 30 questions are
not run yet. Possible tokenizer truncation remains unmeasured and must be
reported alongside later scores. This experiment uses the explicitly approved
v2-distill substitute, not asym-v1.

## Completed Experiments A and B comparison

See [experiments_ab_results.md](experiments_ab_results.md) for all original,
embed-at-ingest dense, and approved-substitute sparse methods side by side,
with exact-style/paraphrased/overall splits. Raw sparse rankings and scores
are in `experiment_b_eval.json`; Experiment A details are in
`experiment_a_eval.json`. Original baseline result files remain unchanged.

| New method | Exact Recall@5 / MRR@20 | Paraphrased Recall@5 / MRR@20 | Overall Recall@5 / MRR@20 |
|---|---:|---:|---:|
| Sparse v2-distill | 85% / 0.6010 | 70% / 0.4750 | 80% / 0.5590 |
| Keyword+sparse 0.5/0.5 | 90% / 0.6750 | 70% / 0.4976 | 83.33% / 0.6159 |

The fixed 50/50 keyword+sparse hybrid uses a NEW lab search pipeline with
min_max normalization and arithmetic_mean combination. It does not replace
any dense pipeline. Clause order and weights are keyword then sparse. Both
methods request 20 results; hybrid pagination_depth is 20 per clause on one
shard. No two-phase sparse search pipeline, BGE reranking, or answer generation
is used. The hybrid weight was selected before evaluation, not optimized
through a sweep on these labels.

```bash
.venv/bin/python eval_sparse.py
```

This runs local model inference, creates/updates only the lab-prefixed sparse
search pipeline, and saves new reports inside this folder. It makes no paid
API calls and performs no PostgreSQL access. The deployed local model and
complete sparse index must already exist. The evaluator refuses comparison
against baseline reports whose question dataset fingerprint differs. It checks
all mapped source text/page/filename information and rejects timed-out or
partial-shard search responses.

On this development set, sparse+keyword tied the original best overall
Recall@5 at 25/30, improved paraphrase Recall@5 to 7/10, and achieved the
highest overall MRR@20 among the tested methods. This does not establish
out-of-sample superiority: alternate valid chunks remain incompletely labeled,
questions share evidence, and sparse model/tokenizer/pruning differences are
not isolated experimentally. Potential tokenizer truncation was not quantified.

**Actual sparse model:** v2-distill 1.0.0, explicitly approved as a substitute.
No asym-v1 deployment or benchmark is claimed. Local sparse registration,
ingestion, and evaluation incurred no OpenAI charges; Experiment A document
re-embedding did. All changes remain confined to `opensearch-lab/` and its
isolated OpenSearch runtime. Neither the main app nor the eight-week plan changed.

## Experiment C: dense CPU feasibility benchmark

The requested `opensearch-project/opensearch-neural-embed-v1` is a roughly
598M-parameter dense model with 2,048-dimensional normalized outputs. It was
not in the checked pretrained ML Commons catalog, and its Hugging Face
repository did not provide a ready-made TorchScript/ONNX ML Commons package.
The approved next step is therefore a native macOS CPU benchmark outside
OpenSearch, using an entirely separate lab Python environment.

`dense_cpu.py` follows the model card: unprompted documents, the published
query instruction, masked mean pooling, the published 1024-to-2048 projection,
and L2 normalization. It pins model revision
`6bf3d28a4d19a62ef1a396c31ae9b13eccd798ba`, uses float32 and four CPU threads,
and refuses to silently truncate inputs over 8,192 model tokens. Model code is
not loaded with trust_remote_code. All Hugging Face/Torch caches stay under
this lab's ignored `.cache/` directory.

```bash
python3.13 -m venv .venv-cpu
mkdir -p tmp/pip
TMPDIR="$PWD/tmp/pip" .venv-cpu/bin/python -m pip install --no-cache-dir -r requirements-dense-cpu.txt
TMPDIR="$PWD/tmp/pip" HF_HUB_DISABLE_PROGRESS_BARS=1 .venv-cpu/bin/python benchmark_dense_cpu.py
```

**Download warning:** about 2.4 GB of model weights plus Python packages
(the CPU environment was roughly 1 GB after installation). The local model
uses no paid API, but consumes memory, CPU, and disk. It is too large to
comfortably add to the currently configured Docker memory alongside the
sparse model. The benchmark temporarily stops only lab Dashboards and unloads
only the lab's sparse model; it does not delete any index or stop campus-db.
Those lab services should be restored after the benchmark process exits.

The benchmark reads five existing passages of differing lengths and one query.
It does not create an index or ingest the full corpus. On success it saves
`experiment_c_benchmark.json` with measured times and process peak RSS.
Sample vectors are cached in ignored `.cache/experiment_c_benchmark_vectors.json`.
The 967-passage estimate extrapolates five nonrandom samples and is not a
measured full-corpus runtime or a guarantee under changing memory pressure.

The optional asym-v1 custom ML Commons path was skipped because a complete
ready-to-register document/query package was not available in the checked
repository. Its query-only ONNX artifact is not sufficient to deploy both
encoders through the requested ingestion/query workflow without custom work.

Model reference: https://huggingface.co/opensearch-project/opensearch-neural-embed-v1
Custom deployment requirements: https://docs.opensearch.org/latest/ml-commons-plugin/custom-local-models/

### Experiment C benchmark outcome

The CPU test passed for all five documents and a prompted query. Outputs were
finite, normalized, and 2,048-dimensional. Average passage time was **10.27 s**,
which extrapolates to **2.76 hours** for 967 passages before indexing/load
overhead. Five-sample min/max scenarios are 2.57–2.91 hours, not a confidence
interval. See `experiment_c_benchmark.md` and `.json`.

The pinned model and dependencies were downloaded only into the lab environment
and cache. `requirements-dense-cpu.lock.txt` records the installed versions.
No new index or full embedding job was created; no paid APIs were called.
The sparse model and lab Dashboards are restored after the benchmark.
The next step, if approved, is a resumable multi-hour document embedding job
followed by the requested new-index retrieval evaluation.

### Experiment C resumable full run

The user approved starting the full CPU embedding job after the small benchmark.
`ingest_dense_cpu.py` creates only `campus-lab-neural-embed-v1`, with a new
2,048-dimensional cosine HNSW field. It preserves original IDs/text/metadata,
uses the pinned CPU model, reuses the five valid benchmark embeddings, and
persists each new document vector under ignored `.cache/experiment_c_documents/`.
Already indexed valid passages are skipped. Inputs over 8,192 model tokens
are rejected, rather than silently truncated. The original index is read only.

```bash
.venv-cpu/bin/python ingest_dense_cpu.py          # preview
.venv/bin/python status_dense_cpu.py              # read local progress
# Detailed progress; Ctrl+C stops only this log viewer:
tail -f .cache/experiment_c_run.log
```

`run_dense_cpu_job.py` supervises the worker using `.venv-cpu`, temporarily
unloads the lab's sparse model and stops lab Dashboards, then requests sparse
model redeployment and restarts Dashboards after the worker exits. It does not
stop PostgreSQL. The first full run was launched as a durable background
process, with its PID in `.cache/experiment_c_job_pid.json` and output in
`.cache/experiment_c_run.log`. Do not start a second worker while it is active.
The computer must remain awake; sleeping/shutting down interrupts useful
progress. Cache/indexed progress permits resumption after interruption.

Only a successful final verification writes `experiment_c_ingestion.json`.
Before treating the run as complete, check `status_dense_cpu.py`, the worker
exit/restoration report, and that ingestion report. A partial index is not
ready for evaluation. The final checks compare IDs, text, metadata, normalized
vectors, and the original index snapshot before/after. No paid APIs are called.
No Experiment C retrieval evaluation has been run yet.

### Current Experiment C status: blocked before index creation

The initial full-run attempt stopped with HTTP 403 because OpenSearch
blocked new indexes under disk pressure (host free space about 5 GiB, below
the lab high watermark of 6 GB). No Experiment C index was created and no
new document vectors were computed. Five benchmark vectors remain cached.
The supervisor exited and restored the sparse deployment and Dashboards;
there is no active full-corpus job. Lab temporary files are negligible, while
the downloaded model and environment are needed to continue. Disk protection
was not weakened. Free sufficient host space manually before relaunching;
roughly 10 GB free provides room above the 8 GB low watermark.
All three existing indexes still contain 967 passages each.

### Experiment C resumed after disk cleanup

After the user freed host space, OpenSearch reported about 14.6 GiB available.
The stale create-index block was cleared only after verifying this headroom;
disk watermarks/protection were not lowered or disabled. The resumable worker
was restarted and successfully created `campus-lab-neural-embed-v1` and began
indexing locally generated 2,048-dimensional vectors. The earlier blocked
status is historical; consult `status_dense_cpu.py` for current progress.
This is a background multi-hour job, not a completed ingestion/evaluation.
Dashboards and the sparse model are temporarily paused during this run and
are restored/requested for redeployment when the supervisor exits.

### Experiment C evaluation workflow

The completed C index is evaluated with the same 30 questions and labels,
against the saved original native dense 0.7/0.3 baseline and saved
keyword+sparse v2-distill 0.5/0.5 baseline. New methods are dense vector alone
and native keyword+C-vector hybrids at 0.5/0.5 and 0.7/0.3.

```bash
.venv/bin/python run_c_evaluation.py
```

The supervisor temporarily unloads the lab sparse model and stops lab
Dashboards to make room for CPU query encoding, then restores previously
running services before scoring. It runs `prepare_dense_cpu_queries.py` in
`.venv-cpu`, reusing the benchmark query and any completed local query cache.
Each new query uses the published instruction prefix, the same pinned model,
and 2,048-dimensional normalized outputs. Progress is cached atomically under
ignored `.cache/experiment_c_queries.json`. There are no paid API calls.

Once the query cache is complete, evaluation can be repeated without loading
the CPU model or pausing services:

```bash
.venv/bin/python eval_dense_cpu.py
```

The evaluator checks the dataset fingerprint, query model/revision/prompt,
normalized vectors, index dimension/count, source labels, and native pipeline
configuration. It rejects incomplete shard or timed-out responses. It uses
read-only requests against the new index and explicitly named existing lab
search pipelines; it does not alter any index or its default pipeline.

On success it writes `experiment_c_eval.json` with per-question rankings,
settings, and group metrics, and `experiment_c_results.md` with a five-method
comparison against the two requested saved baselines. Query-encoding timing
and cache reuse are recorded in `experiment_c_query_preparation.json`.
The optional asym-v1 custom experiment remains skipped; the sparse comparator
is explicitly the approved v2-distill substitute, not asym-v1.

### Experiment C evaluation completed

All 30 queries were prepared locally (29 newly encoded, one benchmark query
reused) and all three requested methods were evaluated. No paid API calls
occurred. The lab sparse model and Dashboards were restored after CPU query
encoding. See [experiment_c_results.md](experiment_c_results.md) for the full
comparison with the two requested saved baselines, and
`experiment_c_eval.json` for raw rankings and settings.

Each cell is **Recall@5 / MRR@20**. Dense hybrid weights are keyword/vector.

| Method | Exact-style (20) | Paraphrased (10) | Overall (30) |
|---|---:|---:|---:|
| Original OpenAI native dense 0.7/0.3 | 100% / 0.6283 | 50% / 0.2519 | 83.33% / 0.5029 |
| Keyword+sparse v2-distill 0.5/0.5 | 90% / 0.6750 | 70% / 0.4976 | 83.33% / 0.6159 |
| C: neural-embed-v1 vector | 75% / 0.4408 | 70% / 0.4334 | 73.33% / 0.4383 |
| C: native 0.5/0.5 | 100% / 0.5667 | 60% / 0.4643 | 86.67% / 0.5325 |
| C: native 0.7/0.3 | 95% / 0.6521 | 60% / 0.4250 | 83.33% / 0.5764 |

C's 50/50 hybrid achieved the highest overall top-five designated-evidence
hit rate of these methods (26/30), but keyword+sparse retained the higher
overall MRR@20. The larger dense model did not dominate all metrics or groups.
Its full document run took **200.6 minutes** on this laptop, with 962 newly
computed vectors and five benchmark vectors reused. The benchmark estimate
was about 2.8 hours; the actual full ingestion took about 3 hours 21 minutes.
Both timings are observations under changing local conditions, not controlled
performance benchmarks. Local inference has no API fees but consumes resources.

No causal or general superiority claim follows from a one-question aggregate
Recall@5 gain on this small, reused development set. Alternate valid evidence
is incompletely labeled; questions share chunks; the paraphrase group covers
only ten of the twenty originals. The baselines are saved earlier runs. Native
fusion, model/tokenizer choice, different dimensionality, and HNSW construction
are not isolated effects. No generated-answer accuracy was measured.
Optional asym-v1 custom integration was skipped as not simple; no asym-v1 result
is claimed. All existing indexes and the main app are preserved, and no commit
or push has been performed for these experiments.
