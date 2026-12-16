"""Load the demonstration data through the running FastAPI application.

Run from backend/: uv run python ingest.py
"""
import csv
import json
import mimetypes
import os
from datetime import datetime, timedelta
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from getpass import getpass
from zoneinfo import ZoneInfo

from app import config

BASE = os.getenv("API_URL", "http://127.0.0.1:8000").rstrip("/")
DATA = Path(__file__).parent / "sample_datas"
PICTURES = DATA / "pictures"


def request(method, path, token=None, data=None, image=None, extra_headers=None):
    headers = dict(extra_headers or {})
    if token:
        headers["Authorization"] = f"Bearer {token}"

    if image:
        boundary = "----sample-data-boundary"
        filename = image.name
        content_type = mimetypes.guess_type(filename)[0] or "application/octet-stream"
        body = (
            f"--{boundary}\r\n"
            f'Content-Disposition: form-data; name="photo"; filename="{filename}"\r\n'
            f"Content-Type: {content_type}\r\n\r\n"
        ).encode() + image.read_bytes() + f"\r\n--{boundary}--\r\n".encode()
        headers["Content-Type"] = f"multipart/form-data; boundary={boundary}"
    elif data is not None:
        body = json.dumps(data).encode()
        headers["Content-Type"] = "application/json"
    else:
        body = None

    req = Request(BASE + path, data=body, headers=headers, method=method)
    try:
        with urlopen(req) as response:
            payload = response.read()
            return json.loads(payload) if payload else None
    except HTTPError as error:
        detail = error.read().decode(errors="replace")
        raise RuntimeError(f"{method} {path} failed ({error.code}): {detail}") from error
    except URLError as error:
        raise RuntimeError(f"Cannot reach {BASE}. Start the backend first.") from error


def login(email, password):
    result = request("POST", "/auth/login", data={"email": email, "password": password})
    token = result["access_token"]
    return token


def rows(filename):
    with (DATA / filename).open(encoding="utf-8-sig", newline="") as file:
        return list(csv.DictReader(file))


def records(filename):
    return json.loads((DATA / filename).read_text(encoding="utf-8"))


def find(items, field, value):
    return next((item for item in items if item[field] == value), None)


def upload_picture(token, endpoint, filename, folder):
    if not filename:
        return
    path = PICTURES / folder / filename
    if not path.is_file():
        print(f"  Picture missing, skipped: {path.relative_to(DATA)}")
        return
    request("POST", endpoint, token, image=path)


