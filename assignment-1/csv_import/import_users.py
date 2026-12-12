"""Read users from a CSV file and insert them into a SQLite database.

    python import_users.py data/users.csv
    python import_users.py data/users.csv --db users.db --update-existing

What it does with real-world messy files:
  * accepts header names in any case and order (Name, EMAIL, ...) and a UTF-8 BOM
  * trims spaces, collapses repeated spaces in names, lowercases emails
  * rejects rows with a missing name or a badly formed email, and writes them to a
    rejects file with the reason, so nothing disappears silently
  * skips duplicates inside the file and emails that are already in the database
    (or updates their name with --update-existing)
  * inserts in batches inside one transaction, so a crash never leaves half a file
  * uses bound parameters only, so a name like  Robert'); DROP TABLE users;--
    is stored as text and never run as SQL
Running it twice on the same file adds nothing the second time.
"""
from __future__ import annotations

import argparse
import csv
import re
import sqlite3
import sys
from dataclasses import dataclass, field
from pathlib import Path

DEFAULT_DB = Path(__file__).with_name("users.db")
EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+'-]+@[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}$")
BATCH_SIZE = 500

SCHEMA = """
CREATE TABLE IF NOT EXISTS users (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT NOT NULL CHECK (length(name) BETWEEN 1 AND 100),
    email       TEXT NOT NULL UNIQUE COLLATE NOCASE,
    imported_at TEXT NOT NULL DEFAULT (datetime('now'))
);
"""


@dataclass
class ImportResult:
    read: int = 0
    inserted: int = 0
    updated: int = 0
    already_in_db: int = 0
    duplicates_in_file: int = 0
    rejected: list[tuple[int, dict, str]] = field(default_factory=list)


def clean_row(row: dict) -> tuple[str, str] | str:
    """Return (name, email) or a reason string if the row is not usable."""
    name = " ".join((row.get("name") or "").split())
    email = (row.get("email") or "").strip().lower()
    if not name:
        return "missing name"
    if len(name) > 100:
        return "name longer than 100 characters"
    if not email:
        return "missing email"
    if len(email) > 254 or ".." in email or not EMAIL_RE.match(email):
        return "invalid email"
    return name, email


def read_users(csv_path: Path, result: ImportResult) -> list[tuple[str, str]]:
    users: list[tuple[str, str]] = []
    seen: set[str] = set()
    with open(csv_path, newline="", encoding="utf-8-sig") as fh:
        reader = csv.DictReader(fh)
        if not reader.fieldnames:
            raise ValueError("CSV file is empty")
        reader.fieldnames = [h.strip().lower() for h in reader.fieldnames]
        missing = {"name", "email"} - set(reader.fieldnames)
        if missing:
            raise ValueError(f"CSV is missing column(s): {', '.join(sorted(missing))}")
        for line_no, row in enumerate(reader, start=2):  # line 1 is the header
            result.read += 1
            cleaned = clean_row(row)
            if isinstance(cleaned, str):
                result.rejected.append((line_no, row, cleaned))
                continue
            if cleaned[1] in seen:
                result.duplicates_in_file += 1
                continue
            seen.add(cleaned[1])
            users.append(cleaned)
    return users


def insert_users(conn: sqlite3.Connection, users: list[tuple[str, str]],
                 result: ImportResult, update_existing: bool = False) -> None:
    if update_existing:
        sql = ("INSERT INTO users (name, email) VALUES (?, ?) "
               "ON CONFLICT(email) DO UPDATE SET name = excluded.name WHERE users.name <> excluded.name")
    else:
        sql = "INSERT INTO users (name, email) VALUES (?, ?) ON CONFLICT(email) DO NOTHING"

    before = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    changed = 0
    with conn:  # one transaction: all batches commit together or roll back together
        for start in range(0, len(users), BATCH_SIZE):
            cur = conn.executemany(sql, users[start:start + BATCH_SIZE])
            changed += cur.rowcount
    after = conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]
    result.inserted = after - before
    result.updated = changed - result.inserted if update_existing else 0
    result.already_in_db = len(users) - result.inserted - result.updated


def write_rejects(path: Path, rejected: list[tuple[int, dict, str]]) -> None:
    with open(path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(["line", "name", "email", "reason"])
        for line_no, row, reason in rejected:
            writer.writerow([line_no, row.get("name") or "", row.get("email") or "", reason])


def import_csv(csv_path: Path, db_path: Path | str, update_existing: bool = False,
               rejects_path: Path | None = None) -> ImportResult:
    result = ImportResult()
    users = read_users(csv_path, result)
    conn = sqlite3.connect(db_path)
    try:
        conn.executescript(SCHEMA)
        insert_users(conn, users, result, update_existing)
    finally:
        conn.close()
    if result.rejected and rejects_path:
        write_rejects(rejects_path, result.rejected)
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("csv", type=Path, help="CSV file with at least name and email columns")
    parser.add_argument("--db", default=str(DEFAULT_DB))
    parser.add_argument("--update-existing", action="store_true",
                        help="update the name when the email is already stored")
    parser.add_argument("--show", action="store_true", help="print the users table afterwards")
    args = parser.parse_args(argv)

    if not args.csv.is_file():
        parser.error(f"{args.csv} does not exist")
    rejects_path = args.csv.with_name(args.csv.stem + "_rejects.csv")
    try:
        r = import_csv(args.csv, args.db, args.update_existing, rejects_path)
    except (ValueError, csv.Error, UnicodeDecodeError) as err:
        print(f"Import failed, nothing was written: {err}", file=sys.stderr)
        return 1

    print(f"Rows read:            {r.read}")
    print(f"Inserted:             {r.inserted}")
    if args.update_existing:
        print(f"Updated:              {r.updated}")
    print(f"Already in database:  {r.already_in_db}")
    print(f"Duplicates in file:   {r.duplicates_in_file}")
    print(f"Rejected:             {len(r.rejected)}")
    for line_no, _, reason in r.rejected:
        print(f"  line {line_no}: {reason}")
    if r.rejected:
        print(f"Rejected rows written to {rejects_path}")

    if args.show:
        conn = sqlite3.connect(args.db)
        rows = conn.execute("SELECT id, name, email FROM users ORDER BY id").fetchall()
        conn.close()
        print()
        for row in rows:
            print(f"{row[0]:>4}  {row[1]:<28} {row[2]}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
