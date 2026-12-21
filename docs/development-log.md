# Development log through Week 6, Day 1

This archive preserves the original project notes, including the Week 6 dataset update.
Earlier counts, commands and feature status reflect individual milestones. The corrected
corpus has 967 passages. Authentication, cited answers and browser chat are implemented.
Use the [current README](../README.md) for setup.

---

# Campus Knowledge Assistant

A project to help Minot State students find answers about course prerequisites, academic policies, and course planning.

Planned answers will use university documents and include citations pointing to the source document and page.

## Current progress

The local FastAPI backend supports authenticated hybrid search and
answers with document/page citations.

Three university documents are stored as 967 passages in PostgreSQL,
with 1,536-dimensional embeddings.

Implemented:
- Argon2 password hashing, signup, and 30-minute JWT login.
- SQL permission filtering for student, professor, and admin roles.
- Admin-only PDF uploads; embeddings are generated separately.
- Newest-accessible policy selection and historical comparison evidence.

Verification: 21 local tests pass. One paid answer test is skipped by
default and passed separately on a fictional policy-version example.

## Local setup

You need Python 3 installed. Open a terminal in the project folder.

Create a virtual environment:

```bash
python3 -m venv .venv
```

Activate it on macOS or Linux:

```bash
source .venv/bin/activate
```

Install the required packages:

```bash
python -m pip install -r requirements.txt
```

Start the development server:

```bash
python -m uvicorn app.main:app --reload
```

## Try the API

- Welcome endpoint: http://127.0.0.1:8000/
- Interactive API documentation: http://127.0.0.1:8000/docs

Press Ctrl+C in the terminal to stop the server.

## Local database

The project uses Postgres 17 with pgvector.

- Container: `campus-db`
- Image: `pgvector/pgvector:pg17`
- Persistent volume: `campus-pgdata`
- Local address: `127.0.0.1:5432`
- Database: `campus_knowledge`
- Database user: `campus_user`

Database settings are stored in a local `.env` file containing:
`POSTGRES_DB`, `POSTGRES_USER`, and `POSTGRES_PASSWORD`.
This file must not be committed.

### Daily use

Open Docker Desktop and wait for its engine to start.

Start the existing database container:

```bash
docker start campus-db
```

Open the database command-line client:

```bash
docker exec -it campus-db psql -U campus_user -d campus_knowledge
```

Exit the client with `\q`. This leaves the database running.

Stop the database container when needed:

```bash
docker stop campus-db
```

The named volume preserves database files when the container is
removed, provided the volume itself is retained.

### Verified

- The database accepts connections.
- The `vector` extension is enabled.
- Python connects through Psycopg and successfully runs `SELECT 1;`.

## PDF extraction checks

The Docling parser returns text paired with PDF page numbers.

- Financial Aid Guide: 8 page records; pages 1, 2, and 4 checked.
- Student Handbook: 62 page records; page 4 checked.
- Undergraduate Catalog: 327 page records; CSCI 160 and CSCI 161
  entries on page 199 checked.

Known limitation: catalog page 84 has table extraction errors.
The total credit value is separated from its label, and some credit
values are missing in the default output. Disabling cell matching or
table reconstruction did not fully resolve this.

Page counts and successful conversion do not prove complete extraction.
Page 84 requires further handling before supporting answers from its tables.

## Text chunking

Extracted pages are split independently into chunks of up to 500
tokens, with a target overlap of 50 tokens between neighboring chunks.
Token counting uses tiktoken for text-embedding-3-small.

Each chunk retains its PDF page number. Chunks do not cross pages.

Checks completed:
- Short text produces one chunk.
- A small example preserves overlap.
- Separate pages retain their page numbers.
- The Financial Aid Guide produces 13 chunks from 8 pages.
- Its largest chunk measures 500 tokens.
- Page 3's neighboring chunks share the expected 50-token overlap.

Fixed token boundaries can split sentences. Chunking does not repair
PDF extraction errors, including the catalog page 84 table limitation.

## Document ingestion

With Docker Desktop and campus-db running, activate the virtual
environment and run:

    python ingest.py

The script reads data/document_inventory.md, processes the listed PDFs,
and stores document metadata and page-labeled chunks in Postgres.
Database credentials are read from the local, uncommitted .env file.

Repeat runs reuse documents by source URL and replace their chunks.
Each document's database replacement runs in one transaction.

Verified ingestion:
- Undergraduate Catalog: 787 chunks.
- Student Handbook: 169 chunks.
- Financial Aid Guide: 13 chunks.
- Total: 969 chunks.

