import sqlite3

import pytest
import requests

import books

SAMPLE = {
    "docs": [
        {"key": "/works/OL1W", "title": "Hacking Exposed", "author_name": ["Stuart McClure", "Joel Scambray"], "first_publish_year": 1999},
        {"key": "/works/OL2W", "title": "  Untitled author  ", "first_publish_year": 2010},
        {"key": "/works/OL3W", "title": "Bad year", "author_name": ["A"], "first_publish_year": "unknown"},
        {"key": "/works/OL4W", "title": "", "author_name": ["skipped, no title"]},
        {"title": "skipped, no key"},
    ]
}


class FakeResponse:
    def __init__(self, status, payload=None):
        self.status_code = status
        self._payload = payload
        self.text = ""

    def json(self):
        return self._payload


class FakeSession:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = 0

    def get(self, *args, **kwargs):
        self.calls += 1
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


def test_parse_books_cleans_and_skips():
    result = books.parse_books(SAMPLE)
    assert [b.source_key for b in result] == ["/works/OL1W", "/works/OL2W", "/works/OL3W"]
    assert result[0].author == "Stuart McClure, Joel Scambray"
    assert result[1].title == "Untitled author" and result[1].author == "Unknown"
    assert result[2].publication_year is None


def test_save_is_idempotent_and_updates(tmp_path):
    conn = books.connect(tmp_path / "b.db")
    parsed = books.parse_books(SAMPLE)
    assert books.save_books(conn, parsed) == (3, 0)
    assert books.save_books(conn, parsed) == (0, 3)
    changed = [books.Book("/works/OL1W", "Hacking Exposed 7", "Stuart McClure", 2012)]
    books.save_books(conn, changed)
    row = conn.execute("SELECT title, publication_year FROM books WHERE source_key='/works/OL1W'").fetchone()
    assert row == ("Hacking Exposed 7", 2012)
    assert len(books.load_books(conn, "title")) == 3


def test_sql_injection_text_is_stored_as_text(tmp_path):
    conn = books.connect(tmp_path / "b.db")
    evil = books.Book("/works/X", "x'); DROP TABLE books;--", "Mallory", 2020)
    books.save_books(conn, [evil])
    assert conn.execute("SELECT title FROM books").fetchone()[0] == evil.title


def test_fetch_retries_then_succeeds():
    session = FakeSession([requests.Timeout(), FakeResponse(503), FakeResponse(200, SAMPLE)])
    assert books.fetch_json("http://x", {}, session=session, backoff=0) == SAMPLE
    assert session.calls == 3


def test_fetch_does_not_retry_client_errors():
    session = FakeSession([FakeResponse(404)])
    with pytest.raises(books.ApiError):
        books.fetch_json("http://x", {}, session=session, backoff=0)
    assert session.calls == 1


def test_format_table_truncates():
    out = books.format_table([(1, "T" * 80, "A", 2001)], max_title=20)
    assert "T" * 17 + "..." in out and "2001" in out
