# Monitoring and Observability

[Back to the project](../README.md)

## Overview

The Campus Knowledge Assistant uses Langfuse to monitor the
performance of its retrieval-augmented generation (RAG) pipeline.

Tracing helps identify slow operations, investigate failures,
and measure the performance of individual pipeline stages.

## Configuration

The application uses the Langfuse Python SDK version 5.3.0.

The following environment variables are required for monitoring:

```env
LANGFUSE_SECRET_KEY=your_secret_key
LANGFUSE_PUBLIC_KEY=your_public_key
LANGFUSE_BASE_URL=https://us.cloud.langfuse.com
```

Credentials are stored locally in `.env` and excluded from
version control.

## Trace structure

Tracing is implemented in `app/ask.py`.

```text
ask-question
├── hybrid-search
├── rerank
├── policy-history
└── generate-answer
```

| Span | Purpose |
|---|---|
| ask-question | Total RAG pipeline execution time |
| hybrid-search | Semantic search, keyword search and RRF |
| rerank | Local BGE cross-encoder reranking |
| policy-history | Historical policy retrieval |
| generate-answer | LLM generation and citation validation |

Requests that return early may contain fewer spans.

The current implementation does not explicitly record raw student
questions, generated answers, retrieved passages or authentication
tokens as span inputs or outputs.

## Initial performance observations

Three requests were observed during local development.

| Operation | Request 1 | Request 2 | Request 3 |
|---|---:|---:|---:|
| Hybrid search | 1.56s | Missing | 1.62s |
| Reranking | 79s | 44.42s | 94s |
| Policy history | 0.01s | 0.00s | 0.00s |
| Answer generation | 2.78s | 2.74s | 3.25s |
| Total pipeline latency | 83s | 49.15s | 99s |

Durations are taken from the Langfuse dashboard and may be rounded.

### Summary

- Observed requests: 3
- Mean pipeline latency: approximately 77.05 seconds
- Median pipeline latency: approximately 83 seconds
- Complete traces: 2 out of 3
- Reranking accounted for over 90% of each observed request.

## Performance bottleneck

Local CPU-based reranking was the largest contributor to latency
in all three observed requests.

The application uses `BAAI/bge-reranker-v2-m3` to rerank up to
20 hybrid search candidates before selecting up to five passages.

Further profiling is required to distinguish model loading,
tokenization and inference costs.

## Trace export failure

One backend session reported the following error:

```text
Failed to export spans batch due to timeout, max retries or shutdown.
```

One observed trace was missing its hybrid-search span.

The application still returned a successful HTTP response.
A subsequent request produced all four expected child spans.

The exact cause of the missing span has not been confirmed.

## Limitations

- Only three requests have been observed.
- These results are preliminary and do not establish production performance.
- Pipeline latency excludes some HTTP and frontend processing.
- Cold-start and warm-start measurements have not been isolated.
- Token usage and cost tracking are not yet implemented.
- Trace delivery reliability requires further investigation.

## Next steps

- Track embedding and generation token usage.
- Measure cost per question.
- Monitor unsupported questions and low relevance scores.
- Collect additional latency measurements.
- Investigate reranking performance improvements.
- Configure automated regression tests using GitHub Actions.