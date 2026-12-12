"""Fetch books from a REST API, store them in SQLite and display them.

The API used is the public Open Library search API, which returns a JSON list of
books with title, author names and first publication year. No API key is needed.

Examples:
    python books.py --query "cyber security" --limit 25
    python books.py --query "machine learning" --sort year
    python books.py --show-only            # print what is already in the database
"""
from __future__ import annotations

import argparse
import sqlite3
import sys
import time
from dataclasses import dataclass
from pathlib import Path

import requests

API_URL = "https://openlibrary.org/search.json"
DEFAULT_DB = Path(__file__).with_name("books.db")
HEADERS = {"User-Agent": "books-to-sqlite-assignment/1.0"}
FIELDS = "key,title,author_name,first_publish_year"

SCHEMA = """
CREATE TABLE IF NOT EXISTS books (
    id               INTEGER PRIMARY KEY AUTOINCREMENT,
    source_key       TEXT    NOT NULL UNIQUE,
    title            TEXT    NOT NULL,
    author           TEXT    NOT NULL,
    publication_year INTEGER CHECK (publication_year IS NULL OR publication_year BETWEEN 0 AND 2100),
    fetched_at       TEXT    NOT NULL DEFAULT (datetime('now'))
);
CREATE INDEX IF NOT EXISTS idx_books_year ON books(publication_year);
"""


@dataclass(frozen=True)
class Book:
    source_key: str
    title: str
    author: str
    publication_year: int | None


class ApiError(RuntimeError):
    pass


def fetch_json(url: str, params: dict, session: requests.Session | None = None,
               retries: int = 3, timeout: float = 15, backoff: float = 1.0) -> dict:
    """GET a JSON document. Retries timeouts, connection errors, 429 and 5xx with
    exponential backoff. Other 4xx errors fail at once because retrying will not help."""
    session = session or requests.Session()
    last_error: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            resp = session.get(url, params=params, headers=HEADERS, timeout=timeout)
        except (requests.ConnectionError, requests.Timeout) as err:
            last_error = err
        else:
            if resp.status_code == 429 or resp.status_code >= 500:
                last_error = ApiError(f"HTTP {resp.status_code} from {url}")
            elif resp.status_code >= 400:
                raise ApiError(f"HTTP {resp.status_code} from {url}: {resp.text[:200]}")
            else:
                try:
                    return resp.json()
                except ValueError as err:
                    raise ApiError(f"Response from {url} is not valid JSON") from err
        if attempt < retries:
            time.sleep(backoff * 2 ** (attempt - 1))
    raise ApiError(f"Request failed after {retries} attempts: {last_error}")


def parse_books(payload: dict) -> list[Book]:
    """Turn the API response into Book records. Rows without a key or a title are
    skipped, a missing author becomes 'Unknown' and a bad year becomes NULL."""
    books: list[Book] = []
    for doc in payload.get("docs", []):
        key = doc.get("key")
        title = (doc.get("title") or "").strip()
        if not key or not title:
            continue
        authors = [a.strip() for a in doc.get("author_name") or [] if a and a.strip()]
        author = ", ".join(authors[:3]) if authors else "Unknown"
        year = doc.get("first_publish_year")
        if not isinstance(year, int) or not 0 <= year <= 2100:
            year = None
        books.append(Book(key, title, author, year))
    return books


def fetch_books(query: str, limit: int = 20, session: requests.Session | None = None) -> list[Book]:
    payload = fetch_json(API_URL, {"q": query, "limit": limit, "fields": FIELDS}, session=session)
    return parse_books(payload)


def connect(db_path: Path | str) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path)
    conn.executescript(SCHEMA)
    return conn


def save_books(conn: sqlite3.Connection, books: list[Book]) -> tuple[int, int]:
    """Insert new books and refresh ones already stored (matched on the API key).
    Runs in one transaction and uses bound parameters only, never string-built SQL.
    Returns (inserted, updated)."""
    before = conn.execute("SELECT COUNT(*) FROM books").fetchone()[0]
    with conn:
        conn.executemany(
            """
            INSERT INTO books (source_key, title, author, publication_year)
            VALUES (:source_key, :title, :author, :publication_year)
            ON CONFLICT(source_key) DO UPDATE SET
                title = excluded.title,
                author = excluded.author,
                publication_year = excluded.publication_year,
                fetched_at = datetime('now')
            """,
            [b.__dict__ for b in books],
        )
    after = conn.execute("SELECT COUNT(*) FROM books").fetchone()[0]
    inserted = after - before
    return inserted, len(books) - inserted


def load_books(conn: sqlite3.Connection, sort: str = "year") -> list[tuple]:
    order = {
        "year": "publication_year IS NULL, publication_year, title",
        "title": "title COLLATE NOCASE",
        "author": "author COLLATE NOCASE, title",
    }[sort]  # whitelisted, so the ORDER BY can never be injected
    return conn.execute(
        f"SELECT id, title, author, publication_year FROM books ORDER BY {order}"
    ).fetchall()


def format_table(rows: list[tuple], max_title: int = 48, max_author: int = 30) -> str:
    def cut(text: str, width: int) -> str:
        return text if len(text) <= width else text[: width - 3] + "..."

    header = ("ID", "Title", "Author", "Year")
    body = [(str(r[0]), cut(r[1], max_title), cut(r[2], max_author),
             "" if r[3] is None else str(r[3])) for r in rows]
    widths = [max(len(h), *(len(row[i]) for row in body)) if body else len(h)
              for i, h in enumerate(header)]
    line = "+".join("-" * (w + 2) for w in widths)
    out = [" | ".join(h.ljust(w) for h, w in zip(header, widths)), line]
    out += [" | ".join(c.ljust(w) for c, w in zip(row, widths)) for row in body]
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--query", default="python programming", help="search text sent to the API")
    parser.add_argument("--limit", type=int, default=20, help="how many books to fetch (1-100)")
    parser.add_argument("--db", default=str(DEFAULT_DB), help="SQLite file to use")
    parser.add_argument("--sort", choices=["year", "title", "author"], default="year")
    parser.add_argument("--show-only", action="store_true", help="skip the API call, only display")
    args = parser.parse_args(argv)

    if not 1 <= args.limit <= 100:
        parser.error("--limit must be between 1 and 100")

    conn = connect(args.db)
    try:
        if not args.show_only:
            try:
                books = fetch_books(args.query, args.limit)
            except ApiError as err:
                print(f"Could not fetch books: {err}", file=sys.stderr)
                return 1
            inserted, updated = save_books(conn, books)
            print(f"Fetched {len(books)} books for '{args.query}': {inserted} new, {updated} refreshed.\n")
        rows = load_books(conn, args.sort)
        print(format_table(rows) if rows else "The database is empty. Run without --show-only first.")
        print(f"\n{len(rows)} books stored in {args.db}")
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
