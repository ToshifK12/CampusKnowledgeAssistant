# Campus Knowledge Assistant

Ask a question about Minot State University and open the cited PDF at the page that supports the answer.

> **What is the prerequisite for CSCI 161?**
> CSCI 160 with a grade of C or higher. [Undergraduate Catalog 2026–2027, p. 199](https://catalog.minotstateu.edu/pdf/UGRD%2026-27.pdf#page=199)

This student project uses retrieval-augmented generation (RAG). It searches university documents before asking a language model to answer. When the available passages don't support an answer, the assistant can respond with “I don't know.”

## How it works

```text
Ingest    PDFs → Docling → Page-labeled passages → PostgreSQL + pgvector
Search    Next.js → FastAPI → Role and version filters → Keyword + vector search
Answer    Rank fusion → BGE reranking → Policy history → GPT-4.1 mini → Cited answer
```

- **Search** combines exact terms such as course codes with matches based on meaning. Both searches filter documents by role and policy version before ranking.
- **Answers** use up to five reranked passages plus relevant policy history. The API checks citation IDs against the supplied sources.
- **Chat** links directly to PDF pages and shows one source card per document and page. Students can check the evidence themselves.

The local collection contains **967 passages** from the undergraduate catalog, student handbook and financial aid guide. The [OpenSearch experiments](opensearch-lab/README.md) run separately. The app uses PostgreSQL.

## Run locally

Use Python 3.14, Node.js 22 with npm, and Docker. Start in the repository root. The commands below use a macOS or Linux shell.

**First run:** Follow the [database and document setup guide](docs/ingestion.md) to create the Python environment, configure secrets, initialize PostgreSQL and load the PDFs. The first model downloads can be large. Document embeddings, live searches and generated answers use paid OpenAI APIs.

**Returning users:** Start Docker, then run the backend in one terminal. Wait for PostgreSQL to report that it's accepting connections before starting FastAPI.

```bash
docker start campus-db
docker exec campus-db pg_isready -U campus_user -d campus_knowledge
source .venv/bin/activate
python -m uvicorn app.main:app --reload
```

In a second terminal, start the frontend. Run `npm ci` on first setup or when the lockfile changes.

```bash
cd frontend
npm ci
npm run dev
```

Create a student account with `POST /auth/signup` in the [interactive API docs](http://127.0.0.1:8000/docs). [Sign in](http://localhost:3000/login) with that account to open chat. Try the prerequisite question above, then click **Open source**.

## API

| Method | Path | Access | Purpose |
|---|---|---|---|
| GET | `/` | Public | Check that the API responds |
| POST | `/auth/signup` | Public | Create a student account |
| POST | `/auth/login` | Public | Get a 30-minute bearer token |
| GET | `/auth/me` | Signed in | Read the current profile |
| POST | `/search` | Signed in | Inspect ranked passages |
| POST | `/ask` | Signed in | Get an answer, citations and a found flag |
| POST | `/documents` | Admin | Upload a PDF and its metadata |

## Testing and evaluation

The backend regression suite contains 97 automated tests,
with 96 passing and one optional paid test skipped.

Tests cover authentication, JWT validation, document chunking,
hybrid retrieval, ranking, role-based permissions and policy
version handling.

### RAG evaluation

A [50-question evaluation dataset](evaluation/eval_questions.json)
was created to measure retrieval quality, answer quality,
citation matching and refusal behavior.

A controlled experiment compared two retrieval configurations
using Ragas and 33 matched responses.

| Metric | Top 5 | Top 3 |
|---|---:|---:|
| Context precision | 81.33% | 88.13% |
| Context recall | 100.00% | 100.00% |
| Faithfulness | 96.11% | 94.87% |
| Answer relevancy | 84.70% | 81.83% |

Reducing the selected passage count improved context precision
by 6.80 percentage points while maintaining measured context
recall. The top-5 configuration remains the application default
because it achieved higher faithfulness and answer relevancy
in this experiment.

### Evaluation reports

- [Baseline evaluation](evaluation/baseline.md)
- [Top-K retrieval experiment](evaluation/top_k_experiment.md)
- [Testing and evaluation methodology](docs/evaluation.md)

## Documentation

- [Database setup, ingestion and embeddings](docs/ingestion.md)
- [Retrieval, policy versions and citation limits](docs/retrieval.md)
- [Authentication, roles and uploads](docs/authentication.md)
- [Tests and evaluation plan](docs/evaluation.md)
- [Development log through Week 6, Day 1](docs/development-log.md)
