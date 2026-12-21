# Database and document setup

Start in the [project root](../README.md) with Docker running. These steps are for a new local installation. For an existing database, start the container and check the schema before considering any migration. Run the creation scripts only if the tables do not already exist.

## Prepare Python and local settings

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

Create a private, untracked `.env` in the project root. Set these variables locally.

| Variable | Value |
|---|---|
| `POSTGRES_DB` | `campus_knowledge` |
| `POSTGRES_USER` | `campus_user` |
| `POSTGRES_PASSWORD` | A new random database password |
| `JWT_SECRET_KEY` | A separate random signing secret of at least 32 bytes |
| `OPENAI_API_KEY` | Your OpenAI API key |

Keep credentials out of Git and browser configuration. The backend connects to PostgreSQL on 127.0.0.1 port 5432.

## Create a fresh database

The command below passes only the three database settings to Docker. The named volume keeps data between container starts.

```bash
POSTGRES_PASSWORD="$(python -c 'from dotenv import dotenv_values; print(dotenv_values(".env")["POSTGRES_PASSWORD"])')" \
docker run -d --name campus-db \
  -p 127.0.0.1:5432:5432 \
  -v campus-pgdata:/var/lib/postgresql/data \
  -e POSTGRES_DB=campus_knowledge -e POSTGRES_USER=campus_user \
  -e POSTGRES_PASSWORD \
  pgvector/pgvector:pg17
docker exec campus-db pg_isready -U campus_user -d campus_knowledge
```

Once the database accepts connections, run both scripts once.

```bash
docker exec -i campus-db psql -U campus_user -d campus_knowledge -v ON_ERROR_STOP=1 < sql/schema.sql
docker exec -i campus-db psql -U campus_user -d campus_knowledge -v ON_ERROR_STOP=1 < sql/users.sql
```

## Load the PDFs

Download the editions listed in the [inventory](../data/document_inventory.md). Save them under `data/pdfs/` using the exact filenames in the first column. The PDFs are excluded from Git.

```bash
python ingest.py
python embed_chunks.py --limit 1
```

Ingestion writes documents and passages. Repeating it replaces chunks for matching source URLs, so those chunks need new embeddings. The second command previews pending work without sending text to OpenAI.

To generate embeddings, run the following in batches. **This sends passage text to OpenAI and incurs charges.** Run one copy at a time. Successful writes are committed individually, so you can resume after an interruption.

```bash
python embed_chunks.py --limit 100 --write
docker exec campus-db psql -U campus_user -d campus_knowledge -c "SELECT count(*) AS total, count(embedding) AS embedded FROM chunks;"
```

Repeat the paid batch until the counts match. Return to the [startup instructions](../README.md#run-locally).

## Source quality

Docling converts each page separately. Whole-document conversion previously merged paragraphs across page breaks, and some character offsets exceeded the extracted text length. The corrected handbook boundaries were checked on pages 14–15 and 27–28.

Passages contain up to 500 tokens with a target overlap of 50 within each page. The corrected collection contains 787 catalog passages, 167 handbook passages and 13 financial aid passages. Catalog page 84 is excluded because of table extraction errors. Other editions may produce different counts.
