import sqlite3
from pathlib import Path

import import_users as iu

DATA = Path(__file__).resolve().parents[1] / "assignment-1" / "csv_import" / "data" / "users.csv"


def test_sample_file(tmp_path):
    db = tmp_path / "u.db"
    r = iu.import_csv(DATA, db, rejects_path=tmp_path / "rej.csv")
    assert r.read == 14
    assert r.inserted == 9
    assert r.duplicates_in_file == 1
    reasons = sorted(reason for _, _, reason in r.rejected)
    assert reasons == ["invalid email", "invalid email", "missing email", "missing name"]
    conn = sqlite3.connect(db)
    assert conn.execute("SELECT name, email FROM users WHERE email LIKE 'kabir%'").fetchone() == (
        "Kabir Mehta", "kabir.mehta@example.com")
    # the injection-looking name is stored as plain text and the table still exists
    assert conn.execute("SELECT COUNT(*) FROM users WHERE name LIKE 'Robert%'").fetchone()[0] == 1
    assert (tmp_path / "rej.csv").read_text().count("\n") == 5


def test_second_run_adds_nothing(tmp_path):
    db = tmp_path / "u.db"
    iu.import_csv(DATA, db)
    r = iu.import_csv(DATA, db)
    assert r.inserted == 0 and r.already_in_db == 9


def test_update_existing(tmp_path):
    db = tmp_path / "u.db"
    iu.import_csv(DATA, db)
    f = tmp_path / "new.csv"
    f.write_text("email,name\naarav.sharma@example.com,Aarav S. Sharma\nnew.person@example.com,New Person\n")
    r = iu.import_csv(f, db, update_existing=True)
    assert (r.inserted, r.updated, r.already_in_db) == (1, 1, 0)


def test_missing_column(tmp_path):
    f = tmp_path / "bad.csv"
    f.write_text("name,phone\nA,123\n")
    try:
        iu.import_csv(f, tmp_path / "u.db")
    except ValueError as err:
        assert "email" in str(err)
    else:
        raise AssertionError("expected ValueError")


def test_email_rules():
    assert iu.clean_row({"name": "A", "email": " A.B@Example.COM "}) == ("A", "a.b@example.com")
    for bad in ["a@b", "a@@b.com", "a b@c.com", "a..b@c.com", "@c.com"]:
        assert iu.clean_row({"name": "A", "email": bad}) == "invalid email"
