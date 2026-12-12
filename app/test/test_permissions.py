import json
from uuid import uuid4

import pytest

from app.keyword_search import keyword_search
from app.search import semantic_search
from ingest import connect_db
from fastapi.testclient import TestClient

from app.main import app
from app.security import create_access_token


ROLE_CASES = [
    ("student", {"public", "student"}),
    ("professor", {"public", "student", "professor"}),
    ("admin", {"public", "student", "professor", "admin"}),
]


@pytest.fixture(scope="module")
def permission_documents():
    marker = "permissionprobe" + uuid4().hex
    document_ids = []
    chunk_ids = {}

    # A synthetic unit vector, not a real document embedding.
    vector = [1.0] + [0.0] * 1535
    vector_text = json.dumps(vector)

    try:
        with connect_db() as conn:
            for access_level in ("public", "student", "professor", "admin"):
                document_id = conn.execute(
                    """
                    INSERT INTO documents
                        (title, department, year, url, access_level)
                    VALUES (%s, %s, %s, %s, %s)
                    RETURNING id;
                    """,
                    (
                        f"TEST ONLY: {access_level} permission fixture",
                        "Automated tests",
                        "2026",
                        f"https://example.invalid/{marker}/{access_level}",
                        access_level,
                    ),
                ).fetchone()[0]

                document_ids.append(document_id)

                chunk_id = conn.execute(
                    """
                    INSERT INTO chunks
                        (document_id, page, text, embedding)
                    VALUES (%s, %s, %s, %s::vector)
                    RETURNING id;
                    """,
                    (
                        document_id,
                        1,
                        f"{marker} Fictional permission test: {access_level}.",
                        vector_text,
                    ),
                ).fetchone()[0]

                chunk_ids[access_level] = chunk_id

        yield {
            "marker": marker,
            "chunk_ids": chunk_ids,
            "vector": vector,
        }

    finally:
        if document_ids:
            with connect_db() as conn:
                conn.execute(
                    """
                    DELETE FROM chunks
                    WHERE document_id = ANY(%s::bigint[]);
                    """,
                    (document_ids,),
                )
                conn.execute(
                    """
                    DELETE FROM documents
                    WHERE id = ANY(%s::bigint[]);
                    """,
                    (document_ids,),
                )

@pytest.fixture
def student_token():
    with connect_db() as conn:
        user_id = conn.execute(
            """INSERT INTO users (username, password_hash, role)
               VALUES (%s, %s, 'student') RETURNING id;""",
            ("test_" + uuid4().hex, "test-only-no-password-login"),
        ).fetchone()[0]
    try:
        yield create_access_token(user_id)
    finally:
        with connect_db() as conn:
            conn.execute("DELETE FROM users WHERE id = %s;", (user_id,))

@pytest.fixture
def upload_source_url():
    url = f"https://example.invalid/upload-test/{uuid4().hex}"
    try:
        yield url
    finally:
        with connect_db() as conn:
            conn.execute(
                """DELETE FROM chunks USING documents
                   WHERE chunks.document_id = documents.id
                   AND documents.url = %s;""",
                (url,),
            )
            conn.execute("DELETE FROM documents WHERE url = %s;", (url,))

@pytest.fixture
def admin_token():
    with connect_db() as conn:
        user_id = conn.execute(
            """INSERT INTO users (username, password_hash, role)
               VALUES (%s, %s, 'admin') RETURNING id;""",
            ("test_" + uuid4().hex, "test-only-no-password-login"),
        ).fetchone()[0]
    try:
        yield create_access_token(user_id)
    finally:
        with connect_db() as conn:
            conn.execute("DELETE FROM users WHERE id = %s;", (user_id,))

@pytest.mark.parametrize("role, allowed_levels", ROLE_CASES)
def test_keyword_permissions(permission_documents, role, allowed_levels):
    fixture = permission_documents

    results = keyword_search(
        fixture["marker"],
        limit=20,
        role=role,
    )

    returned_ids = {result["chunk_id"] for result in results}
    expected_ids = {
        fixture["chunk_ids"][level]
        for level in allowed_levels
    }

    assert returned_ids == expected_ids


@pytest.mark.parametrize("role, allowed_levels", ROLE_CASES)
def test_semantic_permissions(
    permission_documents,
    monkeypatch,
    role,
    allowed_levels,
):
    fixture = permission_documents

    # Replace paid query embedding with our synthetic test vector.
    monkeypatch.setattr(
        "app.search.embed_text",
        lambda question: fixture["vector"],
    )

    results = semantic_search(
        fixture["marker"],
        limit=100,
        role=role,
    )

    returned_ids = {result["chunk_id"] for result in results}
    fixture_ids = set(fixture["chunk_ids"].values())

    expected_ids = {
        fixture["chunk_ids"][level]
        for level in allowed_levels
    }

    assert returned_ids & fixture_ids == expected_ids


@pytest.mark.parametrize(
    "search_function",
    [keyword_search, semantic_search],
)
def test_unknown_role_is_rejected(search_function, monkeypatch):
    def unexpected_embedding_call(question):
        raise AssertionError("Invalid roles must be rejected before embedding.")

    monkeypatch.setattr(
        "app.search.embed_text",
        unexpected_embedding_call,
    )

    with pytest.raises(ValueError, match="Unknown user role"):
        search_function("permission test", role="owner")

def test_student_token_search_permissions(permission_documents, student_token, monkeypatch):
    fixture = permission_documents
    monkeypatch.setattr("app.search.embed_text", lambda question: fixture["vector"])

    with TestClient(app) as client:
        response = client.post(
            "/search",
            json={"question": fixture["marker"], "limit": 100},
            headers={"Authorization": f"Bearer {student_token}"},
        )

    assert response.status_code == 200, response.text
    returned_ids = {row["chunk_id"] for row in response.json()["results"]}
    fixture_ids = set(fixture["chunk_ids"].values())
    expected_ids = {fixture["chunk_ids"][level] for level in ("public", "student")}
    assert returned_ids & fixture_ids == expected_ids

def test_student_cannot_upload(student_token, monkeypatch):
    monkeypatch.setattr(
        "app.documents.extract_pages",
        lambda path: pytest.fail("Student upload reached PDF conversion."),
    )
    with TestClient(app) as client:
        response = client.post(
            "/documents",
            headers={"Authorization": f"Bearer {student_token}"},
            data={"title": "TEST", "department": "Tests", "year": "2026",
                  "url": f"https://example.invalid/{uuid4().hex}"},
            files={"file": ("test.pdf", b"%PDF-1.4\n", "application/pdf")},
        )
    assert response.status_code == 403, response.text

def test_admin_can_upload(admin_token, upload_source_url, monkeypatch):
    policy_key = "test-upload-" + uuid4().hex
    monkeypatch.setattr(
        "app.documents.extract_pages",
        lambda path: [{"page": 1, "text": "Fictional upload test passage."}],
    )
    with TestClient(app) as client:
        response = client.post(
            "/documents", headers={"Authorization": f"Bearer {admin_token}"},
            data={"title": "TEST upload", "department": "Tests", "year": "2026",
                  "url": upload_source_url, "access_level": "professor","policy_key": policy_key},
            files={"file": ("test.pdf", b"%PDF-1.4\n", "application/pdf")},
        )
    assert response.status_code == 201, response.text
    assert response.json()["chunk_count"] == 1
    assert response.json()["embedding_status"] == "pending"
    with connect_db() as conn:
        stored = conn.execute(
            "SELECT policy_key, version_year FROM documents WHERE id = %s;",
            (response.json()["document_id"],),
        ).fetchone()

    assert stored == (policy_key, 2026)