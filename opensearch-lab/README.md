# OpenSearch retrieval experiment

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
