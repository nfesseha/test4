from base64 import b64decode
from datetime import timedelta
from xml.etree import ElementTree

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.database import Base, get_db
from app.main import app
from app.models import EquipmentCategory, EquipmentType, EquipmentUnit, Laboratory, LaboratoryTechnician, Student, StudyProgram, User
from app.routers import campus_today
from app.security import create_token


@pytest.fixture
def booking_client(tmp_path):
    engine = create_engine(f"sqlite:///{tmp_path / 'workflow.db'}")
    Base.metadata.create_all(engine)
    roles = {1: "manager", 2: "laboratory_technician", 3: "maintenance_technician", 4: "student", 5: "student"}
    with Session(engine) as db:
        db.add_all(
            User(user_id=key, email=f"user{key}@example.com", role=role, password_hash="unused")
            for key, role in roles.items()
        )
        db.add_all([
            EquipmentCategory(category_id=1, name="Electronics"),
            Laboratory(laboratory_id=1, name="Teaching Lab"),
            StudyProgram(study_program_id=1, name="Engineering", degree_level="bachelor"),
        ])
        db.flush()
        db.add(EquipmentType(type_id=1, category_id=1, name="Oscilloscope", model_number="OSC-1"))
        db.flush()
        db.add(EquipmentUnit(unit_id=1, type_id=1, laboratory_id=1))
        db.add_all([
            Student(student_id=40, user_id=4, first_name="Ada", last_name="Example",
                    matriculation_number="M40", study_program_id=1),
            Student(student_id=50, user_id=5, first_name="Sam", last_name="Example",
                    matriculation_number="M50", study_program_id=1),
            LaboratoryTechnician(user_id=2, employee_number="T2", first_name="Linus",
                                 last_name="Tech", laboratory_id=1),
        ])
        db.commit()

    def isolated_db():
        with Session(engine, expire_on_commit=False, autoflush=False) as db:
            yield db

    app.dependency_overrides[get_db] = isolated_db
    try:
        headers = {key: {"Authorization": f"Bearer {create_token(key)}"} for key in roles}
        with TestClient(app) as client:
            yield client, headers
    finally:
        app.dependency_overrides.pop(get_db)
        engine.dispose()


def test_reservations_carry_names_and_cancelling_a_pending_request_preserves_the_approved_hold(booking_client):
    client, headers = booking_client
    today = campus_today()
    request = {
        "unit_id": 1,
        "pickup_date": today.isoformat(),
        "planned_return_at": (today + timedelta(days=3)).isoformat(),
    }
    assert client.get("/students", headers=headers[4]).status_code == 403
    students = client.get("/students", headers=headers[2]).json()
    assert students[0]["name"] == "Ada Example"
    assert students[0]["student_id"] == 40
    assert client.post("/reservations", headers=headers[4], json={
        **request, "pickup_date": (today - timedelta(days=1)).isoformat(),
    }).status_code == 400

    first = client.post("/reservations", headers=headers[2], json={**request, "student_id": 40})
    assert first.status_code == 200, first.text
    assert first.json()["equipment_name"] == "Oscilloscope"
    assert first.json()["laboratory_name"] == "Teaching Lab"
    assert first.json()["student_name"] == "Ada Example"
    reservation_id = first.json()["reservation_id"]
    assert client.post("/reservations", headers=headers[4], json=request).status_code == 409
    second = client.post("/reservations", headers=headers[5], json=request).json()
    assert client.get(f"/reservations/{reservation_id}", headers=headers[5]).status_code == 404
    label_endpoint = f"/reservations/{reservation_id}/qr-label"
    label = client.post(label_endpoint, headers=headers[4]).raise_for_status().json()
    assert label["payload"] == f"Reservation: {reservation_id}"
    assert ElementTree.fromstring(b64decode(label["svg"])).tag.endswith("}svg")
    assert client.post(label_endpoint, headers=headers[5]).status_code == 404
    assert client.post(label_endpoint, headers=headers[2]).status_code == 403
    lookup = {"reservation_id": reservation_id, "limit": 1}
    matches = client.get("/reservations", params=lookup, headers=headers[2]).raise_for_status().json()
    assert [row["reservation_id"] for row in matches["items"]] == [reservation_id]
    assert not matches["has_more"]
    assert client.get("/reservations", params=lookup, headers=headers[5]).json()["items"] == []

    assert client.patch(
        f"/reservations/{reservation_id}/decision", headers=headers[1], params={"decision": "approved"}
    ).status_code == 403
    decision = client.patch(f"/reservations/{reservation_id}/decision", headers=headers[2], params={"decision": "approved"})
    assert decision.status_code == 200
    decision_details = client.get(f"/reservations/{reservation_id}", headers=headers[4]).json()
    assert decision_details["decided_by_name"] == "Linus Tech"
    assert decision_details["decided_at"] is not None
    assert client.delete(f"/reservations/{second['reservation_id']}", headers=headers[5]).status_code == 200
    unit = client.get("/equipment-units/1", headers=headers[2]).json()
    assert unit["equipment_name"] == "Oscilloscope"
    assert unit["status"] == "reserved"
    assert client.patch("/equipment-units/1/retire", headers=headers[1]).status_code == 409
    assert client.get("/reservations", headers=headers[4]).json()[0]["student_name"] == "Ada Example"


