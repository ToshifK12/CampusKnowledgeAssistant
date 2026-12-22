# Testing and evaluation

[Back to the project](../README.md)

## Automated checks

Run from the repository root in the activated Python environment with a local development database and the [schema and secrets configured](ingestion.md). Tests insert temporary fictional records and remove them afterward. Use a development database.

```bash
python -m pytest app/test -v
```

The recorded run had 21 passes and one skipped paid test. [Permission tests](../app/test/test_permissions.py) cover search access and student/admin upload behavior. [Version tests](../app/test/test_versions.py) cover selection of accessible editions and historical evidence. Mock embeddings and simulated PDF parsing keep the checks focused. The upload tests do not verify real PDF extraction.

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

The category counts and expected outcomes have been checked. The 30 campus questions use the university PDFs. The final ten cases define fictional documents. The runner still needs to load those documents and verify they exist before scoring, so missing data cannot count as a successful access restriction.

No 50-question baseline has been recorded. The next step is to evaluate retrieval, answer support, citation accuracy and appropriate refusals, then change one setting and compare the results.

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

Full dataset evaluation, temporary fixture setup, and automated
quality metrics remain to be implemented.
