# From question to citation

[Back to the project](../README.md)

## Search

Both routes require a bearer token. In the [local API docs](http://127.0.0.1:8000/docs), sign in and use **Authorize** with the access token. Both routes can incur OpenAI charges.

Try this body with `POST /search` to inspect the passages and their individual ranks.

```json
{"question": "What is the prerequisite for CSCI 161?", "limit": 5}
```

- [Keyword search](../app/keyword_search.py) uses PostgreSQL full-text search with a generated search vector, a GIN index and `ts_rank`.
- [Semantic search](../app/search.py) embeds the question using OpenAI's `text-embedding-3-small`. It compares 1,536-dimensional vectors by cosine distance. The schema includes a pgvector HNSW index.
- [Hybrid search](../app/hybrid_search.py) uses reciprocal rank fusion. Each list contributes `1 / (60 + rank)` to a passage's score. A passage can earn points from both lists.

## Answers and policy history

Try the same question with `POST /ask`, omitting the search limit.

```json
{"question": "What is the prerequisite for CSCI 161?"}
```

The [answer pipeline](../app/ask.py) requests up to 20 candidates and reranks them locally with `BAAI/bge-reranker-v2-m3`. It keeps up to five. No results or a top score below 0.01 trigger the unknown-answer response before generation. The cutoff is a project setting, not a calibrated probability.

Documents with the same `policy_key` are editions of one policy. PostgreSQL derives the starting year from the year field. Search selects the newest edition visible to the user. Documents without a key are independent. [Policy history](../app/policy_versions.py) can add one older accessible passage per group. The prompt asks the model to explain conflicting rules and cite both editions. One passage cannot cover every historical difference.

## Verification limits

[Source preparation](../app/answer_prompt.py) assigns IDs to passages. [Answer validation](../app/answer.py) checks that inline IDs match the listed sources and resolve to known passages. These checks cannot establish that every claim follows from the evidence.

The [chat page](../frontend/app/chat/page.tsx) groups source cards by document ID and page. Inline references can still repeat. PDF viewers vary in their support for direct page links. For the example above, check the CSCI 161 entry on catalog page 199.