def test_damage_return_repair_fine_and_restock_keep_related_records_consistent(booking_client):
    client, headers = booking_client
    today = campus_today()
    booking = client.post("/reservations", headers=headers[4], json={
        "unit_id": 1, "pickup_date": today.isoformat(), "planned_return_at": (today + timedelta(days=3)).isoformat(),
    }).json()["reservation_id"]
    client.patch(f"/reservations/{booking}/decision", headers=headers[2], params={"decision": "approved"}).raise_for_status()
    loan = client.post(f"/loans/issue/{booking}", headers=headers[2]).json()["loan_id"]
    assert client.get(f"/loans/{loan}", headers=headers[5]).status_code == 404
    assert client.get("/loans", headers=headers[2], params={"unit_id": 1, "active_only": True}).json()[0]["student_name"] == "Ada Example"

    report = {"damage_description": "Probe connector broke"}
    assert client.post(f"/loans/{loan}/damage", headers=headers[5], json=report).status_code == 404
    ticket = client.post(f"/loans/{loan}/damage", headers=headers[4], json=report).json()["repair_ticket_id"]
    assert client.post(f"/loans/{loan}/damage", headers=headers[4], json=report).status_code == 409
    assert client.patch(f"/repair-tickets/{ticket}/repaired", headers=headers[3]).status_code == 409

    returned = client.post(f"/loans/{loan}/return", headers=headers[2], json={"return_condition": "damaged"})
    assert returned.json()["equipment_status"] == "in_repair"
    assert client.get("/loans", headers=headers[2], params={"unit_id": 1, "active_only": True}).json() == []
    assert client.post(f"/loans/{loan}/return", headers=headers[2], json={"return_condition": "good"}).status_code == 404
    repairs = client.get("/repair-tickets", headers=headers[3]).json()
    assert len(repairs) == 1
    assert repairs[0]["equipment_name"] == "Oscilloscope"
    assert client.get(f"/repair-tickets/{ticket}", headers=headers[3]).json()["laboratory_name"] == "Teaching Lab"
    client.patch(f"/repair-tickets/{ticket}/repaired", headers=headers[3]).raise_for_status()
    assert client.patch(f"/repair-tickets/{ticket}/approve", headers=headers[3]).status_code == 403
    client.patch(f"/repair-tickets/{ticket}/approve", headers=headers[2]).raise_for_status()
    assert client.get("/equipment-units/1", headers=headers[2]).json()["status"] == "available"

    fines = client.get("/fines", headers=headers[4]).json()
    assert len(fines) == 1
    fine = fines[0]["fine_id"]
    assert fines[0]["amount"] == 15.0
    assert fines[0]["type"] == "damage"
    assert fines[0]["equipment_name"] == "Oscilloscope"
    assert returned.json()["fines_created"] == [{"fine_id": fine, "type": "damage", "amount": 15.0}]
    assert client.post("/fines", headers=headers[2], json={"loan_id": loan, "type": "damage", "amount": 5}).status_code == 405
    history = client.get("/students/40/history", headers=headers[1])
    assert history.status_code == 200
    assert history.json()["reservations"][0]["equipment_name"] == "Oscilloscope"
    assert history.json()["loans"][0]["loan_id"] == loan
    assert history.json()["fines"][0]["fine_id"] == fine
    assert client.get("/students/40/history", headers=headers[4]).status_code == 403
    assert client.get("/students/40/history", headers=headers[3]).status_code == 403
    summary = "/fines/summary"
    assert client.get(summary, headers=headers[4]).status_code == 403
    assert client.get(summary, headers=headers[2]).status_code == 403
    assert client.get(summary, headers=headers[1]).json() == {
        "total": 1, "paid": 0, "unpaid": 1, "waived": 0, "collected": 0.0,
    }
    client.patch(f"/fines/{fine}/paid", headers=headers[2]).raise_for_status()
    assert client.get(summary, headers=headers[1]).json() == {
        "total": 1, "paid": 1, "unpaid": 0, "waived": 0, "collected": 15.0,
    }
    assert client.patch(f"/fines/{fine}/waive", headers=headers[1], params={"reason": "Resolved"}).status_code == 409
    assert client.get("/fines", headers=headers[5]).json() == []

    restock = client.post("/restock-requests", headers=headers[2], json={"type_id": 1, "requested_quantity": 2})
    restock.raise_for_status()
    key = restock.json()["restock_request_id"]
    assert client.get(f"/restock-requests/{key}", headers=headers[1]).json()["equipment_name"] == "Oscilloscope"
    client.patch(f"/restock-requests/{key}/decision", headers=headers[1], params={"decision": "approved"}).raise_for_status()
    assert client.get("/restock-requests", headers=headers[1]).json()[0]["status"] == "approved"
    before = len(client.get("/equipment-units", headers=headers[1]).json())
    assert client.patch(f"/restock-requests/{key}/fulfill", headers=headers[4]).status_code == 403
    fulfilled = client.patch(f"/restock-requests/{key}/fulfill", headers=headers[1])
    assert fulfilled.status_code == 200, fulfilled.text
    assert fulfilled.json()["quantity_added"] == 2
    assert fulfilled.json()["status"] == "fulfilled"
    after = len(client.get("/equipment-units", headers=headers[1]).json())
    assert after == before + 2
    assert client.patch(f"/restock-requests/{key}/fulfill", headers=headers[1]).status_code == 400


