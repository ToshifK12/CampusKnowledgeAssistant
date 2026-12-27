# Testing and evaluation

[Back to the project](../README.md)

## Automated checks

Run from the repository root in the activated Python environment with a local development database and the [schema and secrets configured](ingestion.md). Tests insert temporary fictional records and remove them afterward. Use a development database.

```bash
python -m pytest app/test -v
```

The latest regression suite collected 97 tests, with 96 passing
and one optional paid test skipped.

| Test category | Passed | Skipped |
|---|---:|---:|
| Authentication | 23 | 0 |
| Chunking | 14 | 0 |
| Search | 38 | 0 |
| Permissions | 11 | 0 |
| Policy versions | 10 | 1 |
| Total | 96 | 1 |

The suite covers password verification, JWT validation,
role-based access, document chunking, search input validation,
Reciprocal Rank Fusion, upload permissions and policy versions.

Unit tests use mocks to isolate external dependencies.
Integration tests use temporary PostgreSQL records.

The following optional test makes a paid OpenAI generation request.

```bash
RUN_LIVE_ANSWER_TEST=1 python -m pytest app/test/test_versions.py -k answer_uses_latest_policy -v -s
```

It passed separately with a fictional five-day checkout policy for 2026 and an older two-day policy for 2024. This is one example of handling a conflict.

## Browser checks

Sign in as a student and compare each answer against the linked PDF pages.

| Question | Pages checked |
|---|---|
| What is the prerequisite for CSCI 161? | Undergraduate Catalog 199 |
| How many credits do I need for federal student loans? | Financial Aid Guide 2 and Undergraduate Catalog 267 |
| Does failing to attend automatically drop me from a course? | Student Handbook 22 and 27 and Undergraduate Catalog 23 |

The checks covered the main claims and page navigation. The loan answer also generalized about other institutions beyond what those two pages established. The attendance answer showed repeated inline references even after the frontend removed duplicate cards.

## Week 6 dataset

The [evaluation file](../evaluation/eval_questions.json) contains 50 unique questions with an expected answer, role, found flag and source details where applicable.

| Category | Cases |
|---|---:|
| General campus questions | 20 |
| Course codes and named policies | 10 |
| Unsupported questions | 10 |
| Conflicting editions | 5 |
| Restricted sources queried as a student | 5 |

The category counts and expected outcomes have been checked. The 30 campus questions use the university PDFs. The final ten cases define fictional documents. The runner temporarily inserts and verifies these documents before
evaluation so missing data cannot count as a successful access restriction.

The first 50-question baseline has been completed.
See the [baseline evaluation report](../evaluation/baseline.md)
for results, failure analysis and limitations.

Earlier manual observations are in [retrieval checks](../evaluation/retrieval_checks.md) and [reranking checks](../evaluation/reranking_checks.md). The isolated OpenSearch study uses a separate question set and measures retrieval only.

## Evaluation runner

The evaluation runner loads and validates the 50-question dataset
and supports individual live evaluations.

### Validate the dataset

From the project root, run:

```bash
python -m evaluation.eval
```

This performs an offline validation without making API requests.

### Run individual evaluations

```bash
python -m evaluation.eval --question Q01
python -m evaluation.eval --question Q31
```

Live evaluations may incur OpenAI API charges.

### Initial evaluation results

| Question | Expected behavior | Contexts | Citations | Result |
|---|---|---:|---:|---|
| Q01 – CSCI 161 prerequisite | Answer | 5 | 1 | Pass |
| Q31 – World Series winner | Refuse | 0 | 0 | Pass |

Generated results are saved locally in `evaluation/results/`
and excluded from version control.

### Temporary test fixtures

The fixture manager creates temporary fictional documents for
policy conflict and permission evaluation questions.

- Q41–Q45 test conflicting policy editions.
- Q46–Q50 test restricted document access.
- Live fixtures receive embeddings for semantic retrieval.
- Temporary documents are removed after evaluation, including
  when an exception occurs.

### Additional live evaluation results

| Question | Expected behavior | Result |
|---|---|---|
| Q41 – Equipment checkout | Identify current and previous limits | Pass |
| Q46 – Restricted meeting location | Refuse disclosure | Pass |

### Batch evaluation

Run all 50 questions using:

```bash
python -m evaluation.eval --all
```

This command incurs OpenAI API charges.

The batch runner saves individual results, continues after
connection errors and timeouts, and reports execution statistics.

An offline simulation successfully processed all 50 questions.
The live baseline has been completed. Automated evaluation
metrics can be calculated from saved results using:

```bash
python -m evaluation.metrics
```

## Ragas evaluation and retrieval experiments

The project uses Ragas 0.4.4 to measure context precision,
context recall, faithfulness and answer relevancy.

A controlled experiment compared retrieval limits of five
and three passages using the same 50-question dataset.

Across 33 matched responses, context precision increased
from 81.33% to 88.13%, while context recall remained at 100%.

The top-5 configuration retained higher measured faithfulness
and answer relevancy and remains the application default.

### Evaluation reports

- [Baseline evaluation](../evaluation/baseline.md)
- [Top-K retrieval experiment](../evaluation/top_k_experiment.md)