# RAG Evaluation Baseline

## Objective

Establish a baseline for the Campus Knowledge Assistant before
changing retrieval or answer generation settings.

## Evaluation configuration

| Component | Configuration |
|---|---|
| Dataset | 50 questions |
| Embedding model | text-embedding-3-small |
| Embedding dimensions | 1536 |
| Answer model | GPT-4.1 mini |
| Retrieval | Hybrid keyword and semantic search |
| Fusion | Reciprocal Rank Fusion (RRF) |
| Reranker | BAAI/bge-reranker-v2-m3 |
| Candidate limit | 20 |
| Reranked passage limit | 5 |
| Minimum relevance score | 0.01 |

Historical policy passages may be added after reranking.

## Dataset distribution

| Category | Questions |
|---|---:|
| General university questions | 20 |
| Course codes and named policies | 10 |
| Unsupported questions | 10 |
| Conflicting policy versions | 5 |
| Permission restrictions | 5 |
| Total | 50 |

## Baseline results

| Metric | Calculation | Score |
|---|---|---:|
| Execution completion | 46/50 | 92.00% |
| Expected citation match | 33/35 | 94.29% |
| Strict correct refusal | 9/15 | 60.00% |
| Generation failure | 4/50 | 8.00% |

## Metric definitions

- Execution completion measures questions that produced a saved
  response without an execution failure.
- Expected citation match measures answerable questions containing
  all expected document titles and page numbers.
- Strict correct refusal requires a false found flag, an exact
  "I don't know." response, and no citations.
- Generation failure measures questions that raised an
  AnswerGenerationError.

Failures remain in the relevant metric denominators.

## Failure analysis

### Missing expected evidence

Q26 recommended the correct office, but the expected Financial Aid
Guide passage on page 2 was missing from the retrieved context.

### Generation failures

Q27, Q33, Q35, and Q36 encountered answer generation errors.

Q27 failed because inline citations did not match the listed source
IDs. The remaining failure records store the exception type without
the detailed cause.

### Incorrect refusal behavior

Q34, Q37, and Q40 returned related information despite lacking
direct evidence for the requested personal or real-time information.

## Methodology

Each question was evaluated individually through the RAG pipeline.
Temporary fictional documents were inserted for policy conflict
and permission tests.

The initial batch stopped at Q27. Its failure was recorded, and
the remaining questions were processed using resume functionality.

Previously completed questions were preserved without retrying
failed questions during the baseline.

## Limitations

- Citation matching does not establish factual correctness.
- Execution completion does not measure answer accuracy.
- The evaluation uses a relatively small dataset.
- Generated answers may vary between runs.

## Ragas evaluation

Ragas version 0.4.4 was used to evaluate 34 completed,
answerable questions using their saved responses and contexts.

The evaluator used GPT-4.1 mini and text-embedding-3-small.

| Metric | Baseline |
|---|---:|
| Context precision | 0.7685 |
| Context recall | 0.9706 |
| Faithfulness | 0.6763 |
| Answer relevancy | 0.8461 |

### Observations

- Context recall was the strongest metric.
- Faithfulness requires further investigation.
- All five fictional policy conflict questions received
  zero context precision.
- The evaluation supplied passage text without separate
  document metadata, which may affect policy version scoring.
- Unsupported questions and execution failures were excluded
  from Ragas averages and measured separately.

LLM-based evaluation scores may vary between runs and should
be interpreted alongside manual evidence verification.

## Next experiment

Change one retrieval setting and repeat the evaluation using the
same dataset. Compare the resulting metrics against this baseline.