Checks confirmed valid source links, positive page numbers, nonempty
text, and no catalog page 84 chunks. A stored CSCI 161 passage retained
its prerequisite and correct page-199 citation details.

Catalog page 84 is explicitly excluded because of known extraction
errors. Other extraction warnings remain; these checks do not establish
complete content accuracy.

## Embeddings

All 969 stored chunks have embeddings generated with
text-embedding-3-small, using 1,536 dimensions.

The embedding script selects only chunks whose embedding is NULL.

Preview pending work without API requests or database updates:

    python embed_chunks.py --limit 1

Generate and save embeddings for up to N pending chunks:

    python embed_chunks.py --limit N --write

Write mode sends passage text to OpenAI and incurs API charges.
Each successful save is committed separately, allowing interrupted
runs to resume by skipping completed chunks. Run one copy at a time.

Verification: 969 embedded chunks, 0 pending, and all vectors have
1,536 dimensions.

Important: ingest.py currently replaces document chunks, discarding
their existing embeddings. Re-ingestion therefore requires embedding
the replacement chunks again.

Semantic search has not been implemented yet.

## Semantic search

semantic_search(question, limit=20) embeds a question using
text-embedding-3-small and retrieves nearby passage vectors from
Postgres using cosine distance. Lower distances rank first.

Results include chunk ID, document ID, title, PDF page, source URL,
passage text, and distance.

An HNSW index supports cosine-distance search. Its definition is
verified; actual index use by the query planner has not been checked.

Manual check:
- "How do I drop a class?" returned 20 results.
- The relevant Dropping Courses passage from catalog page 22 ranked second.
- Distances were sorted and citation fields were present.

Search retrieves passages; it does not generate a final answer.
Each search makes a paid API request to embed the question.
Relevance is not guaranteed by vector distance alone.

## Keyword search

keyword_search(query, limit=20) uses PostgreSQL full-text search.

A stored generated search_vector column processes each passage with
the simple configuration and updates automatically when its text changes.
A GIN index supports term matching.

Queries use plainto_tsquery and results are ranked by ts_rank,
highest score first. All query terms must match, but they do not
need to be adjacent. This is not exact phrase matching.

Results include passage text, source title, URL, PDF page, IDs,
and a text-match score. No OpenAI API request is needed.

Manual checks:
- CSCI 160 returned 20 results.
- Its course description appeared at rank 5 on catalog page 199.
- Scores were descending and citation fields were present.
- CSCI 999999 returned an empty list.

The GIN index definition is verified; query-plan usage has not
been checked. Ranking does not guarantee answer quality.
Semantic and keyword results are not combined yet.

## Hybrid search

hybrid_search combines semantic and keyword rankings using
Reciprocal Rank Fusion (RRF), with a starting rank constant of 60.

Each search returns up to 20 candidates by default. RRF adds
1 / (60 + rank) for each list containing a chunk, merges by chunk ID,
and returns up to 20 unique passages with citation details and source ranks.
Higher RRF scores rank first.

Fusion checks passed for shared chunks, an empty search list,
and two empty lists.

Manual retrieval checks:
- CSCI 160: the course description remained at rank 5, catalog page 199.
- How do I drop a class?: the relevant catalog page 22 passage moved
  from semantic rank 2 to hybrid rank 3.
- The first hybrid result discussed related topics rather than directly
  explaining voluntary course dropping.

These checks do not establish an improvement over individual searches.
Keyword term matching can promote passages that do not match intent.
Broader evaluation and later reranking are still needed.

Calling hybrid_search makes one paid API request to embed the query
and reads Postgres. Fusion itself makes no API requests.
Answer generation is not implemented yet.

## Search API

POST /search accepts a JSON body containing:
- question: a nonblank string, maximum 2,000 characters.
- limit: a strict integer from 1 to 100, default 20.

It returns the question, result count, and ranked passages with
source titles, PDF pages, URLs, text, RRF scores, and source ranks.

Verified through /docs:
- A whitespace-only question returned HTTP 422.
- CSCI 160 with limit 5 returned HTTP 200 and five passages.
- All five results included source details and passage text.

Valid searches make a paid embedding request and read Postgres.
They do not modify stored data or generate a final answer.

Handlers are implemented for embedding-service and database errors,
but those failure paths have not been tested yet.
Authentication and role filtering are not implemented yet.

## Page-attribution correction

Docling merged some cross-page paragraphs during full-document
conversion. Page-filtered exports could include text from another page.
Character-span slicing was unsuitable because some recorded offsets
did not match the text length.