def main(manager_email=None, manager_password=None):
    """Create the first manager when needed, then import using that manager's authorization."""
    print(f"Using API: {BASE}")
    status = request("GET", "/setup/status")
    if not status["manager_exists"]:
        setup_secret = os.getenv("MANAGER_SETUP_SECRET")
        if not setup_secret:
            raise RuntimeError("Set MANAGER_SETUP_SECRET in backend/.env before the first import.")
        email = "manager@demo.example"
        password = "ManagerPass123!"
        request("POST", "/setup/manager", data={
            "email": email,
            "password": password,
            "role": "manager",
            "first_name": "Alex",
            "last_name": "Morgan",
            "employee_or_matriculation_number": "MGR-2026-001",
        }, extra_headers={"X-Setup-Secret": setup_secret})
        manager_token = login(email, password)
        print(f"Created the first manager: {email} / {password}")
    else:
        email = manager_email or input("Manager email: ").strip()
        password = manager_password if manager_password is not None else getpass("Manager password: ")
        manager_token = login(email, password)

    # Reference data
    for row in rows("laboratories.csv"):
        existing = find(request("GET", "/laboratories", manager_token), "name", row["name"])
        if not existing:
            request("POST", "/laboratories", manager_token, {
                "name": row["name"], "location": row["location"] or None
            })

    for row in rows("study_programs.csv"):
        existing = find(request("GET", "/study-programs", manager_token), "name", row["name"])
        if not existing:
            request("POST", "/study-programs", manager_token, row)

    for row in rows("categories.csv"):
        existing = find(request("GET", "/categories", manager_token), "name", row["name"])
        if not existing:
            request("POST", "/categories", manager_token, row)

    categories = request("GET", "/categories", manager_token)
    laboratories = request("GET", "/laboratories", manager_token)
    programs = request("GET", "/study-programs", manager_token)
    equipment_types = request("GET", "/equipment-types", manager_token)
    equipment_units = request("GET", "/equipment-units", manager_token)

    # Equipment catalogue and physical units
    for row in records("equipment_types.json"):
        existing_type = find(equipment_types, "model_number", row["model_number"])
        if existing_type:
            if not existing_type.get("image_path") and row.get("image_filename"):
                upload_picture(manager_token, f"/equipment-types/{existing_type['type_id']}/image",
                               row["image_filename"], "equipment")
            continue
        category = find(categories, "name", row["category"])
        if not category:
            raise ValueError(f"Unknown category: {row['category']}")
        payload = {key: row[key] for key in (
            "name", "manufacturer", "model_number", "description", "specs"
        ) if row.get(key) is not None}
        # Optional settings are only sent when the sample data provides a value.
        # If omitted, Pydantic applies the schema defaults (7 days / no training).
        for key in ("default_loan_days", "requires_training"):
            if row.get(key) is not None:
                payload[key] = row[key]
        payload["category_id"] = category["category_id"]
        created = request("POST", "/equipment-types", manager_token, payload)
        upload_picture(manager_token, f"/equipment-types/{created['type_id']}/image",
                       row.get("image_filename"), "equipment")
        equipment_types.append(created)

    existing_unit_keys = {
        (
            unit["type_id"],
            unit["laboratory_id"],
            unit.get("storage_location"),
        )
        for unit in equipment_units
    }
    for row in rows("equipment_units.csv"):
        equipment_type = find(equipment_types, "model_number", row["model_number"])
        laboratory = find(laboratories, "name", row["laboratory"])
        if not equipment_type or not laboratory:
            raise ValueError(f"Unknown model or laboratory in equipment_units.csv: {row}")
        unit_key = (
            equipment_type["type_id"],
            laboratory["laboratory_id"],
            row["storage_location"] or None,
        )
        if unit_key not in existing_unit_keys:
            created = request("POST", "/equipment-units", manager_token, {
                "type_id": equipment_type["type_id"],
                "laboratory_id": laboratory["laboratory_id"],
                "storage_location": row["storage_location"] or None,
                "condition": row["condition"],
                "purchase_date": row["purchase_date"],
                "warranty_until": row["warranty_until"],
            })
            equipment_units.append(created)
            existing_unit_keys.add(unit_key)

    # Users and role-specific profiles
    users = records("users.json")
    for row in users:
        current = request("GET", "/users", manager_token)
        if find(current, "email", row["email"]):
            continue
        payload = {
            "email": row["email"],
            "password": row["password"],
            "role": row["role"],
            "first_name": row["first_name"],
            "last_name": row["last_name"],
            "employee_or_matriculation_number": row.get("employee_number") or row.get("matriculation_number"),
        }
        if row["role"] in ("laboratory_technician", "maintenance_technician"):
            lab = find(laboratories, "name", row["laboratory"])
            payload["laboratory_id"] = lab["laboratory_id"]
        elif row["role"] == "student":
            program = find(programs, "name", row["study_program"])
            payload["study_program_id"] = program["study_program_id"]
        created = request("POST", "/users", manager_token, payload)
    # Upload profile photos while authenticated as each account owner.
    for row in users:
        if row.get("photo_filename"):
            image = PICTURES / "profiles" / row["photo_filename"]
            if image.is_file():
                token = login(row["email"], row["password"])
                profile = request("GET", "/profile", token)
                if not profile.get("details", {}).get("photo_path"):
                    request("POST", "/profile/photo", token, image=image)
            else:
                print(f"  Picture missing, skipped: profiles/{row['photo_filename']}")

    # Create one realistic example of each workflow through its normal API actions.
    lab_tech = next(row for row in users if row["role"] == "laboratory_technician")
    maintenance_tech = next(row for row in users if row["role"] == "maintenance_technician")
    student = next(row for row in users if row["role"] == "student")
    lab_token = login(lab_tech["email"], lab_tech["password"])
    maintenance_token = login(maintenance_tech["email"], maintenance_tech["password"])
    student_token = login(student["email"], student["password"])
    student_profile = request("GET", "/profile", student_token)["details"]
    units = request("GET", "/equipment-units", manager_token)
    reservations = request("GET", "/reservations", manager_token)

    loan_unit = next(unit for unit in units
                     if unit["storage_location"] == "Cabinet E1")
    existing_reservation = next((item for item in reservations
                                 if item["unit_id"] == loan_unit["unit_id"]
                                 and item["student_id"] == student_profile["student_id"]), None)
    if not existing_reservation:
        pickup_date = datetime.now(ZoneInfo("Europe/Berlin")).date()
        reservation = request("POST", "/reservations", manager_token, {
            "unit_id": loan_unit["unit_id"],
            "student_id": student_profile["student_id"],
            "pickup_date": pickup_date.isoformat(),
            "planned_return_at": (pickup_date + timedelta(days=3)).isoformat(),
        })
        request("PATCH", f"/reservations/{reservation['reservation_id']}/decision?decision=approved", lab_token)
        loan = request("POST", f"/loans/issue/{reservation['reservation_id']}", manager_token)
        request("POST", f"/loans/{loan['loan_id']}/return", manager_token, {
            "return_condition": "damaged", "notes": "Sample damage reported during equipment return."
        })
        request("POST", "/fines", manager_token, {
            "loan_id": loan["loan_id"], "type": "damage", "amount": 5.0,
            "reason": "Demonstration damage charge."
        })

    repair_tickets = request("GET", "/repair-tickets", manager_token)
    ticket = next((item for item in repair_tickets
                   if item.get("loan_id") and item["damage_description"] == "Sample damage reported during equipment return."), None)
    if ticket and ticket["status"] == "pending":
        request("PATCH", f"/repair-tickets/{ticket['repair_ticket_id']}/repaired", maintenance_token)
        request("PATCH", f"/repair-tickets/{ticket['repair_ticket_id']}/approve", manager_token)

    equipment_type = find(equipment_types, "model_number", "DS1054Z")
    restock_requests = request("GET", "/restock-requests", manager_token)
    restock = next((item for item in restock_requests
                    if item["type_id"] == equipment_type["type_id"]
                    and item.get("note") == "Sample restock request."), None)
    if not restock:
        restock = request("POST", "/restock-requests", lab_token, {
            "type_id": equipment_type["type_id"],
            "requested_quantity": 1,
            "note": "Sample restock request."
        })
        request("PATCH", f"/restock-requests/{restock['restock_request_id']}/decision?decision=approved",
                manager_token)

    print("Sample data imported through the API, including example reservation, loan, fine, repair and restock workflows.")
    print("Audit log entries were generated automatically by the API actions.")


if __name__ == "__main__":
    main()
