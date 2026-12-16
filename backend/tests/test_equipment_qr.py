from base64 import b64decode
from datetime import date, timedelta
from uuid import uuid4
from xml.etree import ElementTree

from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.database import Base, get_db
from app.main import app
from app.models import EquipmentCategory, EquipmentType, EquipmentUnit, Laboratory, Student, StudyProgram, User
from app.security import create_token


def test_equipment_qr_lookup_returns_current_status_and_printing_requires_staff(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'qr-test.db'}")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add_all([
            User(user_id=1, email="manager@example.com", role="manager", password_hash="unused"),
            User(user_id=2, email="student@example.com", role="student", password_hash="unused"),
            EquipmentCategory(category_id=1, name="Measurement"),
            Laboratory(laboratory_id=1, name="Electronics"),
            StudyProgram(study_program_id=1, name="Engineering", degree_level="bachelor"),
        ])
        db.commit()
        db.add(EquipmentType(type_id=1, category_id=1, name="Meter", model_number="TEST-1"))
        db.commit()
        db.add_all([
            EquipmentUnit(unit_id=42, type_id=1, laboratory_id=1),
            Student(user_id=2, matriculation_number="TEST-2", first_name="Preview",
                    last_name="Student", study_program_id=1),
        ])
        db.commit()

    def isolated_db():
        with Session(engine) as db:
            yield db

    app.dependency_overrides[get_db] = isolated_db
    try:
        with TestClient(app) as client:
            manager = {"Authorization": f"Bearer {create_token(1)}"}
            student = {"Authorization": f"Bearer {create_token(2)}"}
            url = "/equipment-units/42/qr-label"
            data = {"frontend_url": "http://localhost:8080/"}
            first = client.post(url, json=data, headers=manager)
            assert first.status_code == 200
            assert client.post(url, json=data, headers=manager).json() == first.json()
            assert ElementTree.fromstring(b64decode(first.json()["svg"])).tag.endswith("}svg")

            printed = client.post(url, headers=manager).raise_for_status().json()
            assert printed["payload"] == "Equipment: 42"
            assert printed["svg"] != first.json()["svg"]
            assert printed["label_id"] == first.json()["label_id"]
            assert client.post(url, headers=student).status_code == 403

            lookup = f"/equipment/qr/{first.json()['label_id']}"
            available = {"unit_id": 42, "status": "available", "can_request": True}
            assert client.get(lookup, headers=manager).json() == available
            assert client.get(lookup, headers=student).json() == available
            details = client.get(lookup, headers=student, params={"include_details": True}).json()
            assert details["unit"]["equipment_name"] == "Meter"
            assert details["unit"]["laboratory_name"] == "Electronics"
            assert client.get(lookup).status_code in (401, 403)
            pickup = date.today() + timedelta(days=1)
            booking = client.post("/reservations", headers=student, json={
                "unit_id": available["unit_id"],
                "pickup_date": pickup.isoformat(),
                "planned_return_at": (pickup + timedelta(days=1)).isoformat(),
            })
            assert booking.status_code == 200, booking.text
            reservations = client.get("/reservations", headers=student).json()
            assert [(item["unit_id"], item["status"]) for item in reservations] == [(42, "pending")]


            for status in ("on_loan", "in_repair"):
                with Session(engine) as db:
                    db.get(EquipmentUnit, 42).status = status
                    db.commit()
                assert client.get(lookup, headers=student).json() == {
                    "unit_id": 42, "status": status, "can_request": False,
                }
            assert client.post(url, json=data, headers=student).status_code == 403
            assert client.get(f"/equipment/qr/{uuid4()}", headers=manager).status_code == 404
    finally:
        app.dependency_overrides.pop(get_db)
        engine.dispose()