The parser now converts individual pages separately after obtaining
the page list. This is slower and does not fix table-extraction errors.

Verified handbook boundaries: PDF pages 14–15 and 27–28.
Only the handbook was refreshed in Postgres:
- Catalog: 787 chunks, unchanged.
- Handbook: 167 corrected chunks.
- Financial Aid Guide: 13 chunks, unchanged.
- Current total: 967 chunks, all embedded with 1,536 dimensions.

Catalog and Financial Aid Guide records still use the earlier extraction.
The ten-query evaluation remains a historical baseline from before
this correction; its rankings have not been re-evaluated.

## Answer prompt and citation preparation

app/answer_prompt.py contains source-only answer instructions and
helpers for preparing up to five selected passages.

prepare_sources assigns request-local labels such as S1 and builds
a lookup containing the supplied source metadata.

resolve_citations maps source IDs to that metadata, rejects unknown
IDs, and removes repeated citation IDs.

Checks passed:
- A sample passage received S1 and matching lookup details.
- Duplicate input chunks were rejected.
- Empty passages produced empty source content and lookup.
- Repeated citation IDs resolved to one citation.
- Unknown citation IDs were rejected.
- An empty citation list returned an empty list.
- Stored catalog chunk 467 resolved to its actual title, page 199,
  and source URL.

Recognized IDs do not prove that cited passages support the claims.
Answer-level validation and model answer generation are not implemented yet.

## Cited answers: Week 3 MVP

`POST /ask` accepts a question and returns `answer`, `citations`,
and `found`.

Start the local server:

```bash
python -m uvicorn app.main:app --reload
```

Open http://127.0.0.1:8000/docs and submit:

```json
{
  "question": "What is the prerequisite for CSCI 161?"
}
```

The pipeline retrieves up to 20 passages using hybrid search,
reranks them locally with BGE, and selects up to five passages.
If the best relevance score is below 0.01, it returns
"I don't know." without making an answer-generation request.
Otherwise, GPT-4.1 mini generates an answer from the selected sources.

Citation IDs are validated and resolved to stored document metadata.
Invalid generated citations produce an error.

### Manual checks completed

- CSCI 161 prerequisite: CSCI 160 with a C or higher, citing
  Undergraduate Catalog 2026–2027, PDF page 199.
- World Series question: "I don't know.", no citations, found=false.
- Whitespace-only question: rejected by request validation.
- Simulated timeout: handler returned 504.
- Simulated invalid generated answer: handler returned 502.
- Simulated database outage: handler returned 503.

The simulated failures tested handlers directly, not through HTTP.

### Known limitations

- The 0.01 relevance cutoff was selected from four examples and
  needs broader evaluation. Scores are not correctness probabilities.
- Valid citation IDs do not prove that every claim is supported.
- A Wi-Fi test initially overstated library-specific coverage.
  Prompt changes removed that claim in one repeat test; this does
  not establish a general fix.
- Different chunks from the same page can produce repeated citations.
- Local CPU reranking adds latency.
- Catalog page 84 remains excluded because of extraction errors.
- Page-boundary corrections were verified for the student handbook;
  other documents still need further checking.

## User accounts: database foundation

## Authentication, permissions, and policy versions

- Signup creates student accounts and stores Argon2 password hashes.
- Login returns a JWT valid for 30 minutes.
- `/auth/me`, `/search`, and `/ask` require a valid bearer token.
- Roles are loaded from Postgres on each authenticated request.
- Public signup cannot grant professor or admin access.

Access levels:
- Student: public and student.
- Professor: public, student, and professor.
- Admin: all four levels.

`POST /documents` requires admin access. It accepts a PDF and metadata,
limits files to 20 MiB at the application level, rejects duplicate source
URLs, and stores page-labeled chunks. Embeddings remain pending until
generated separately with the existing embedding script.

Documents sharing a `policy_key` are treated as editions of one policy.
Postgres derives `version_year` from the starting year. Retrieval selects
the newest accessible edition; ungrouped documents remain independent.
The answer pipeline can add one older accessible passage per policy group
for comparison and is instructed to cite both editions when rules differ.

### Configuration

The local `.env` needs `JWT_SECRET_KEY` in addition to the existing
database and OpenAI settings. Use a randomly generated secret of at least
32 bytes. Never commit `.env`, signing secrets, or access tokens.

For a fresh database, create both `sql/schema.sql` and `sql/users.sql`.
Existing databases require migration; do not rerun CREATE TABLE blindly.

### Tests