def test_late_return_creates_a_two_euro_per_day_fine(booking_client, monkeypatch):
    client, headers = booking_client
    today = campus_today()
    booking = client.post("/reservations", headers=headers[4], json={
        "unit_id": 1,
        "pickup_date": today.isoformat(),
        "planned_return_at": (today + timedelta(days=3)).isoformat(),
    }).json()["reservation_id"]
    client.patch(
        f"/reservations/{booking}/decision", headers=headers[2], params={"decision": "approved"}
    ).raise_for_status()
    loan = client.post(f"/loans/issue/{booking}", headers=headers[2]).json()["loan_id"]

    monkeypatch.setattr("app.routers.campus_today", lambda: today + timedelta(days=5))
    returned = client.post(
        f"/loans/{loan}/return", headers=headers[2], json={"return_condition": "good"}
    )
    assert returned.status_code == 200, returned.text
    assert returned.json()["fines_created"][0]["type"] == "late_return"
    assert returned.json()["fines_created"][0]["amount"] == 4.0
    fine = client.get("/fines", headers=headers[4]).json()[0]
    assert fine["amount"] == 4.0
    assert fine["reason"] == "Returned 2 day(s) late (€2.00 per day)"
    client.patch(f"/fines/{fine['fine_id']}/waive", headers=headers[1], params={"reason": "Waived in test"}).raise_for_status()
    assert client.get("/fines/summary", headers=headers[1]).json() == {
        "total": 1, "paid": 0, "unpaid": 0, "waived": 1, "collected": 0.0,
    }


