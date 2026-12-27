import pytest

from app.chunking import chunk_pages, encoding


def test_empty_document():
    assert chunk_pages([]) == []


@pytest.mark.parametrize("text", ["", "   ", "\n\t"])
def test_blank_page(text):
    assert chunk_pages([{"page": 1, "text": text}]) == []


def test_short_page():
    pages = [
        {
            "page": 7,
            "text": "CSCI 161 requires CSCI 160.",
        }
    ]

    assert chunk_pages(pages) == pages


def test_multiple_pages():
    pages = [
        {"page": 4, "text": "Course requirements"},
        {"page": 5, "text": " "},
        {"page": 6, "text": "Financial aid"},
    ]

    assert chunk_pages(pages) == [pages[0], pages[2]]


def test_exact_boundary():
    text = "one two three four"

    size = len(encoding.encode(text))

    pages = [
        {
            "page": 2,
            "text": text,
        }
    ]

    assert chunk_pages(
        pages,
        chunk_size=size,
        overlap=1,
    ) == pages


def test_long_page_without_overlap():
    text = " campus" * 1100

    pages = [
        {
            "page": 9,
            "text": text,
        }
    ]

    chunks = chunk_pages(
        pages,
        chunk_size=500,
        overlap=0,
    )

    lengths = [
        len(encoding.encode(c["text"]))
        for c in chunks
    ]

    assert lengths == [500, 500, 100]

    assert all(
        c["page"] == 9
        for c in chunks
    )

    assert "".join(
        c["text"] for c in chunks
    ) == text


def test_overlap():
    pages = [
        {
            "page": 3,
            "text": "one two three four five six seven",
        }
    ]

    chunks = chunk_pages(
        pages,
        chunk_size=4,
        overlap=2,
    )

    assert [c["text"] for c in chunks] == [
        "one two three four",
        " three four five six",
        " five six seven",
    ]


@pytest.mark.parametrize(
    "size, overlap",
    [
        (0, 0),
        (-1, 0),
        (5, -1),
        (5, 5),
        (5, 6),
    ],
)
def test_invalid_settings(size, overlap):
    with pytest.raises(ValueError):
        chunk_pages(
            [],
            chunk_size=size,
            overlap=overlap,
        )