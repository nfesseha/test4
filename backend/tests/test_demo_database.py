from contextlib import closing
import csv
import json
from pathlib import Path
import sqlite3
from urllib.parse import unquote

from app.database import DEMO_DATABASE, initialize_demo_database
from app.security import verify_password


def test_snapshot_contains_only_complete_demo_data():
    source = DEMO_DATABASE.parent
    expected_accounts = {
        row["email"]: row["role"]
        for row in json.loads((source / "users.json").read_text(encoding="utf-8"))
    }
    expected_accounts["manager@demo.example"] = "manager"
    with (source / "equipment_units.csv").open(encoding="utf-8-sig", newline="") as stream:
        units = sum(1 for _ in csv.DictReader(stream))

    with closing(sqlite3.connect(DEMO_DATABASE.as_uri() + "?mode=ro", uri=True)) as db:
        assert db.execute("PRAGMA quick_check").fetchone() == ("ok",)
        assert not db.execute("PRAGMA foreign_key_check").fetchall()
        assert dict(db.execute("SELECT email, role FROM users")) == expected_accounts
        assert db.execute("SELECT count(*) FROM equipment_units").fetchone() == (units,)
        assert db.execute("SELECT count(*) FROM reservations WHERE status = 'fulfilled'").fetchone() == (1,)
        assert db.execute("SELECT count(*) FROM fines").fetchone() == (1,)

        manager_hash, = db.execute(
            "SELECT password_hash FROM users WHERE email = ?", ("manager@demo.example",)
        ).fetchone()
        assert verify_password("ManagerPass123!", manager_hash)

        pictures = source / "pictures"
        for table, field in (
            ("equipment_types", "image_path"),
            ("students", "photo_path"),
            ("laboratory_technicians", "photo_path"),
            ("maintenance_technicians", "photo_path"),
        ):
            references = db.execute(f"SELECT {field} FROM {table} WHERE {field} IS NOT NULL").fetchall()
            assert references
            for reference, in references:
                assert reference.startswith("/demo-media/")
                file = (pictures / Path(unquote(reference.removeprefix("/demo-media/")))).resolve()
                assert file.is_relative_to(pictures) and file.is_file()


def test_first_start_copies_fixture_and_later_starts_keep_local_changes(tmp_path):
    destination = tmp_path / "booking.db"
    initialize_demo_database(destination)
    assert destination.read_bytes() == DEMO_DATABASE.read_bytes()
    with closing(sqlite3.connect(destination)) as db:
        db.execute("CREATE TABLE local_note (message TEXT)")
        db.execute("INSERT INTO local_note VALUES ('keep this')")
        db.commit()

    initialize_demo_database(destination)
    with closing(sqlite3.connect(destination)) as db:
        assert db.execute("SELECT message FROM local_note").fetchone() == ("keep this",)
    assert not list(tmp_path.glob(".booking-*.db"))