def test_specifications_upload_is_manager_only_and_retains_previous_file_on_invalid_input(booking_client):
    client, headers = booking_client
    endpoint = "/equipment-types/1/specifications"
    valid = {"file": ("meter.json", b'{"accuracy": "0.5%", "outputs": [1, 2]}', "application/json")}
    assert client.post(endpoint, files=valid, headers=headers[2]).status_code == 403
    assert client.post(endpoint, files=valid, headers=headers[4]).status_code == 403
    assert client.post(endpoint, files=valid, headers=headers[1]).status_code == 200
    for name, content, status in (
        ("meter.txt", b"{}", 415),
        ("meter.json", b"[]", 422),
        ("meter.json", b'{"a":', 422),
        ("meter.json", b'{"a": NaN}', 422),
        ("meter.json", b'{"a": 1e500}', 422),
        ("meter.json", b" " * (1024 * 1024 + 1), 413),
    ):
        result = client.post(endpoint, headers=headers[1], files={"file": (name, content, "application/json")})
        assert result.status_code == status, result.text
    edit = client.patch("/equipment-types/1", headers=headers[1], json={
        "name": "Updated oscilloscope", "category_id": 1, "model_number": "OSC-1",
    })
    assert edit.status_code == 200
    details = client.get("/equipment-types/1", headers=headers[4]).raise_for_status().json()
    assert details["name"] == "Updated oscilloscope"
    assert details["specs"] == {"accuracy": "0.5%", "outputs": [1, 2]}


def test_role_permissions_match_their_workflows(booking_client):
    client, headers = booking_client

    assert client.get("/users", headers=headers[1]).status_code == 200
    assert client.get("/users", headers=headers[2]).status_code == 403
    assert client.get("/users", headers=headers[3]).status_code == 403
    assert client.get("/users", headers=headers[4]).status_code == 403

    assert client.get("/reservations", headers=headers[3]).status_code == 403
    assert client.get("/loans", headers=headers[3]).status_code == 403
    assert client.get("/fines", headers=headers[3]).status_code == 403
    assert client.get("/repair-tickets", headers=headers[3]).status_code == 200
    assert client.get("/repair-tickets", headers=headers[4]).status_code == 403


def test_new_accounts_always_require_a_password_change(booking_client):
    client, headers = booking_client
    response = client.post("/users", headers=headers[1], json={
        "email": "new.student@example.com",
        "password": "TemporaryPass123",
        "role": "student",
        "first_name": "Grace",
        "last_name": "Hopper",
        "employee_or_matriculation_number": "M60",
        "study_program_id": 1,
    })
    assert response.status_code == 200, response.text

    user_id = response.json()["user_id"]
    account = client.get(f"/users/{user_id}", headers=headers[1])
    assert account.status_code == 200
    assert account.json()["must_change_password"] is True


def test_setup_status_reports_whether_an_initial_manager_exists(booking_client):
    client, _ = booking_client
    response = client.get("/setup/status")
    assert response.status_code == 200
    assert response.json() == {"manager_exists": False}



def test_return_date_limit_and_future_pickup_cannot_be_issued_early(booking_client):
    client, headers = booking_client
    today = campus_today()
    base = {"unit_id": 1}

    same_day = client.post("/reservations", headers=headers[4], json={
        **base,
        "pickup_date": today.isoformat(),
        "planned_return_at": today.isoformat(),
    })
    assert same_day.status_code == 400

    too_long = client.post("/reservations", headers=headers[4], json={
        **base,
        "pickup_date": today.isoformat(),
        "planned_return_at": (today + timedelta(days=16)).isoformat(),
    })
    assert too_long.status_code == 400

    pickup = today + timedelta(days=1)
    future = client.post("/reservations", headers=headers[4], json={
        **base,
        "pickup_date": pickup.isoformat(),
        "planned_return_at": (pickup + timedelta(days=3)).isoformat(),
    })
    assert future.status_code == 200, future.text
    reservation_id = future.json()["reservation_id"]
    client.patch(
        f"/reservations/{reservation_id}/decision",
        headers=headers[2],
        params={"decision": "approved"},
    ).raise_for_status()
    early_issue = client.post(f"/loans/issue/{reservation_id}", headers=headers[1])
    assert early_issue.status_code == 400


