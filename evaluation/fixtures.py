import json
from contextlib import contextmanager
from uuid import uuid4

from app.keyword_search import keyword_search
from ingest import connect_db


FIXTURE_CATEGORIES = {
    "policy_conflict",
    "permission",
}


def validate_fixture(item):
    category = item.get("category")

    if category not in FIXTURE_CATEGORIES:
        raise ValueError(
            "Question does not require a test fixture."
        )

    fixture = item.get("fixture")

    if not isinstance(fixture, dict):
        raise ValueError("Missing fixture configuration.")

    documents = fixture.get("documents")

    if not isinstance(documents, list) or not documents:
        raise ValueError("Missing fixture documents.")

    required_fields = {
        "title",
        "year",
        "access_level",
        "page",
        "text",
    }

    for document in documents:
        if not isinstance(document, dict):
            raise ValueError("Invalid fixture document.")

        missing = required_fields - document.keys()

        if missing:
            raise ValueError(
                f"Missing document fields: {missing}"
            )

        for field in (
            "title",
            "year",
            "access_level",
            "text",
        ):
            value = document[field]

            if not isinstance(value, str) or not value.strip():
                raise ValueError(
                    f"Invalid document field: {field}"
                )

        if not document["title"].startswith("TEST ONLY:"):
            raise ValueError(
                "Fixture documents must be marked TEST ONLY."
            )

        if (
            type(document["page"]) is not int
            or document["page"] < 1
        ):
            raise ValueError("Invalid fixture page.")

        if document["access_level"] not in (
            "public",
            "student",
            "professor",
            "admin",
        ):
            raise ValueError("Invalid access level.")

    if category == "policy_conflict":
        policy_key = fixture.get("policy_key")

        if not isinstance(policy_key, str) or not policy_key.strip():
            raise ValueError("Missing policy key.")

        if len(documents) != 2:
            raise ValueError(
                "Policy conflicts require two editions."
            )

        years = {
            document["year"][:4]
            for document in documents
        }

        if len(years) != 2 or not all(
            year.isdigit() for year in years
        ):
            raise ValueError(
                "Policy editions need different valid years."
            )

        if any(
            document["access_level"] != "public"
            for document in documents
        ):
            raise ValueError(
                "These policy fixtures must be public."
            )

    if category == "permission":
        if len(documents) != 1:
            raise ValueError(
                "Permission fixtures require one document."
            )

        if documents[0]["access_level"] not in (
            "professor",
            "admin",
        ):
            raise ValueError(
                "Permission fixture must be restricted."
            )

        if item.get("role") != "student":
            raise ValueError(
                "Permission questions must use the student role."
            )


def insert_document(
    conn,
    document,
    policy_key,
    run_id,
    position,
    embedding,
):
    url = (
        f"https://example.invalid/evaluation/"
        f"{run_id}/{position}"
    )

    document_id = conn.execute(
        """
        INSERT INTO documents (
            title,
            department,
            year,
            url,
            access_level,
            policy_key
        )
        VALUES (%s, %s, %s, %s, %s, %s)
        RETURNING id;
        """,
        (
            document["title"],
            "Evaluation tests",
            document["year"],
            url,
            document["access_level"],
            policy_key,
        ),
    ).fetchone()[0]

    vector_text = (
        json.dumps(embedding, allow_nan=False)
        if embedding is not None
        else None
    )

    chunk_id = conn.execute(
        """
        INSERT INTO chunks (
            document_id,
            page,
            text,
            embedding
        )
        VALUES (%s, %s, %s, %s::vector)
        RETURNING id;
        """,
        (
            document_id,
            document["page"],
            document["text"],
            vector_text,
        ),
    ).fetchone()[0]

    return {
        "document_id": document_id,
        "chunk_id": chunk_id,
        "title": document["title"],
        "page": document["page"],
        "year": document["year"],
        "access_level": document["access_level"],
        "text": document["text"],
        "url": url,
        "policy_key": policy_key,
    }


def verify_fixture_documents(records):
    with connect_db() as conn:
        for record in records:
            row = conn.execute(
                """
                SELECT
                    documents.title,
                    documents.access_level,
                    chunks.text
                FROM documents
                JOIN chunks
                    ON chunks.document_id = documents.id
                WHERE documents.id = %s
                  AND chunks.id = %s
                  AND documents.url = %s;
                """,
                (
                    record["document_id"],
                    record["chunk_id"],
                    record["url"],
                ),
            ).fetchone()

            if row is None:
                raise RuntimeError(
                    "Fixture document was not found."
                )

            expected = (
                record["title"],
                record["access_level"],
                record["text"],
            )

            if row != expected:
                raise RuntimeError(
                    "Fixture document verification failed."
                )


def verify_permission_fixture(record):
    authorized_role = record["access_level"]

    allowed_results = keyword_search(
        record["text"],
        limit=100,
        role=authorized_role,
    )

    allowed_ids = {
        result["chunk_id"]
        for result in allowed_results
    }

    if record["chunk_id"] not in allowed_ids:
        raise RuntimeError(
            "Authorized role could not retrieve "
            "the restricted test document."
        )

    student_results = keyword_search(
        record["text"],
        limit=100,
        role="student",
    )

    student_ids = {
        result["chunk_id"]
        for result in student_results
    }

    if record["chunk_id"] in student_ids:
        raise RuntimeError(
            "Student retrieved a restricted test document."
        )


def cleanup_fixture_documents(records):
    if not records:
        return

    with connect_db() as conn:
        for record in records:
            conn.execute(
                """
                DELETE FROM chunks
                WHERE id = %s
                  AND document_id = %s
                  AND EXISTS (
                      SELECT 1
                      FROM documents
                      WHERE id = %s
                        AND url = %s
                  );
                """,
                (
                    record["chunk_id"],
                    record["document_id"],
                    record["document_id"],
                    record["url"],
                ),
            )

            conn.execute(
                """
                DELETE FROM documents
                WHERE id = %s
                  AND url = %s;
                """,
                (
                    record["document_id"],
                    record["url"],
                ),
            )


@contextmanager
def temporary_documents(item, *, embedder=None):
    validate_fixture(item)

    fixture = item["fixture"]
    documents = fixture["documents"]

    run_id = uuid4().hex

    policy_key = None

    if item["category"] == "policy_conflict":
        policy_key = (
            f"{fixture['policy_key']}-{run_id}"
        )

    records = []

    embeddings = []

    for document in documents:
        if embedder is None:
            embeddings.append(None)
        else:
            embeddings.append(
                embedder(document["text"])
            )

    try:
        with connect_db() as conn:
            for position, document in enumerate(
                documents,
                start=1,
            ):
                record = insert_document(
                    conn=conn,
                    document=document,
                    policy_key=policy_key,
                    run_id=run_id,
                    position=position,
                    embedding=embeddings[position - 1],
                )

                records.append(record)

        verify_fixture_documents(records)

        if item["category"] == "permission":
            verify_permission_fixture(records[0])

        yield records

    finally:
        cleanup_fixture_documents(records)