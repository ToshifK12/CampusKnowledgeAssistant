from psycopg.rows import dict_row

from app.embeddings import embed_text
from app.permissions import allowed_access_levels
from ingest import connect_db


def semantic_search(question, limit=20, *, role):
    access_levels = allowed_access_levels(role)

    if not isinstance(question, str) or not question.strip():
        raise ValueError("Question must be a nonempty string.")

    if isinstance(limit, bool) or not isinstance(limit, int):
        raise ValueError("Limit must be an integer.")

    if not 1 <= limit <= 100:
        raise ValueError("Limit must be between 1 and 100.")

    question_embedding = embed_text(question)

    vector_text = (
        "[" + ",".join(str(value) for value in question_embedding) + "]"
    )

    with connect_db() as conn:
        with conn.cursor(row_factory=dict_row) as cursor:
            cursor.execute(
                """
                SELECT
                    chunks.id AS chunk_id,
                    chunks.document_id,
                    documents.title,
                    documents.year,
                    documents.version_year,
                    documents.policy_key,
                    chunks.page,
                    documents.url,
                    chunks.text,
                    chunks.embedding <=> %s::vector AS distance
                FROM chunks
                JOIN documents
                    ON chunks.document_id = documents.id
                WHERE chunks.embedding IS NOT NULL
                  AND documents.access_level = ANY(%s::text[])
                  AND (
                      documents.policy_key IS NULL
                      OR NOT EXISTS (
                          SELECT 1
                          FROM documents AS newer
                          WHERE newer.policy_key = documents.policy_key
                            AND newer.access_level = ANY(%s::text[])
                            AND newer.version_year > documents.version_year
                      )
                  )
                ORDER BY chunks.embedding <=> %s::vector
                LIMIT %s;
                """,
                (
                    vector_text,
                    access_levels,
                    access_levels,
                    vector_text,
                    limit,
                ),
            )

            return cursor.fetchall()