from psycopg.rows import dict_row

from app.permissions import allowed_access_levels
from ingest import connect_db


MAX_CURRENT_PASSAGES = 5


def add_policy_history(question, passages, *, role):
    access_levels = allowed_access_levels(role)

    if not isinstance(question, str) or not question.strip():
        raise ValueError("Question must be a nonempty string.")

    if not isinstance(passages, list):
        raise ValueError("Passages must be a list.")

    if len(passages) > MAX_CURRENT_PASSAGES:
        raise ValueError("Supply at most five current passages.")

    current_passages = []
    policy_groups = {}
    seen_chunk_ids = set()

    for passage in passages:
        current = dict(passage)
        current["version_status"] = "current"

        chunk_id = current["chunk_id"]

        if chunk_id in seen_chunk_ids:
            raise ValueError("Duplicate current chunk IDs are not allowed.")

        seen_chunk_ids.add(chunk_id)
        current_passages.append(current)

        policy_key = current.get("policy_key")

        if policy_key is None:
            continue

        if not isinstance(policy_key, str) or not policy_key.strip():
            raise ValueError("Policy keys must be nonempty strings.")

        version_year = current.get("version_year")

        if type(version_year) is not int:
            raise ValueError("Grouped passages need a numeric version year.")

        if policy_key in policy_groups:
            if policy_groups[policy_key] != version_year:
                raise ValueError(
                    "Current passages contain different years "
                    "for the same policy group."
                )
        else:
            policy_groups[policy_key] = version_year

    if not policy_groups:
        return current_passages

    historical_passages = []

    with connect_db() as conn:
        conn.execute("SET TRANSACTION READ ONLY;")

        with conn.cursor(row_factory=dict_row) as cursor:
            for policy_key, version_year in policy_groups.items():
                cursor.execute(
                    """
                    WITH search AS (
                        SELECT plainto_tsquery('simple', %s) AS terms
                    )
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
                        ts_rank(chunks.search_vector, search.terms) AS score
                    FROM chunks
                    JOIN documents
                        ON chunks.document_id = documents.id
                    CROSS JOIN search
                    WHERE documents.policy_key = %s
                      AND documents.version_year < %s
                      AND documents.access_level = ANY(%s::text[])
                    ORDER BY
                        documents.version_year DESC,
                        score DESC,
                        chunks.id ASC
                    LIMIT 1;
                    """,
                    (
                        question.strip(),
                        policy_key,
                        version_year,
                        access_levels,
                    ),
                )

                older = cursor.fetchone()

                if older is None:
                    continue

                if older["chunk_id"] in seen_chunk_ids:
                    continue

                older["version_status"] = "historical"
                historical_passages.append(older)
                seen_chunk_ids.add(older["chunk_id"])

    return current_passages + historical_passages