```bash
python -m pytest app/test -v
```

Verified: 21 passed, 1 skipped. Tests use temporary fictional records,
mock embeddings, and mock PDF extraction for upload checks.

The opt-in answer test makes one paid OpenAI request:

```bash
RUN_LIVE_ANSWER_TEST=1 python -m pytest app/test/test_versions.py -k answer_uses_latest_policy -v -s
```

It passed separately: the answer used the fictional 2026 five-day rule
and explained the conflicting 2024 two-day rule with both citations.

Limitations: this is one controlled answer example, not general accuracy
evidence. Historical comparison samples one passage per policy group.
Upload tests do not verify real PDF conversion. New uploads need embeddings
before vector retrieval can use them.

## Frontend: Week 5, Day 1

Created a Next.js 16.5.1 frontend in `frontend/` using TypeScript,
Tailwind CSS, ESLint, and the App Router.

The home page displays “Campus Knowledge Assistant.”
Login and backend integration are not implemented in the frontend yet.

Run locally:

```bash
cd frontend
npm install
npm run dev
```

Open http://localhost:3000.

Verified: the page loads, changes appear during development,
`npm run lint` passes, and `npm run build` succeeds.

## Frontend: Week 5, Day 2

Added `/login` with username/password inputs, loading feedback,
error messages, and successful account verification through `/auth/me`.

The browser stores the JWT in sessionStorage for the tab session.
Passwords are not written to browser storage. Stored tokens still expire;
automatic session restoration and chat-page handling are not implemented yet.

FastAPI allows the local frontend origins localhost:3000 and
127.0.0.1:3000 through explicit CORS settings. Protected routes still
require JWT authentication.

Verified manually: wrong-password rejection, successful login,
backend-unavailable feedback, and recovery after restarting FastAPI.
Frontend lint and production build pass.

The API URL defaults to http://127.0.0.1:8000 and can be configured with
NEXT_PUBLIC_API_URL. This public setting must never contain secrets.

### Week 5 – Day 3: Authenticated Chat Interface

- Built a Next.js chat page at `/chat`.
- Connected the frontend to the authenticated FastAPI `/ask` endpoint.
- Added JWT-based authenticated requests.
- Added question validation and a 2,000-character limit.
- Added loading indicators and duplicate submission prevention.
- Displayed generated answers with document titles and page numbers.
- Added distinct styling for unsupported questions.
- Added logout and missing-token redirects.
- Added error handling for expired sessions and unavailable services.

#### Verification

- Confirmed CSCI 161 prerequisite answer with the correct citation
  from the Undergraduate Catalog, page 199.
- Confirmed unsupported questions return "I don't know."
- Confirmed logout redirects to login.
- Confirmed graceful error handling when FastAPI is unavailable.
- Passed ESLint and production build checks.

### Week 5 – Day 4: Clickable Citations and Login Navigation

- Added clickable citation cards with document titles and page numbers.
- Added direct PDF page navigation using #page= fragments.
- Added automatic redirection to the chat page after successful login.
- Deduplicated citation cards using document ID and page number.
- Preserved the original citation data returned by the backend.

#### Verification

- Verified CSCI 161 prerequisites against catalog page 199.
- Verified student loan enrollment requirements against financial
  aid guide page 2 and catalog page 267.
- Verified attendance policies against handbook pages 22 and 27
  and catalog page 23.
- Confirmed automatic login redirection.
- Confirmed duplicate citation cards are removed.
- Passed ESLint and production build checks.

#### Known Limitations

- Duplicate inline citations may still appear in generated answers.
- Direct PDF page navigation depends on PDF viewer support.

### Week 6 – Day 1: Evaluation Dataset

Created a structured evaluation dataset containing 50 questions
to measure the performance of the Campus Knowledge Assistant.

#### Dataset composition

| Category | Questions |
|---|---:|
| Normal campus questions | 20 |
| Course codes and named policies | 10 |
| Unanswerable questions | 10 |
| Conflicting policy versions | 5 |
| Permission checks | 5 |
| Total | 50 |

Each evaluation case includes a question, expected answer,
expected source document and page where applicable, user role,
and expected retrieval outcome.

Policy conflict and permission cases use fictional test fixtures
to create controlled evaluation scenarios.

#### Validation

- Validated JSON structure and category counts.
- Confirmed 50 unique questions and IDs.
- Checked supporting text in the original university PDFs.
- Validated expected outcomes and synthetic fixture structure.

The evaluation runner and temporary fixture setup are pending.
No evaluation scores have been generated yet.