def test_uncollected_reservations_expire_after_the_pickup_date(booking_client, monkeypatch):
    client, headers = booking_client
    today = campus_today()
    response = client.post("/reservations", headers=headers[4], json={
        "unit_id": 1,
        "pickup_date": today.isoformat(),
        "planned_return_at": (today + timedelta(days=3)).isoformat(),
    })
    assert response.status_code == 200, response.text
    reservation_id = response.json()["reservation_id"]

    from app import routers
    monkeypatch.setattr(routers, "campus_today", lambda: today + timedelta(days=1))
    records = client.get("/reservations", headers=headers[2]).json()
    expired = next(row for row in records if row["reservation_id"] == reservation_id)
    assert expired["status"] == "expired"
    assert expired["expiration_reason"] == "late pickup"



def test_student_profile_photo_upload_persists_the_new_path(booking_client, monkeypatch, tmp_path):
    from pathlib import Path
    from app import routers

    client, headers = booking_client
    photo_file = (
        Path(__file__).parents[1]
        / "sample_datas" / "pictures" / "profiles" / "demo-profile-01.png"
    )
    monkeypatch.setattr(routers, "PROFILE_UPLOAD_DIR", tmp_path / "profiles")

    response = client.post(
        "/profile/photo",
        headers=headers[4],
        files={"photo": (photo_file.name, photo_file.read_bytes(), "image/png")},
    )
    assert response.status_code == 200, response.text
    photo_path = response.json()["photo_path"]
    profile = client.get("/profile", headers=headers[4]).json()
    assert profile["details"]["photo_path"] == photo_path
    assert (tmp_path / "profiles" / Path(photo_path).name).is_file()


def test_paginated_inventory_filters_and_dashboard_preserve_student_scope(booking_client):
    client, headers = booking_client
    manager, ada, sam = headers[1], headers[4], headers[5]
    second_lab = client.post("/laboratories", headers=manager, json={"name": "Second Lab"}).raise_for_status().json()
    lab_id = second_lab["laboratory_id"]
    second_unit = client.post("/equipment-units", headers=manager, json={
        "type_id": 1, "laboratory_id": lab_id, "storage_location": "Shelf B",
    }).raise_for_status().json()["unit_id"]

    legacy = client.get("/equipment-units", headers=manager).raise_for_status().json()
    first = client.get("/equipment-units", headers=manager, params={"limit": 1}).raise_for_status().json()
    second = client.get("/equipment-units", headers=manager, params={"limit": 1, "offset": 1}).raise_for_status().json()
    assert first["items"] + second["items"] == legacy
    assert (first["has_more"], second["has_more"]) == (True, False)
    assert client.get("/equipment-units", headers=manager, params={"limit": 101}).status_code == 422

    catalogue = {"laboratory_id": lab_id, "unit_status": "available", "q": "OSC"}
    student_item = client.get("/equipment-catalogue", headers=ada, params=catalogue).raise_for_status().json()["items"][0]
    staff_item = client.get("/equipment-catalogue", headers=manager, params=catalogue).raise_for_status().json()["items"][0]
    assert (student_item["total"], student_item["available"], student_item["first_lab"]) == (1, 1, "Second Lab")
    assert staff_item["total"] == 2

    request = {
        "pickup_date": (campus_today() + timedelta(days=1)).isoformat(),
        "planned_return_at": (campus_today() + timedelta(days=2)).isoformat(),
    }
    booking = client.post("/reservations", headers=ada, json={**request, "unit_id": 1}).raise_for_status().json()
    client.post("/reservations", headers=sam, json={**request, "unit_id": second_unit}).raise_for_status()
    payload = client.get("/dashboard/summary", headers=ada).raise_for_status().json()
    assert payload["metrics"]["equipment"] == 2
    assert payload["metrics"]["pending"] == 1
    assert [row["reservation_id"] for row in payload["queue"]] == [booking["reservation_id"]]
    assert client.get("/dashboard/summary", headers=manager).json()["metrics"]["pending"] == 2
    assert client.get("/dashboard/summary", headers=headers[3]).json()["featured"] == []

    first = client.get("/reservations", headers=manager, params={"limit": 1}).raise_for_status().json()
    second = client.get("/reservations", headers=manager, params={
        "limit": 1, "before": first["next_before"],
    }).raise_for_status().json()
    assert second["items"][0]["reservation_id"] == booking["reservation_id"]
    assert not second["has_more"]
    assert client.get("/reservations", headers=ada, params={"limit": 1, "q": "Sam"}).json()["items"] == []
    history = client.get("/students/40/history", headers=headers[2], params={
        "limit": 1, "section": "reservations",
    }).raise_for_status().json()
    assert history["items"][0]["student_name"] == "Ada Example"


