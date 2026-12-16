from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import inspect, text
from sqlalchemy.exc import IntegrityError

from app.config import BACKEND_DIR
from app.database import Base, engine
from app import models
from app.routers import as_utc, router

Base.metadata.create_all(bind=engine)

# Add missing image columns to existing SQLite databases without deleting data.
with engine.begin() as connection:
    manager_columns = {column["name"] for column in inspect(connection).get_columns("managers")}
    if "photo_path" not in manager_columns:
        connection.execute(text("ALTER TABLE managers ADD COLUMN photo_path VARCHAR"))
    equipment_columns = {column["name"] for column in inspect(connection).get_columns("equipment_types")}
    if "image_path" not in equipment_columns:
        connection.execute(text("ALTER TABLE equipment_types ADD COLUMN image_path VARCHAR"))

    reservation_columns = {column["name"] for column in inspect(connection).get_columns("reservations")}
    if "decided_by_user_id" not in reservation_columns:
        connection.execute(text(
            "ALTER TABLE reservations ADD COLUMN decided_by_user_id INTEGER REFERENCES users(user_id)"
        ))
    if "decided_at" not in reservation_columns:
        connection.execute(text("ALTER TABLE reservations ADD COLUMN decided_at DATETIME"))


def migrate_return_dates(connection):
    """Convert deadlines stored by the earlier SQLite datetime contract."""
    local_timezone = ZoneInfo("Europe/Berlin")
    for table, field, key in (
        ("reservations", "planned_return_at", "reservation_id"),
        ("loans", "due_at", "loan_id"),
    ):
        rows = connection.exec_driver_sql(
            f"SELECT {key}, {field} FROM {table} WHERE length({field}) > 10"
        ).all()
        for row_id, stored in rows:
            deadline = as_utc(datetime.fromisoformat(stored), timezone.utc)
            date_value = deadline.astimezone(local_timezone).date().isoformat()
            connection.exec_driver_sql(
                f"UPDATE {table} SET {field} = ? WHERE {key} = ?", (date_value, row_id)
            )


def install_integrity_triggers(connection):
    """Keep important enum, amount and date rules enforced by SQLite itself."""
    rules = {
        "users": (
            "NEW.role NOT IN ('manager', 'laboratory_technician', 'maintenance_technician', 'student') "
            "OR NEW.is_active NOT IN (0, 1) OR NEW.must_change_password NOT IN (0, 1)",
            "Invalid user role",
        ),
        "equipment_types": (
            "NEW.default_loan_days < 1 OR NEW.default_loan_days > 15",
            "Default loan period must be between 1 and 15 days",
        ),
        "equipment_units": (
            "NEW.status NOT IN ('available', 'reserved', 'on_loan', 'in_repair', 'out_of_service') "
            "OR NEW.condition NOT IN ('new', 'good', 'worn')",
            "Invalid equipment status or condition",
        ),
        "reservations": (
            "NEW.status NOT IN ('pending', 'approved', 'rejected', 'expired', 'fulfilled', 'cancelled') "
            "OR julianday(NEW.pickup_date) IS NULL "
            "OR julianday(NEW.planned_return_at) IS NULL "
            "OR NEW.planned_return_at <= NEW.pickup_date "
            "OR julianday(NEW.planned_return_at) - julianday(NEW.pickup_date) > 15",
            "Invalid reservation status or date range",
        ),
        "loans": (
            "(NEW.return_condition IS NOT NULL AND NEW.return_condition NOT IN ('good', 'damaged')) "
            "OR (NEW.returned_at IS NULL AND EXISTS ("
            "SELECT 1 FROM loans active WHERE active.unit_id = NEW.unit_id "
            "AND active.returned_at IS NULL AND (NEW.loan_id IS NULL OR active.loan_id <> NEW.loan_id)))",
            "Invalid loan return condition or duplicate active loan",
        ),
        "fines": (
            "NEW.type NOT IN ('late_return', 'damage') OR NEW.amount <= 0 "
            "OR (NEW.paid_at IS NOT NULL AND NEW.waived_at IS NOT NULL)",
            "Invalid fine type, amount or resolution state",
        ),
        "repair_tickets": (
            "NEW.status NOT IN ('pending', 'repaired', 'approved', 'unrepairable_proposed', 'unrepairable')",
            "Invalid repair status",
        ),
        "restock_requests": (
            "NEW.requested_quantity <= 0 "
            "OR NEW.status NOT IN ('proposed', 'approved', 'rejected', 'fulfilled')",
            "Invalid restock quantity or status",
        ),
    }
    for table, (condition, message) in rules.items():
        for event in ("INSERT", "UPDATE"):
            trigger = f"tr_{table}_integrity_{event.lower()}"
            connection.exec_driver_sql(f"""
                CREATE TRIGGER IF NOT EXISTS {trigger}
                BEFORE {event} ON {table}
                FOR EACH ROW
                WHEN {condition}
                BEGIN
                    SELECT RAISE(ABORT, '{message}');
                END
            """)


