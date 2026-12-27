from unittest.mock import Mock

import pytest

from app.hybrid_search import hybrid_search, reciprocal_rank_fusion
from app.keyword_search import keyword_search
from app.search import semantic_search


SEARCHES = (
    keyword_search,
    semantic_search,
    hybrid_search,
)


@pytest.fixture(autouse=True)
def block_external_calls(monkeypatch):
    def blocked(*args, **kwargs):
        pytest.fail("Unexpected database or embedding call")

    monkeypatch.setattr(
        "app.keyword_search.connect_db",
        blocked,
    )

    monkeypatch.setattr(
        "app.search.connect_db",
        blocked,
    )

    monkeypatch.setattr(
        "app.search.embed_text",
        blocked,
    )


def make_chunk(chunk_id):
    return {
        "chunk_id": chunk_id,
        "document_id": 1,
        "title": "Test Document",
        "page": 1,
        "url": "https://example.invalid/test",
        "text": f"Test passage {chunk_id}",
    }


@pytest.mark.parametrize("search", SEARCHES)
@pytest.mark.parametrize("query", ["", "   ", None])
def test_invalid_query(search, query):
    with pytest.raises(ValueError, match="nonempty string"):
        search(query, role="student")


@pytest.mark.parametrize("search", SEARCHES)
@pytest.mark.parametrize("limit", [0, -1, 101, True, 1.5])
def test_invalid_limit(search, limit):
    with pytest.raises(ValueError):
        search(
            "CSCI 161",
            limit=limit,
            role="student",
        )


@pytest.mark.parametrize("search", SEARCHES)
def test_unknown_role(search):
    with pytest.raises(ValueError, match="Unknown user role"):
        search(
            "CSCI 161",
            role="unknown",
        )


@pytest.mark.parametrize(
    "limit, candidates",
    [
        (5, 3),
        (5, 101),
    ],
)
def test_invalid_candidate_limit(limit, candidates):
    with pytest.raises(ValueError, match="candidate_limit"):
        hybrid_search(
            "courses",
            limit=limit,
            candidate_limit=candidates,
            role="student",
        )


@pytest.mark.parametrize("k", [0, -1, True, 1.5])
def test_invalid_k(k):
    with pytest.raises(ValueError, match="positive integer"):
        reciprocal_rank_fusion(
            {},
            k=k,
        )


def test_empty_results():
    results = reciprocal_rank_fusion(
        {
            "keyword": [],
            "semantic": [],
        }
    )

    assert results == []


def test_shared_chunk_ranks_first():
    results = reciprocal_rank_fusion(
        {
            "keyword": [
                make_chunk(1),
                make_chunk(2),
            ],
            "semantic": [
                make_chunk(2),
            ],
        }
    )

    assert [r["chunk_id"] for r in results] == [2, 1]

    assert results[0]["rrf_score"] == pytest.approx(
        1 / 62 + 1 / 61
    )

    assert results[0]["source_ranks"] == {
        "keyword": 2,
        "semantic": 1,
    }


def test_duplicate_in_one_search_counts_once():
    results = reciprocal_rank_fusion(
        {
            "keyword": [
                make_chunk(1),
                make_chunk(1),
            ],
        }
    )

    assert len(results) == 1

    assert results[0]["rrf_score"] == pytest.approx(
        1 / 61
    )


def test_tie_breaks_by_chunk_id():
    results = reciprocal_rank_fusion(
        {
            "keyword": [
                make_chunk(9),
            ],
            "semantic": [
                make_chunk(2),
            ],
        }
    )

    assert [r["chunk_id"] for r in results] == [2, 9]


def test_hybrid_search_combines_and_limits(monkeypatch):
    keyword = Mock(
        return_value=[
            make_chunk(1),
            make_chunk(2),
        ]
    )

    semantic = Mock(
        return_value=[
            make_chunk(2),
            make_chunk(3),
        ]
    )

    monkeypatch.setattr(
        "app.hybrid_search.keyword_search",
        keyword,
    )

    monkeypatch.setattr(
        "app.hybrid_search.semantic_search",
        semantic,
    )

    results = hybrid_search(
        "courses",
        limit=1,
        candidate_limit=2,
        k=10,
        role="student",
    )

    for search in (keyword, semantic):
        search.assert_called_once_with(
            "courses",
            limit=2,
            role="student",
        )

    assert [r["chunk_id"] for r in results] == [2]

    assert results[0]["rrf_score"] == pytest.approx(
        1 / 12 + 1 / 11
    )