def test_paginated_directories_and_audit_keep_search_and_permissions(booking_client):
    client, headers = booking_client
    manager, technician, student = headers[1], headers[2], headers[4]
    accounts = client.get("/users", headers=manager, params={
        "limit": 1, "q": "Linus Tech", "role": "laboratory_technician",
    }).raise_for_status().json()
    assert accounts["items"][0]["laboratory_name"] == "Teaching Lab"
    assert client.get("/users", headers=technician, params={"limit": 1}).status_code == 403
    assert client.get("/students", headers=student, params={"limit": 1}).status_code == 403

    for name in ("Test category one", "Test category two"):
        client.post("/categories", headers=manager, json={"name": name}).raise_for_status()
    audit = client.get("/audit-logs", headers=manager, params={
        "limit": 1, "q": "category", "facets": True,
    }).raise_for_status().json()
    next_audit = client.get("/audit-logs", headers=manager, params={
        "limit": 1, "q": "category", "before": audit["next_before"],
    }).raise_for_status().json()
    assert len(audit["items"]) == len(next_audit["items"]) == 1
    assert audit["items"][0]["audit_log_id"] > next_audit["items"][0]["audit_log_id"]
    assert audit["items"][0]["entity"] in audit["entities"]
    assert client.get("/audit-logs", headers=student, params={"limit": 1}).status_code == 403


def test_dashboard_expiry_releases_only_overdue_approved_stock(booking_client, monkeypatch):
    from app import routers

    client, headers = booking_client
    manager, staff, student = headers[1], headers[2], headers[4]
    today = campus_today()
    future_unit = client.post("/equipment-units", headers=manager, json={
        "type_id": 1, "laboratory_id": 1,
    }).raise_for_status().json()["unit_id"]

    for unit_id, pickup in ((1, today), (future_unit, today + timedelta(days=2))):
        booking = client.post("/reservations", headers=student, json={
            "unit_id": unit_id, "pickup_date": pickup.isoformat(),
            "planned_return_at": (pickup + timedelta(days=1)).isoformat(),
        }).raise_for_status().json()
        client.patch(
            f"/reservations/{booking['reservation_id']}/decision", headers=staff,
            params={"decision": "approved"},
        ).raise_for_status()

    monkeypatch.setattr(routers, "campus_today", lambda: today + timedelta(days=1))
    summary = client.get("/dashboard/summary", headers=student).raise_for_status().json()
    assert summary["inventory"] == {"available": 1, "reserved": 1}
    assert [row["unit_id"] for row in summary["queue"]] == [future_unit]
    assert client.get("/equipment-units/1", headers=manager).json()["status"] == "available"