def install_read_indexes(connection):
    """Add the indexes used by list filters and task counts to existing SQLite files."""
    definitions = (
        ("equipment_stock_type_status_lab", "equipment_units", "type_id, status, laboratory_id", "deleted_at IS NULL"),
        ("equipment_stock_lab_type", "equipment_units", "laboratory_id, type_id, status", "deleted_at IS NULL"),
        ("equipment_stock_status", "equipment_units", "status, type_id", "deleted_at IS NULL"),
        ("equipment_stock_type_lab_status", "equipment_units", "type_id, laboratory_id, status", "deleted_at IS NULL"),
        ("reservation_status_pickup", "reservations", "status, pickup_date", None),
        ("reservation_status_page", "reservations", "status, reservation_id", None),
        ("reservation_student_page", "reservations", "student_id, reservation_id", None),
        ("reservation_unit_student_status", "reservations", "unit_id, student_id, status", None),
        ("loan_student_page", "loans", "student_id, loan_id", None),
        ("loan_active_unit", "loans", "unit_id", "returned_at IS NULL"),
        ("loan_active_student", "loans", "student_id", "returned_at IS NULL"),
        ("fine_loan_page", "fines", "loan_id, fine_id", None),
        ("repair_status_page", "repair_tickets", "status, repair_ticket_id", None),
        ("repair_unit_status", "repair_tickets", "unit_id, status", None),
        ("restock_status_page", "restock_requests", "status, restock_request_id", None),
        ("audit_entity_page", "audit_logs", "entity, audit_log_id", None),
        ("student_name_page", "students", "last_name, first_name, student_id", None),
    )
    for name, table, columns, where in definitions:
        predicate = f" WHERE {where}" if where else ""
        connection.exec_driver_sql(f"CREATE INDEX IF NOT EXISTS ix_{name} ON {table} ({columns}){predicate}")


if engine.dialect.name == "sqlite":
    with engine.begin() as connection:
        migrate_return_dates(connection)
        install_integrity_triggers(connection)
        install_read_indexes(connection)

UPLOAD_DIR = BACKEND_DIR / "uploads"
DEMO_PICTURES = BACKEND_DIR / "sample_datas" / "pictures"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)

app = FastAPI(title="University Laboratory Equipment Booking API", version="1.0.0")
app.include_router(router)
app.mount("/uploads", StaticFiles(directory=UPLOAD_DIR), name="uploads")
if DEMO_PICTURES.is_dir():
    app.mount("/demo-media", StaticFiles(directory=DEMO_PICTURES), name="demo-media")


@app.exception_handler(IntegrityError)
async def record_conflict(_request: Request, error: IntegrityError):
    constraint = getattr(error.orig, "sqlite_errorname", "")
    if constraint == "SQLITE_CONSTRAINT_FOREIGNKEY":
        return JSONResponse({"detail": "A related record no longer exists. Refresh and try again."}, status_code=409)
    return JSONResponse({"detail": "The record conflicts with existing data. Check for duplicate values."}, status_code=409)


@app.get("/")
def root():
    return {"message": "University Laboratory Equipment Booking API", "docs": "/docs"}
