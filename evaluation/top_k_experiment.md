# Top-K Retrieval Experiment

## Objective

Investigate how reducing the number of reranked passages
supplied to the language model affects retrieval quality,
answer quality and refusal behavior.

## Hypothesis

Reducing the selected passage count from five to three may
improve context precision by removing less relevant passages.
However, it may also exclude useful supporting evidence.

## Experiment configuration

| Component | Baseline | Experiment |
|---|---|---|
| Evaluation questions | 50 | 50 |
| Candidate limit | 20 | 20 |
| Selected passage limit | 5 | 3 |
| Minimum relevance score | 0.01 | 0.01 |
| Embedding model | text-embedding-3-small | text-embedding-3-small |
| Answer model | GPT-4.1 mini | GPT-4.1 mini |
| Reranker | BGE reranker v2 m3 | BGE reranker v2 m3 |
| Evaluation framework | Ragas 0.4.4 | Ragas 0.4.4 |

Both experiments used metadata-aware evaluation.
Historical policy passages could be added after reranking.

## Custom evaluation metrics

All 50 questions were included in the evaluation.

| Metric | Top 5 | Top 3 | Change (pp) |
|---|---:|---:|---:|
| Execution completion | 92.00% | 94.00% | +2.00 |
| Expected citation match | 94.29% | 94.29% | 0.00 |
| Strict correct refusal | 60.00% | 66.67% | +6.67 |
| Generation failure | 8.00% | 6.00% | -2.00 |

## Ragas evaluation results

Each experiment produced 34 eligible responses.

Q27 failed during the baseline and Q07 failed during
the top-3 experiment. The comparison below uses the
33 questions successfully scored in both experiments.

| Metric | Top 5 | Top 3 | Change (pp) |
|---|---:|---:|---:|
| Context precision | 81.33% | 88.13% | +6.80 |
| Context recall | 100.00% | 100.00% | 0.00 |
| Faithfulness | 96.11% | 94.87% | -1.24 |
| Answer relevancy | 84.70% | 81.83% | -2.88 |

Changes are calculated using unrounded scores.
The abbreviation pp represents percentage points.

## Findings

Reducing the selected passage count improved measured
context precision by 6.80 percentage points while
maintaining context recall across the matched questions.

However, faithfulness decreased by 1.24 percentage points
and answer relevancy decreased by 2.88 percentage points.

The top-3 experiment also produced fewer generation
failures and a higher strict correct refusal rate.

Expected citation matching remained unchanged.

## Engineering decision

Retain the default selected passage count of five.

The university knowledge assistant prioritizes supported,
relevant answers. The top-5 configuration achieved higher
measured faithfulness and answer relevancy.

The top-3 configuration remains a candidate for further
experimentation, particularly where reducing context
size is important.

## Limitations

- The evaluation dataset contains only 50 questions.
- Ragas comparison covers 33 matched responses.
- Each configuration was evaluated once.
- LLM generation and evaluation may vary between runs.
- Statistical significance was not established.
- Token usage and latency were not measured.
- Citation matching does not guarantee factual correctness.
- Excluding failed responses from Ragas scoring may
  introduce selection bias.

## Future improvements

- Repeat experiments across multiple runs.
- Expand the evaluation dataset.
- Improve refusal behavior for unsupported questions.
- Investigate citation validation failures.
- Measure token consumption, latency and cost.
- Experiment with different relevance thresholds.