import json
from uuid import uuid4

import pytest

from app.keyword_search import keyword_search
from app.search import semantic_search
from ingest import connect_db
from app.policy_versions import add_policy_history
import os

from app.ask import ask_question


ROLE_CASES = [
    ("student", {"current", "unrelated", "ungrouped"}),
    ("professor", {"restricted_newer", "unrelated", "ungrouped"}),
    ("admin", {"restricted_newer", "unrelated", "ungrouped"}),
]


@pytest.fixture(scope="module")
def version_documents():
    marker = "versionprobe" + uuid4().hex
    policy_key = "test-policy-" + uuid4().hex

    vector = [1.0] + [0.0] * 1535
    vector_text = json.dumps(vector)

    document_ids = []
    chunk_ids = {}

    # Every policy and rule in this fixture is fictional.
    editions = [
        (
            "old",
            "2024–2025",
            "public",
            policy_key,
            "TEST ONLY: equipment checkout lasts two days.",
        ),
        (
            "current",
            "2026–2027",
            "public",
            policy_key,
            "TEST ONLY: equipment checkout lasts five days.",
        ),
        (
            "restricted_newer",
            "2028–2029",
            "professor",
            policy_key,
            "TEST ONLY: equipment checkout lasts nine days.",
        ),
        (
            "unrelated",
            "2030–2031",
            "public",
            policy_key + "-different",
            "TEST ONLY: an unrelated policy about room bookings.",
        ),
        (
            "ungrouped",
            "2022–2023",
            "public",
            None,
            "TEST ONLY: an independent document about lockers.",
        ),
    ]

    try:
        with connect_db() as conn:
            for name, year, access_level, group, passage in editions:
                document_id = conn.execute(
                    """
                    INSERT INTO documents
                        (title, department, year, url,
                         access_level, policy_key)
                    VALUES (%s, %s, %s, %s, %s, %s)
                    RETURNING id;
                    """,
                    (
                        f"TEST ONLY: version fixture {name}",
                        "Automated tests",
                        year,
                        f"https://example.invalid/{marker}/{name}",
                        access_level,
                        group,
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
                        f"{marker} {passage}",
                        vector_text,
                    ),
                ).fetchone()[0]

                chunk_ids[name] = chunk_id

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


@pytest.mark.parametrize("role, expected_names", ROLE_CASES)
def test_keyword_selects_latest_accessible_versions(
    version_documents,
    role,
    expected_names,
):
    fixture = version_documents

    results = keyword_search(
        fixture["marker"],
        limit=20,
        role=role,
    )

    returned_ids = {result["chunk_id"] for result in results}
    expected_ids = {
        fixture["chunk_ids"][name]
        for name in expected_names
    }

    assert returned_ids == expected_ids


@pytest.mark.parametrize("role, expected_names", ROLE_CASES)
def test_semantic_selects_latest_accessible_versions(
    version_documents,
    monkeypatch,
    role,
    expected_names,
):
    fixture = version_documents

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
        fixture["chunk_ids"][name]
        for name in expected_names
    }

    assert returned_ids & fixture_ids == expected_ids

@pytest.mark.parametrize("role,current_name,older_name", [
    ("student", "current", "old"),
    ("professor", "restricted_newer", "current"),
    ("admin", "restricted_newer", "current"),
])
def test_history_respects_versions_and_permissions(version_documents, role, current_name, older_name):
    fixture = version_documents
    results = keyword_search(fixture["marker"], limit=20, role=role)
    current = next(r for r in results if r["chunk_id"] == fixture["chunk_ids"][current_name])
    sources = add_policy_history(fixture["marker"], [current], role=role)
    assert len(sources) == 2
    assert sources[0]["chunk_id"] == fixture["chunk_ids"][current_name]
    assert sources[0]["version_status"] == "current"
    assert sources[1]["chunk_id"] == fixture["chunk_ids"][older_name]
    assert sources[1]["version_status"] == "historical"

@pytest.mark.skipif(os.getenv("RUN_LIVE_ANSWER_TEST") != "1", reason="Opt-in paid answer test.")
def test_answer_uses_latest_policy(version_documents, monkeypatch):
    fixture = version_documents
    current_id = fixture["chunk_ids"]["current"]
    monkeypatch.setattr("app.search.embed_text", lambda question: fixture["vector"])
    def select_current(question, candidates, limit):
        return [dict(p, rerank_score=1.0) for p in candidates if p["chunk_id"] == current_id]
    monkeypatch.setattr("app.ask.rerank", select_current)
    question = f"{fixture['marker']} How long is equipment checkout under the current policy?"
    result = ask_question(question, role="student")
    print("Generated answer:", result["answer"])
    assert result["found"] is True
    assert "five days" in result["answer"].lower() or "5 days" in result["answer"]
    assert "2026" in result["answer"] and "2024" in result["answer"]
    assert {c["chunk_id"] for c in result["citations"]} == {current_id, fixture["chunk_ids"]["old"]}


def test_answer_receives_current_and_historical_sources(version_documents, monkeypatch):
    from app.answer_prompt import prepare_sources
    fixture = version_documents
    current_id = fixture["chunk_ids"]["current"]
    monkeypatch.setattr("app.search.embed_text", lambda question: fixture["vector"])
    def select_current(question, candidates, limit):
        return [dict(p, rerank_score=1.0) for p in candidates if p["chunk_id"] == current_id]
    monkeypatch.setattr("app.ask.rerank", select_current)
    monkeypatch.setattr("app.ask.generate_answer", lambda question, sources: sources)
    sources = ask_question(f"{fixture['marker']} How long is equipment checkout under the current policy?", role="student")
    content, _ = prepare_sources(sources)
    labeled = json.loads(content)
    assert [(s["version_status"], s["version_year"]) for s in labeled] == [("current", 2026), ("historical", 2024)]
    assert labeled[0]["policy_key"] == labeled[1]["policy_key"]
    assert "five days" in labeled[0]["text"] and "two days" in labeled[1]["text"]