import csv
import json
from collections import Counter
from pathlib import Path


DATA = Path(__file__).parents[1] / "sample_datas"
PICTURES = DATA / "pictures"


def read_csv(name):
    with (DATA / name).open(encoding="utf-8-sig", newline="") as file:
        return list(csv.DictReader(file))


def test_sample_data_references_are_consistent():
    categories = {row["name"] for row in read_csv("categories.csv")}
    laboratory_rows = read_csv("laboratories.csv")
    laboratories = {row["name"] for row in laboratory_rows}
    programs = {row["name"] for row in read_csv("study_programs.csv")}
    equipment_types = json.loads((DATA / "equipment_types.json").read_text(encoding="utf-8"))
    equipment_units = read_csv("equipment_units.csv")
    users = json.loads((DATA / "users.json").read_text(encoding="utf-8"))

    models = {item["model_number"] for item in equipment_types}
    assert len(models) == len(equipment_types)
    assert len(equipment_types) >= 80
    assert len(equipment_units) >= 200
    assert len(categories) >= 20
    assert laboratories and len(laboratories) == len(laboratory_rows)

    for item in equipment_types:
        assert item["category"] in categories
        filename = item.get("image_filename")
        if filename:
            assert (PICTURES / "equipment" / filename).is_file()

    for unit in equipment_units:
        assert unit["model_number"] in models
        assert unit["laboratory"] in laboratories

    emails = [user["email"] for user in users]
    assert len(emails) == len(set(emails))
    assert len(users) >= 90
    assert len({user["password"] for user in users}) == 1

    roles = Counter(user["role"] for user in users)
    assert roles == {
        "student": 80,
        "laboratory_technician": 12,
        "maintenance_technician": 4,
    }

    for user in users:
        expected_email = (
            f"{user['first_name']}.{user['last_name']}".lower()
        )
        assert user["email"].split("@", 1)[0] == expected_email
        if user["role"] == "student":
            assert user["study_program"] in programs
        else:
            assert user["laboratory"] in laboratories
        filename = user.get("photo_filename")
        if filename:
            assert (PICTURES / "profiles" / filename).is_file()
