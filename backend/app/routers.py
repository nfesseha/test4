from base64 import b64encode
import json
import os
import secrets
from datetime import datetime, timedelta, timezone
from io import BytesIO
from pathlib import Path
from urllib.parse import urlencode, urlsplit, urlunsplit
from typing import Annotated, Literal
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from fastapi import APIRouter, Depends, File, Header, HTTPException, Query, UploadFile
from sqlalchemy import String, case, cast, func, select, update
from sqlalchemy.dialects.sqlite import insert
from sqlalchemy.orm import Session

import qrcode
from pydantic import BaseModel, HttpUrl
from qrcode.image.svg import SvgPathFillImage

from app.catalogue import catalogue_page
from app.database import get_db
from app.dependencies import allow_roles, current_user, password_user
from app.models import (
    AuditLog, EquipmentCategory, EquipmentQRLabel, EquipmentType, EquipmentUnit, Fine, Laboratory,
    Loan, Manager, MaintenanceTechnician, LaboratoryTechnician, RepairTicket,
    Reservation, RestockRequest, Student, StudyProgram, User,
)
from app.query_pages import (
    ListWindow, account_query, descending_records, matching, page_records, record_page, window_result, window_rows,
)
from app.read_models import equipment_type_query, named_detail, named_records, with_record_names
from app.schemas import (
    CategoryCreate, DamageReportInput, EquipmentTypeCreate, EquipmentUnitCreate, EquipmentUnitUpdate,
    LaboratoryCreate, Login, PasswordChange, RepairCreate, ReservationCreate,
    RestockCreate, ReturnInput, StudyProgramCreate, UserCreate, UserUpdate,
)
from app.security import create_token, hash_password, verify_password

router = APIRouter()

UPLOAD_DIR = Path(__file__).resolve().parent.parent / "uploads"
PROFILE_UPLOAD_DIR = UPLOAD_DIR / "profiles"
EQUIPMENT_UPLOAD_DIR = UPLOAD_DIR / "equipment"
ALLOWED_IMAGE_TYPES = {"image/jpeg": ".jpg", "image/png": ".png", "image/webp": ".webp"}
MAX_IMAGE_SIZE = 5 * 1024 * 1024
MAX_SPECIFICATIONS_SIZE = 1024 * 1024
MAX_RECORD_ID = 2**63 - 1


def log(db, user, action, entity, entity_id, details=None):
    db.add(AuditLog(actor_user_id=user.user_id, action=action, entity=entity,
                    entity_id=str(entity_id), details=details or {}))


def loan_audit_details(db, loan):
    unit = db.get(EquipmentUnit, loan.unit_id)
    equipment = db.get(EquipmentType, unit.type_id) if unit else None
    laboratory = db.get(Laboratory, unit.laboratory_id) if unit else None
    borrower = db.get(Student, loan.student_id)
    return {
        "equipment": equipment.name if equipment else f"Unit #{loan.unit_id}",
        "unit_id": loan.unit_id,
        "laboratory": laboratory.name if laboratory else None,
        "borrower": f"{borrower.first_name} {borrower.last_name}" if borrower else None,
        "student_id": loan.student_id,
        "reservation_id": loan.reservation_id,
        "issued_at": loan.issued_at.isoformat(),
        "due_at": loan.due_at.isoformat(),
    }


def student_profile(db, user_id):
    return db.scalar(select(Student).where(Student.user_id == user_id))


def as_utc(value, default_timezone):
    if value.tzinfo is None:
        value = value.replace(tzinfo=default_timezone)
    return value.astimezone(timezone.utc)


def campus_today():
    return datetime.now(ZoneInfo("Europe/Berlin")).date()


def lock_inventory(db):
    if db.bind.dialect.name == "sqlite":
        connection = db.connection()
        if not connection.connection.driver_connection.in_transaction:
            connection.exec_driver_sql("BEGIN IMMEDIATE")


def expire_reservations(db):
    overdue = Reservation.pickup_date < campus_today()
    unresolved = Reservation.status.in_(("pending", "approved"))
    if db.scalar(select(Reservation.reservation_id).where(unresolved, overdue).limit(1)) is None:
        return
    lock_inventory(db)
    expired_holds = select(Reservation.unit_id).where(Reservation.status == "approved", overdue)
    db.execute(
        update(EquipmentUnit)
        .where(EquipmentUnit.status == "reserved", EquipmentUnit.unit_id.in_(expired_holds))
        .values(status="available")
        .execution_options(synchronize_session=False)
    )
    db.execute(
        update(Reservation).where(unresolved, overdue)
        .values(status="expired", expiration_reason="late pickup")
        .execution_options(synchronize_session=False)
    )
    db.expire_all()
    db.commit()


def release_unit(db, unit_id):
    unit = db.get(EquipmentUnit, unit_id)
    if unit and unit.status == "reserved":
        unit.status = "available"


def open_repair(db, unit_id):
    return db.scalar(select(RepairTicket).where(
        RepairTicket.unit_id == unit_id,
        RepairTicket.status.in_(("pending", "repaired", "unrepairable_proposed")),
    ).limit(1))


def active_loan(db, unit_id):
    return db.scalar(select(Loan).where(Loan.unit_id == unit_id, Loan.returned_at.is_(None)))


def reopen_unit_after_repair(db, unit_id):
    unit = db.get(EquipmentUnit, unit_id)
    if unit and not unit.deleted_at and not active_loan(db, unit_id):
        unit.status = "available"


def save_image(upload: UploadFile, folder: Path) -> str:
    extension = ALLOWED_IMAGE_TYPES.get(upload.content_type or "")
    if not extension:
        raise HTTPException(400, "Upload a JPG, PNG or WEBP image")
    content = upload.file.read(MAX_IMAGE_SIZE + 1)
    if len(content) > MAX_IMAGE_SIZE:
        raise HTTPException(413, "Image must be 5 MB or smaller")
    valid = {
        ".jpg": content.startswith(b"\xff\xd8\xff"),
        ".png": content.startswith(b"\x89PNG\r\n\x1a\n"),
        ".webp": content.startswith(b"RIFF") and content[8:12] == b"WEBP",
    }
    if not valid[extension]:
        raise HTTPException(400, "The file does not match the selected image format")
    folder.mkdir(parents=True, exist_ok=True)
    filename = f"{uuid4().hex}{extension}"
    (folder / filename).write_bytes(content)
    return f"/uploads/{folder.name}/{filename}"


@router.post("/auth/login")
def login(data: Login, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == data.email))
    if not user or not user.is_active or not verify_password(data.password, user.password_hash):
        raise HTTPException(401, "Incorrect email or password")
    user.last_login_at = datetime.now(timezone.utc)
    log(db, user, "login", "user", user.user_id)
    db.commit()
    return {"access_token": create_token(user.user_id), "token_type": "bearer",
            "must_change_password": user.must_change_password, "role": user.role}


@router.get("/auth/me")
def me(user: User = Depends(password_user)):
    return {"user_id": user.user_id, "email": user.email, "role": user.role,
            "must_change_password": user.must_change_password}


@router.get("/profile")
def profile(db: Session = Depends(get_db), user: User = Depends(password_user)):
    result = {"user_id": user.user_id, "email": user.email, "role": user.role}
    tables = {
        "student": Student,
        "laboratory_technician": LaboratoryTechnician,
        "maintenance_technician": MaintenanceTechnician,
        "manager": Manager,
    }
    table = tables.get(user.role)
    if table:
        item = db.scalar(select(table).where(table.user_id == user.user_id))
        if item:
            result["details"] = {key: value for key, value in item.__dict__.items() if not key.startswith("_")}
            if isinstance(item, Student):
                program = db.get(StudyProgram, item.study_program_id)
                result["details"]["study_program"] = program.name if program else None
            elif isinstance(item, (LaboratoryTechnician, MaintenanceTechnician)):
                lab = db.get(Laboratory, item.laboratory_id)
                result["details"]["laboratory"] = lab.name if lab else None
    return result


@router.get("/students")
def list_students(window: Annotated[ListWindow, Depends()], db: Session = Depends(get_db),
                  _=Depends(allow_roles("manager", "laboratory_technician"))):
    query = (
        select(Student, StudyProgram.name, User.email)
        .join(User, User.user_id == Student.user_id)
        .outerjoin(StudyProgram, StudyProgram.study_program_id == Student.study_program_id)
        .where(User.is_active.is_(True))
        .order_by(Student.last_name, Student.first_name, Student.student_id)
    )
    query = matching(query, window.q, Student.first_name, Student.last_name,
                     Student.matriculation_number, User.email, StudyProgram.name)
    rows, has_more = window_rows(db, query, window)
    items = [
        {"student_id": student.student_id, "name": f"{student.first_name} {student.last_name}",
         "email": email, "matriculation_number": student.matriculation_number,
         "photo_path": student.photo_path, "study_program_name": program}
        for student, program, email in rows
    ]
    return window_result(items, window, has_more)


@router.get("/students/{student_id}/history")
def student_history(student_id: int, window: Annotated[ListWindow, Depends()],
                    section: Literal["reservations", "loans", "fines"] | None = None,
                    db: Session = Depends(get_db),
                    _=Depends(allow_roles("manager", "laboratory_technician"))):
    student = db.get(Student, student_id)
    if not student:
        raise HTTPException(404, "Student not found")

    expire_reservations(db)
    queries = {
        "reservations": (with_record_names(Reservation).where(Reservation.student_id == student_id),
                         Reservation.reservation_id),
        "loans": (with_record_names(Loan).where(Loan.student_id == student_id), Loan.loan_id),
        "fines": (with_record_names(Fine).where(Loan.student_id == student_id), Fine.fine_id),
    }
    if section:
        query, key = queries[section]
        return descending_records(db, query, key, window)
    program = db.get(StudyProgram, student.study_program_id) if student.study_program_id else None
    return {
        "student": {
            "student_id": student.student_id,
            "name": f"{student.first_name} {student.last_name}",
            "matriculation_number": student.matriculation_number,
            "study_program_name": program.name if program else None,
        },
        **{name: descending_records(db, query, key, window) for name, (query, key) in queries.items()},
    }


@router.post("/auth/change-password")
def change_password(data: PasswordChange, db: Session = Depends(get_db),
                    user: User = Depends(password_user)):
    if not verify_password(data.old_password, user.password_hash):
        raise HTTPException(400, "Current password is incorrect")
    user.password_hash = hash_password(data.new_password)
    user.must_change_password = False
    db.commit()
    return {"message": "Password changed"}


@router.get("/setup/status")
def setup_status(db: Session = Depends(get_db)):
    """Expose only whether the initial manager account has been created."""
    return {"manager_exists": db.scalar(select(Manager.manager_id).limit(1)) is not None}


@router.post("/setup/manager")
def setup_manager(data: UserCreate, setup_secret: str | None = Header(default=None, alias="X-Setup-Secret"),
                  db: Session = Depends(get_db)):
    """Create the first manager using the one-time setup secret."""
    if db.scalar(select(Manager)):
        raise HTTPException(409, "A manager already exists. Sign in and create additional managers through POST /users.")
    expected_secret = os.getenv("MANAGER_SETUP_SECRET")
    if not expected_secret:
        raise HTTPException(503, "Initial setup is not configured. Set MANAGER_SETUP_SECRET on the backend.")
    if not setup_secret or not secrets.compare_digest(setup_secret, expected_secret):
        raise HTTPException(403, "A valid setup secret is required.")
    if data.role != "manager":
        raise HTTPException(400, "This endpoint only creates manager accounts")
    if not data.employee_or_matriculation_number:
        raise HTTPException(400, "Manager requires an employee number")
    if db.scalar(select(User).where(User.email == data.email)):
        raise HTTPException(409, "Email already exists")
    user = User(email=data.email, password_hash=hash_password(data.password), role="manager")
    db.add(user)
    db.flush()
    db.add(Manager(user_id=user.user_id,
                   employee_number=data.employee_or_matriculation_number,
                   first_name=data.first_name, last_name=data.last_name))
    log(db, user, "bootstrap", "user", user.user_id, {
        "account_name": f"{data.first_name} {data.last_name}",
        "email": user.email,
        "role": user.role,
    })
    db.commit()
    return {"user_id": user.user_id, "email": user.email, "role": user.role}


# Manager-only account and reference-data management
@router.post("/profile/photo")
def upload_profile_photo(photo: UploadFile = File(...), db: Session = Depends(get_db),
                         user: User = Depends(password_user)):
    tables = {"student": Student, "laboratory_technician": LaboratoryTechnician,
              "maintenance_technician": MaintenanceTechnician, "manager": Manager}
    table = tables.get(user.role)
    profile = db.scalar(select(table).where(table.user_id == user.user_id)) if table else None
    if not profile:
        raise HTTPException(404, "User profile not found")
    profile.photo_path = save_image(photo, PROFILE_UPLOAD_DIR)
    db.commit()
    return {"photo_path": profile.photo_path}


@router.post("/users/{user_id}/photo")
def upload_user_photo(user_id: int, photo: UploadFile = File(...), db: Session = Depends(get_db),
                      _=Depends(allow_roles("manager"))):
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(404, "User not found")
    tables = {"student": Student, "laboratory_technician": LaboratoryTechnician,
              "maintenance_technician": MaintenanceTechnician, "manager": Manager}
    table = tables.get(user.role)
    profile = db.scalar(select(table).where(table.user_id == user_id)) if table else None
    if not profile:
        raise HTTPException(404, "User profile not found")
    profile.photo_path = save_image(photo, PROFILE_UPLOAD_DIR)
    db.commit()
    return {"photo_path": profile.photo_path}


@router.post("/users")
def create_user(data: UserCreate, db: Session = Depends(get_db),
                actor: User = Depends(allow_roles("manager"))):
    if db.scalar(select(User).where(User.email == data.email)):
        raise HTTPException(409, "Email already exists")
    user = User(email=data.email, password_hash=hash_password(data.password),
                role=data.role)
    db.add(user)
    db.flush()
    if data.role == "student":
        if not data.study_program_id or not data.employee_or_matriculation_number:
            raise HTTPException(400, "Student requires study_program_id and matriculation number")
        profile = Student(user_id=user.user_id, matriculation_number=data.employee_or_matriculation_number,
                          first_name=data.first_name, last_name=data.last_name,
                          study_program_id=data.study_program_id)
    elif data.role == "laboratory_technician":
        if not data.laboratory_id or not data.employee_or_matriculation_number:
            raise HTTPException(400, "Laboratory technician requires laboratory_id and employee number")
        profile = LaboratoryTechnician(user_id=user.user_id, employee_number=data.employee_or_matriculation_number,
                                       first_name=data.first_name, last_name=data.last_name,
                                       laboratory_id=data.laboratory_id)
    elif data.role == "maintenance_technician":
        if not data.laboratory_id or not data.employee_or_matriculation_number:
            raise HTTPException(400, "Maintenance technician requires laboratory_id and employee number")
        profile = MaintenanceTechnician(user_id=user.user_id, employee_number=data.employee_or_matriculation_number,
                                        first_name=data.first_name, last_name=data.last_name,
                                        laboratory_id=data.laboratory_id)
    else:
        if not data.employee_or_matriculation_number:
            raise HTTPException(400, "Manager requires employee number")
        profile = Manager(user_id=user.user_id, employee_number=data.employee_or_matriculation_number,
                          first_name=data.first_name, last_name=data.last_name)
    db.add(profile)
    log(db, actor, "create", "user", user.user_id, {
        "account_name": f"{data.first_name} {data.last_name}",
        "email": user.email,
        "role": user.role,
    })
    db.commit()
    return {"user_id": user.user_id, "email": user.email, "role": user.role}


def account_record(user, profile=None, db=None):
    laboratory_id = getattr(profile, "laboratory_id", None)
    study_program_id = getattr(profile, "study_program_id", None)
    laboratory = db.get(Laboratory, laboratory_id) if db and laboratory_id else None
    program = db.get(StudyProgram, study_program_id) if db and study_program_id else None
    return {
        "user_id": user.user_id, "email": user.email, "role": user.role,
        "is_active": user.is_active, "must_change_password": user.must_change_password,
        "last_login_at": user.last_login_at,
        "first_name": profile.first_name if profile else None,
        "last_name": profile.last_name if profile else None,
        "laboratory_id": laboratory_id,
        "laboratory_name": laboratory.name if laboratory else None,
        "study_program_id": study_program_id,
        "study_program_name": program.name if program else None,
        "photo_path": profile.photo_path if profile else None,
    }


@router.get("/users")
def list_users(window: Annotated[ListWindow, Depends()], role: str | None = None,
               db: Session = Depends(get_db), _=Depends(allow_roles("manager"))):
    query, first, last = account_query()
    if role:
        query = query.where(User.role == role)
    if window.status in ("active", "inactive"):
        query = query.where(User.is_active.is_(window.status == "active"))
    query = matching(query, window.q, first, last, User.email, User.role)
    return page_records(db, query.order_by(User.user_id), window, lambda row: dict(row._mapping))


@router.get("/users/{user_id}")
def get_user(user_id: int, db: Session = Depends(get_db), _=Depends(allow_roles("manager"))):
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(404, "User not found")
    table = {"student": Student, "laboratory_technician": LaboratoryTechnician,
             "maintenance_technician": MaintenanceTechnician, "manager": Manager}.get(user.role)
    record = db.scalar(select(table).where(table.user_id == user_id)) if table else None
    return account_record(user, record, db)


@router.patch("/users/{user_id}")
def update_user(user_id: int, data: UserUpdate, db: Session = Depends(get_db),
                actor: User = Depends(allow_roles("manager"))):
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(404, "User not found")
    changes = {key: value for key, value in data.model_dump(exclude_unset=True).items() if value is not None}
    if "email" in changes:
        other = db.scalar(select(User).where(User.email == changes["email"], User.user_id != user_id))
        if other:
            raise HTTPException(409, "Email already exists")
        user.email = changes["email"]
    table = {"student": Student, "laboratory_technician": LaboratoryTechnician,
             "maintenance_technician": MaintenanceTechnician, "manager": Manager}.get(user.role)
    profile = db.scalar(select(table).where(table.user_id == user_id)) if table else None
    if profile:
        for field in ("first_name", "last_name"):
            if field in changes:
                setattr(profile, field, changes[field])
        if user.role == "student" and "study_program_id" in changes:
            profile.study_program_id = changes["study_program_id"]
        if user.role in ("laboratory_technician", "maintenance_technician") and "laboratory_id" in changes:
            profile.laboratory_id = changes["laboratory_id"]
    log(db, actor, "update", "user", user_id, changes)
    db.commit()
    return {"message": "User updated"}


@router.patch("/users/{user_id}/deactivate")
def deactivate_user(user_id: int, db: Session = Depends(get_db),
                    actor: User = Depends(allow_roles("manager"))):
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(404, "User not found")
    if user.user_id == actor.user_id:
        raise HTTPException(400, "You cannot deactivate your own account")
    user.is_active = False
    log(db, actor, "deactivate", "user", user_id)
    db.commit()
    return {"message": "User deactivated"}


@router.post("/users/{user_id}/reset-password")
def reset_password(user_id: int, db: Session = Depends(get_db),
                   actor: User = Depends(allow_roles("manager"))):
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(404, "User not found")
    temporary_password = secrets.token_urlsafe(12)
    user.password_hash = hash_password(temporary_password)
    user.must_change_password = True
    log(db, actor, "reset_password", "user", user_id)
    db.commit()
    return {"temporary_password": temporary_password, "must_change_password": True}


@router.post("/categories")
def create_category(data: CategoryCreate, db: Session = Depends(get_db), actor: User = Depends(allow_roles("manager"))):
    item = EquipmentCategory(name=data.name)
    db.add(item); db.flush(); log(db, actor, "create", "category", item.category_id); db.commit()
    return item


@router.patch("/categories/{category_id}")
def update_category(category_id: int, data: CategoryCreate, db: Session = Depends(get_db),
                    actor: User = Depends(allow_roles("manager"))):
    item = db.get(EquipmentCategory, category_id)
    if not item: raise HTTPException(404, "Category not found")
    item.name = data.name
    log(db, actor, "update", "category", category_id); db.commit()
    return item


@router.get("/categories")
def categories(window: Annotated[ListWindow, Depends()], db: Session = Depends(get_db),
               _=Depends(current_user)):
    query = matching(select(EquipmentCategory), window.q, EquipmentCategory.name)
    return page_records(db, query.order_by(EquipmentCategory.name, EquipmentCategory.category_id), window, lambda row: row[0])


@router.get("/categories/{category_id}")
def get_category(category_id: int, db: Session = Depends(get_db), _=Depends(current_user)):
    item = db.get(EquipmentCategory, category_id)
    if not item:
        raise HTTPException(404, "Category not found")
    return item


@router.post("/laboratories")
def create_laboratory(data: LaboratoryCreate, db: Session = Depends(get_db), actor: User = Depends(allow_roles("manager"))):
    item = Laboratory(**data.model_dump()); db.add(item); db.flush()
    log(db, actor, "create", "laboratory", item.laboratory_id); db.commit(); return item


@router.patch("/laboratories/{laboratory_id}")
def update_laboratory(laboratory_id: int, data: LaboratoryCreate, db: Session = Depends(get_db),
                      actor: User = Depends(allow_roles("manager"))):
    item = db.get(Laboratory, laboratory_id)
    if not item: raise HTTPException(404, "Laboratory not found")
    item.name = data.name; item.location = data.location
    log(db, actor, "update", "laboratory", laboratory_id); db.commit()
    return item


@router.get("/laboratories")
def laboratories(window: Annotated[ListWindow, Depends()], db: Session = Depends(get_db),
               _=Depends(current_user)):
    query = matching(select(Laboratory), window.q, Laboratory.name, Laboratory.location)
    return page_records(db, query.order_by(Laboratory.name, Laboratory.laboratory_id), window, lambda row: row[0])


@router.get("/laboratories/{laboratory_id}")
def get_laboratory(laboratory_id: int, db: Session = Depends(get_db), _=Depends(current_user)):
    item = db.get(Laboratory, laboratory_id)
    if not item:
        raise HTTPException(404, "Laboratory not found")
    return item


@router.post("/study-programs")
def create_study_program(data: StudyProgramCreate, db: Session = Depends(get_db), actor: User = Depends(allow_roles("manager"))):
    item = StudyProgram(**data.model_dump()); db.add(item); db.flush()
    log(db, actor, "create", "study_program", item.study_program_id); db.commit(); return item


@router.patch("/study-programs/{program_id}")
def update_study_program(program_id: int, data: StudyProgramCreate, db: Session = Depends(get_db),
                         actor: User = Depends(allow_roles("manager"))):
    item = db.get(StudyProgram, program_id)
    if not item: raise HTTPException(404, "Study program not found")
    item.name = data.name; item.degree_level = data.degree_level
    log(db, actor, "update", "study_program", program_id); db.commit()
    return item


@router.get("/study-programs")
def study_programs(window: Annotated[ListWindow, Depends()], degree_level: str | None = None,
                   db: Session = Depends(get_db),
               _=Depends(current_user)):
    query = matching(select(StudyProgram), window.q, StudyProgram.name, StudyProgram.degree_level)
    if degree_level:
        query = query.where(StudyProgram.degree_level == degree_level)
    return page_records(db, query.order_by(StudyProgram.name, StudyProgram.study_program_id), window, lambda row: row[0])


@router.get("/study-programs/{program_id}")
def get_study_program(program_id: int, db: Session = Depends(get_db), _=Depends(current_user)):
    item = db.get(StudyProgram, program_id)
    if not item:
        raise HTTPException(404, "Study program not found")
    return item


@router.post("/equipment-types")
def create_equipment_type(data: EquipmentTypeCreate, db: Session = Depends(get_db), actor: User = Depends(allow_roles("manager"))):
    item = EquipmentType(**data.model_dump()); db.add(item); db.flush()
    log(db, actor, "create", "equipment_type", item.type_id); db.commit(); return item


@router.patch("/equipment-types/{type_id}")
def update_equipment_type(type_id: int, data: EquipmentTypeCreate, db: Session = Depends(get_db),
                          actor: User = Depends(allow_roles("manager"))):
    item = db.get(EquipmentType, type_id)
    if not item: raise HTTPException(404, "Equipment type not found")
    for key, value in data.model_dump(exclude_unset=True).items():
        setattr(item, key, value)
    log(db, actor, "update", "equipment_type", type_id); db.commit()
    return item


@router.patch("/equipment-types/{type_id}/deactivate")
def deactivate_equipment_type(type_id: int, db: Session = Depends(get_db),
                              actor: User = Depends(allow_roles("manager"))):
    item = db.get(EquipmentType, type_id)
    if not item: raise HTTPException(404, "Equipment type not found")
    item.is_active = False
    log(db, actor, "deactivate", "equipment_type", type_id); db.commit()
    return {"message": "Equipment type deactivated"}


@router.get("/equipment-types")
def equipment_types(window: Annotated[ListWindow, Depends()], category_id: int | None = None,
                    include_inactive: bool = False, db: Session = Depends(get_db),
                    actor: User = Depends(current_user)):
    query = equipment_type_query()
    if not include_inactive or actor.role != "manager":
        query = query.where(EquipmentType.is_active.is_(True))
    query = matching(query, window.q, EquipmentType.name, EquipmentType.manufacturer,
                     EquipmentType.model_number, EquipmentType.description)
    if category_id is not None:
        query = query.where(EquipmentType.category_id == category_id)
    return page_records(db, query.order_by(EquipmentType.name, EquipmentType.type_id), window)


@router.get("/equipment-types/{type_id}")
def get_equipment_type(type_id: int, db: Session = Depends(get_db), actor: User = Depends(current_user)):
    item = db.get(EquipmentType, type_id)
    if not item or (not item.is_active and actor.role != "manager"):
        raise HTTPException(404, "Equipment type not found")
    return named_detail(db, equipment_type_query().where(EquipmentType.type_id == type_id))


@router.post("/equipment-types/{type_id}/image")
def upload_equipment_image(type_id: int, photo: UploadFile = File(...), db: Session = Depends(get_db),
                           actor: User = Depends(allow_roles("manager"))):
    item = db.get(EquipmentType, type_id)
    if not item: raise HTTPException(404, "Equipment type not found")
    item.image_path = save_image(photo, EQUIPMENT_UPLOAD_DIR)
    log(db, actor, "upload_image", "equipment_type", type_id)
    db.commit()
    return {"image_path": item.image_path}


@router.post("/equipment-types/{type_id}/specifications")
def upload_equipment_specifications(
    type_id: int, file: UploadFile = File(...), db: Session = Depends(get_db),
    actor: User = Depends(allow_roles("manager")),
):
    item = db.get(EquipmentType, type_id)
    if not item:
        raise HTTPException(404, "Equipment type not found")
    if not (file.filename or "").lower().endswith(".json"):
        raise HTTPException(415, "Choose a .json file")
    content = file.file.read(MAX_SPECIFICATIONS_SIZE + 1)
    if len(content) > MAX_SPECIFICATIONS_SIZE:
        raise HTTPException(413, "Specifications must be 1 MB or smaller")

    def reject_constant(value):
        raise ValueError(f"{value} is not valid JSON")

    try:
        specifications = json.loads(content, parse_constant=reject_constant)
        # Reject numeric overflow and malformed Unicode before storage or download.
        json.dumps(specifications, allow_nan=False, ensure_ascii=False).encode("utf-8")
    except (ValueError, RecursionError):
        raise HTTPException(422, "Specifications must contain a valid JSON object") from None
    if not isinstance(specifications, dict):
        raise HTTPException(422, "Specifications must contain a valid JSON object")

    item.specs = specifications
    log(db, actor, "upload_specifications", "equipment_type", type_id)
    db.commit()
    return {"type_id": type_id}


@router.post("/equipment-units")
def create_equipment_unit(data: EquipmentUnitCreate, db: Session = Depends(get_db), actor: User = Depends(allow_roles("manager"))):
    item = EquipmentUnit(**data.model_dump()); db.add(item); db.flush()
    log(db, actor, "create", "equipment_unit", item.unit_id); db.commit(); return item


@router.get("/equipment-units")
def equipment_units(window: Annotated[ListWindow, Depends()], category_id: int | None = None,
                    laboratory_id: Annotated[list[int] | None, Query()] = None,
                    type_id: int | None = None, available_for_booking: bool = False,
                    db: Session = Depends(get_db), _=Depends(current_user)):
    expire_reservations(db)
    query = with_record_names(EquipmentUnit).where(EquipmentUnit.deleted_at.is_(None))
    query = matching(query, window.q, EquipmentType.name, EquipmentType.manufacturer,
                     EquipmentType.model_number, EquipmentType.description, EquipmentCategory.name,
                     Laboratory.name, EquipmentUnit.storage_location, EquipmentUnit.unit_id)
    if category_id is not None:
        query = query.where(EquipmentType.category_id == category_id)
    if laboratory_id:
        query = query.where(EquipmentUnit.laboratory_id.in_(laboratory_id))
    if type_id is not None:
        query = query.where(EquipmentUnit.type_id == type_id)
    if window.status:
        query = query.where(EquipmentUnit.status == window.status)
    if available_for_booking:
        query = query.where(EquipmentUnit.status == "available", EquipmentType.is_active.is_(True))
    return page_records(db, query.order_by(EquipmentUnit.unit_id), window)


@router.get("/equipment-catalogue")
def equipment_catalogue(
    window: Annotated[ListWindow, Depends()], type_id: int | None = None,
    category_id: Annotated[list[int] | None, Query()] = None,
    laboratory_id: Annotated[list[int] | None, Query()] = None,
    unit_status: Annotated[list[str] | None, Query()] = None,
    sort: Literal["name", "location", "status"] = "name",
    name_only: bool = False, id_query: str = Query("", max_length=50),
    db: Session = Depends(get_db), actor: User = Depends(current_user),
):
    expire_reservations(db)
    if window.limit is None:
        window.limit = 24
    return catalogue_page(
        db, window, type_id=type_id, categories=category_id or (), laboratories=laboratory_id or (),
        statuses=unit_status or (), sort=sort, filtered_counts=actor.role == "student",
        name_only=name_only, id_query=id_query,
    )


qr_staff = allow_roles("manager", "laboratory_technician", "maintenance_technician")


class QRLabelRequest(BaseModel):
    frontend_url: HttpUrl


def qr_svg(payload: str) -> str:
    image = qrcode.make(payload, image_factory=SvgPathFillImage)
    svg = BytesIO()
    image.save(svg)
    return b64encode(svg.getvalue()).decode("ascii")


@router.post("/equipment-units/{unit_id}/qr-label")
def equipment_qr_label(
    unit_id: int, data: QRLabelRequest | None = None, db: Session = Depends(get_db),
    actor: User = Depends(qr_staff),
):
    if not db.get(EquipmentUnit, unit_id):
        raise HTTPException(404, "Equipment unit not found")
    created = db.execute(
        insert(EquipmentQRLabel).values(unit_id=unit_id, label_id=str(uuid4()))
        .on_conflict_do_nothing(index_elements=["unit_id"])
        .returning(EquipmentQRLabel.label_id)
    ).scalar_one_or_none()
    label_id = created or db.get(EquipmentQRLabel, unit_id).label_id
    if created:
        log(db, actor, "create_qr_label", "equipment_unit", unit_id)
    db.commit()

    payload = f"Equipment: {unit_id}"
    if data is not None:
        # Keep the existing URL format available for older clients.
        base = urlsplit(str(data.frontend_url))
        payload = urlunsplit((base.scheme, base.netloc, base.path, urlencode({"qr": label_id}), ""))
    return {"label_id": label_id, "payload": payload, "svg": qr_svg(payload)}


@router.get("/equipment/qr/{label_id}")
def resolve_equipment_qr(
    label_id: UUID, include_details: bool = False,
    db: Session = Depends(get_db), _=Depends(current_user),
):
    expire_reservations(db)
    match = db.execute(
        select(EquipmentUnit, EquipmentType.is_active)
        .join(EquipmentQRLabel, EquipmentQRLabel.unit_id == EquipmentUnit.unit_id)
        .join(EquipmentType, EquipmentType.type_id == EquipmentUnit.type_id)
        .where(EquipmentQRLabel.label_id == str(label_id))
    ).one_or_none()
    if match is None:
        raise HTTPException(404, "Equipment label not found")

    unit, type_is_active = match
    status = "retired" if unit.deleted_at else unit.status
    result = {
        "unit_id": unit.unit_id,
        "status": status,
        "can_request": status == "available" and type_is_active,
    }
    if include_details:
        record = named_detail(db, with_record_names(EquipmentUnit).where(EquipmentUnit.unit_id == unit.unit_id))
        result["unit"] = {**record, "status": status}
    return result


@router.get("/equipment-units/{unit_id}")
def get_equipment_unit(unit_id: int, db: Session = Depends(get_db), _=Depends(current_user)):
    expire_reservations(db)
    item = db.get(EquipmentUnit, unit_id)
    if not item or item.deleted_at:
        raise HTTPException(404, "Equipment unit not found")
    return named_detail(db, with_record_names(EquipmentUnit).where(EquipmentUnit.unit_id == unit_id))


@router.patch("/equipment-units/{unit_id}")
def update_equipment_unit(unit_id: int, data: EquipmentUnitUpdate, db: Session = Depends(get_db),
                          actor: User = Depends(allow_roles("manager"))):
    item = db.get(EquipmentUnit, unit_id)
    if not item or item.deleted_at: raise HTTPException(404, "Equipment unit not found")
    for key, value in data.model_dump(exclude_unset=True).items():
        if value is not None or key == "storage_location":
            setattr(item, key, value)
    log(db, actor, "update", "equipment_unit", unit_id); db.commit()
    return item


@router.patch("/equipment-units/{unit_id}/retire")
def retire_unit(unit_id: int, db: Session = Depends(get_db), actor: User = Depends(allow_roles("manager"))):
    expire_reservations(db)
    lock_inventory(db)
    unit = db.get(EquipmentUnit, unit_id)
    if not unit or unit.deleted_at:
        raise HTTPException(404, "Equipment unit not found")
    if unit.status == "reserved" or active_loan(db, unit_id) or open_repair(db, unit_id):
        raise HTTPException(409, "Resolve the booking, loan or repair before retiring this unit")
    unit.deleted_at = datetime.now(timezone.utc); unit.status = "out_of_service"
    log(db, actor, "retire", "equipment_unit", unit_id); db.commit()
    return {"message": "Equipment unit retired"}


# Reservations: students request; technicians decide.
@router.post("/reservations")
def create_reservation(data: ReservationCreate, db: Session = Depends(get_db), actor: User = Depends(current_user)):
    expire_reservations(db)
    lock_inventory(db)
    pickup_date = data.pickup_date
    planned_return_at = data.planned_return_at

    if pickup_date < campus_today():
        raise HTTPException(400, "Pickup date cannot be in the past")
    if planned_return_at <= pickup_date:
        raise HTTPException(400, "Return date must be after the pickup date")
    if planned_return_at > pickup_date + timedelta(days=15):
        raise HTTPException(400, "The maximum loan period is 15 days")
    unit = db.get(EquipmentUnit, data.unit_id)
    if not unit or unit.deleted_at or unit.status != "available":
        raise HTTPException(409, "Equipment is not available")
    equipment_type = db.get(EquipmentType, unit.type_id)
    if not equipment_type or not equipment_type.is_active:
        raise HTTPException(409, "This equipment type is inactive")
    if actor.role == "student":
        profile = student_profile(db, actor.user_id)
        if not profile: raise HTTPException(400, "Student profile is missing")
        student_id = profile.student_id
    elif actor.role in ("manager", "laboratory_technician"):
        if not data.student_id: raise HTTPException(400, "student_id is required")
        student_id = data.student_id
    else:
        raise HTTPException(403, "You cannot create reservations")
    student = db.get(Student, student_id)
    if not student or not db.get(User, student.user_id).is_active:
        raise HTTPException(404, "Active student not found")
    duplicate = db.scalar(select(Reservation.reservation_id).where(
        Reservation.unit_id == data.unit_id, Reservation.student_id == student_id,
        Reservation.status.in_(("pending", "approved")),
    ).limit(1))
    if duplicate is not None:
        raise HTTPException(409, "You already have an open request for this equipment")
    item = Reservation(unit_id=data.unit_id, student_id=student_id, created_by_user_id=actor.user_id,
                       pickup_date=pickup_date, planned_return_at=planned_return_at, status="pending")
    db.add(item)
    db.flush()
    record = named_detail(db, with_record_names(Reservation).where(Reservation.reservation_id == item.reservation_id))
    log(db, actor, "request", "reservation", item.reservation_id, {"equipment": record["equipment_name"]})
    db.commit()
    return record


@router.get("/reservations")
def list_reservations(window: Annotated[ListWindow, Depends()],
                      reservation_prefix: str = Query("", max_length=20),
                      reservation_id: int | None = Query(None, ge=1, le=MAX_RECORD_ID),
                      db: Session = Depends(get_db), actor: User = Depends(current_user)):
    expire_reservations(db)
    query = with_record_names(Reservation)
    if reservation_id is not None:
        query = query.where(Reservation.reservation_id == reservation_id)
    elif reservation_prefix:
        query = query.where(cast(Reservation.reservation_id, String).startswith(reservation_prefix, autoescape=True))
    if actor.role == "student":
        profile = student_profile(db, actor.user_id)
        query = query.where(Reservation.student_id == (profile.student_id if profile else -1))
    elif actor.role not in ("manager", "laboratory_technician"):
        raise HTTPException(403, "You cannot view reservations")
    return record_page(db, query, Reservation, Reservation.reservation_id, window)


@router.get("/reservations/{reservation_id}")
def get_reservation(reservation_id: int, db: Session = Depends(get_db), actor: User = Depends(current_user)):
    expire_reservations(db)
    item = db.get(Reservation, reservation_id)
    if not item:
        raise HTTPException(404, "Reservation not found")
    if actor.role == "student":
        profile = student_profile(db, actor.user_id)
        if not profile or item.student_id != profile.student_id:
            raise HTTPException(404, "Reservation not found")
    elif actor.role not in ("manager", "laboratory_technician"):
        raise HTTPException(403, "You cannot view reservations")
    return named_detail(db, with_record_names(Reservation).where(Reservation.reservation_id == reservation_id))


@router.post("/reservations/{reservation_id}/qr-label")
def reservation_qr_label(
    reservation_id: int, db: Session = Depends(get_db),
    actor: User = Depends(allow_roles("student")),
):
    profile = student_profile(db, actor.user_id)
    reservation = db.get(Reservation, reservation_id)
    if not reservation or not profile or reservation.student_id != profile.student_id:
        raise HTTPException(404, "Reservation not found")
    payload = f"Reservation: {reservation.reservation_id}"
    return {"payload": payload, "svg": qr_svg(payload)}


@router.patch("/reservations/{reservation_id}/decision")
def decide_reservation(reservation_id: int, decision: str, db: Session = Depends(get_db),
                       actor: User = Depends(allow_roles("laboratory_technician"))):
    expire_reservations(db)
    lock_inventory(db)
    item = db.get(Reservation, reservation_id)
    if not item or item.status != "pending": raise HTTPException(404, "Pending reservation not found")
    unit = db.get(EquipmentUnit, item.unit_id)
    if decision not in ("approved", "rejected"): raise HTTPException(400, "Decision must be approved or rejected")
    if decision == "approved":
        equipment_type = db.get(EquipmentType, unit.type_id) if unit else None
        if not unit or unit.deleted_at or unit.status != "available" or not equipment_type or not equipment_type.is_active:
            raise HTTPException(409, "Equipment is no longer available")
        unit.status = "reserved"
    item.status = decision
    item.decided_by_user_id = actor.user_id
    item.decided_at = datetime.now(timezone.utc)
    log(db, actor, decision, "reservation", reservation_id); db.commit()
    return item


@router.delete("/reservations/{reservation_id}")
def cancel_reservation(reservation_id: int, db: Session = Depends(get_db), actor: User = Depends(current_user)):
    expire_reservations(db)
    lock_inventory(db)
    item = db.get(Reservation, reservation_id)
    if not item: raise HTTPException(404, "Reservation not found")
    profile = student_profile(db, actor.user_id)
    if actor.role == "student" and (not profile or item.student_id != profile.student_id):
        raise HTTPException(403, "You can only cancel your own reservation")
    if actor.role not in ("student", "manager", "laboratory_technician"):
        raise HTTPException(403, "You cannot cancel reservations")
    if actor.role == "student" and item.status != "pending":
        raise HTTPException(400, "Students can only cancel pending requests")
    if item.status not in ("pending", "approved"): raise HTTPException(400, "Reservation cannot be cancelled")
    if item.status == "approved":
        release_unit(db, item.unit_id)
    item.status = "cancelled"; item.cancelled_at = datetime.now(timezone.utc)
    log(db, actor, "cancel", "reservation", reservation_id); db.commit()
    return {"message": "Reservation cancelled"}


# Loans, returns and manual fines.
@router.post("/loans/issue/{reservation_id}")
def issue_loan(reservation_id: int, db: Session = Depends(get_db),
               actor: User = Depends(allow_roles("manager", "laboratory_technician"))):
    expire_reservations(db)
    lock_inventory(db)
    reservation = db.get(Reservation, reservation_id)
    if not reservation or reservation.status != "approved": raise HTTPException(400, "Reservation is not approved")
    if campus_today() != reservation.pickup_date:
        raise HTTPException(400, "Equipment can only be picked up on the reserved pickup date")
    unit = db.get(EquipmentUnit, reservation.unit_id)
    if not unit or unit.deleted_at or unit.status != "reserved":
        raise HTTPException(409, "Equipment is not reserved for this request")
    loan = Loan(unit_id=unit.unit_id, student_id=reservation.student_id, reservation_id=reservation.reservation_id,
                issued_by_user_id=actor.user_id, due_at=reservation.planned_return_at)
    db.add(loan); reservation.status = "fulfilled"; unit.status = "on_loan"
    db.flush()
    log(db, actor, "issue", "loan", loan.loan_id, loan_audit_details(db, loan))
    db.commit()
    return loan


@router.get("/loans")
def list_loans(window: Annotated[ListWindow, Depends()],
               unit_id: int | None = Query(None, ge=1, le=MAX_RECORD_ID), active_only: bool = False,
               db: Session = Depends(get_db), actor: User = Depends(current_user)):
    query = with_record_names(Loan)
    if unit_id is not None:
        query = query.where(Loan.unit_id == unit_id)
    if active_only:
        query = query.where(Loan.returned_at.is_(None))
    if actor.role == "student":
        profile = student_profile(db, actor.user_id)
        query = query.where(Loan.student_id == (profile.student_id if profile else -1))
    elif actor.role not in ("manager", "laboratory_technician"):
        raise HTTPException(403, "You cannot view loans")
    return record_page(db, query, Loan, Loan.loan_id, window)


@router.get("/loans/{loan_id}")
def get_loan(loan_id: int, db: Session = Depends(get_db), actor: User = Depends(current_user)):
    item = db.get(Loan, loan_id)
    if not item:
        raise HTTPException(404, "Loan not found")
    if actor.role == "student":
        profile = student_profile(db, actor.user_id)
        if not profile or item.student_id != profile.student_id:
            raise HTTPException(404, "Loan not found")
    elif actor.role not in ("manager", "laboratory_technician"):
        raise HTTPException(403, "You cannot view loans")
    return named_detail(db, with_record_names(Loan).where(Loan.loan_id == loan_id))


@router.post("/loans/{loan_id}/return")
def return_loan(loan_id: int, data: ReturnInput, db: Session = Depends(get_db),
                actor: User = Depends(allow_roles("manager", "laboratory_technician"))):
    lock_inventory(db)
    loan = db.get(Loan, loan_id)
    if not loan or loan.returned_at: raise HTTPException(404, "Open loan not found")
    loan.returned_at = datetime.now(timezone.utc); loan.received_by_user_id = actor.user_id
    loan.return_condition = data.return_condition; loan.notes = data.notes
    unit = db.get(EquipmentUnit, loan.unit_id)
    existing_ticket = open_repair(db, unit.unit_id)
    created_fines = []
    if data.return_condition == "damaged":
        unit.status = "in_repair"; unit.condition = "worn"
        if not existing_ticket:
            ticket = RepairTicket(unit_id=unit.unit_id, loan_id=loan.loan_id,
                                  damage_description=data.notes or "Damage reported during return",
                                  reported_by_user_id=actor.user_id)
            db.add(ticket)
        damage_fine = Fine(
            loan_id=loan.loan_id, type="damage", amount=15.00,
            reason="Equipment was returned damaged",
        )
        db.add(damage_fine)
        db.flush()
        created_fines.append({"fine_id": damage_fine.fine_id, "type": "damage", "amount": 15.00})
    elif existing_ticket:
        # A student may already have reported damage before returning the item.
        unit.status = "in_repair"
    else:
        unit.status = "out_of_service" if unit.deleted_at else "available"

    late_days = max(0, (campus_today() - loan.due_at).days)
    if late_days:
        late_amount = float(late_days * 2)
        late_fine = Fine(
            loan_id=loan.loan_id, type="late_return", amount=late_amount,
            reason=f"Returned {late_days} day(s) late (€2.00 per day)",
        )
        db.add(late_fine)
        db.flush()
        created_fines.append({"fine_id": late_fine.fine_id, "type": "late_return", "amount": late_amount})

    log(db, actor, "return", "loan", loan_id, {
        **loan_audit_details(db, loan),
        "returned_at": loan.returned_at.isoformat(),
        "return_condition": loan.return_condition,
        "fines_created": created_fines,
    })
    db.commit()
    return {"message": "Return recorded", "equipment_status": unit.status, "fines_created": created_fines}


@router.get("/fines")
def list_fines(window: Annotated[ListWindow, Depends()], db: Session = Depends(get_db), actor: User = Depends(current_user)):
    query = with_record_names(Fine)
    if actor.role == "student":
        profile = student_profile(db, actor.user_id)
        loans = select(Loan.loan_id).where(Loan.student_id == (profile.student_id if profile else -1))
        query = query.where(Fine.loan_id.in_(loans))
    elif actor.role not in ("manager", "laboratory_technician"):
        raise HTTPException(403, "You cannot view fines")
    return record_page(db, query, Fine, Fine.fine_id, window)


@router.get("/fines/summary")
def fine_summary(db: Session = Depends(get_db), _=Depends(allow_roles("manager"))):
    paid = Fine.paid_at.is_not(None) & Fine.waived_at.is_(None)
    unpaid = Fine.paid_at.is_(None) & Fine.waived_at.is_(None)
    total, paid_count, unpaid_count, collected = db.execute(select(
        func.count(Fine.fine_id),
        func.count(case((paid, 1))),
        func.count(case((unpaid, 1))),
        func.coalesce(func.sum(case((paid, Fine.amount), else_=0)), 0),
    )).one()
    return {
        "total": total, "paid": paid_count, "unpaid": unpaid_count,
        "waived": total - paid_count - unpaid_count, "collected": round(collected, 2),
    }


@router.get("/fines/{fine_id}")
def get_fine(fine_id: int, db: Session = Depends(get_db), actor: User = Depends(current_user)):
    item = db.get(Fine, fine_id)
    if not item:
        raise HTTPException(404, "Fine not found")
    if actor.role == "student":
        profile = student_profile(db, actor.user_id)
        loan = db.get(Loan, item.loan_id)
        if not profile or not loan or loan.student_id != profile.student_id:
            raise HTTPException(404, "Fine not found")
    elif actor.role not in ("manager", "laboratory_technician"):
        raise HTTPException(403, "You cannot view fines")
    return named_detail(db, with_record_names(Fine).where(Fine.fine_id == fine_id))


@router.patch("/fines/{fine_id}/paid")
def pay_fine(fine_id: int, db: Session = Depends(get_db),
             actor: User = Depends(allow_roles("manager", "laboratory_technician"))):
    lock_inventory(db)
    item = db.get(Fine, fine_id)
    if not item: raise HTTPException(404, "Fine not found")
    if item.paid_at or item.waived_at:
        raise HTTPException(409, "This fine has already been resolved")
    item.paid_at = datetime.now(timezone.utc)
    log(db, actor, "mark_paid", "fine", fine_id); db.commit(); return item


@router.patch("/fines/{fine_id}/waive")
def waive_fine(fine_id: int, reason: str, db: Session = Depends(get_db),
               actor: User = Depends(allow_roles("manager"))):
    lock_inventory(db)
    item = db.get(Fine, fine_id)
    if not item: raise HTTPException(404, "Fine not found")
    if item.paid_at or item.waived_at:
        raise HTTPException(409, "This fine has already been resolved")
    if not reason.strip():
        raise HTTPException(400, "Enter a reason for waiving this fine")
    item.waived_at = datetime.now(timezone.utc); item.waived_by_user_id = actor.user_id; item.reason = reason
    log(db, actor, "waive", "fine", fine_id); db.commit(); return item


# Repairs and restocking.
@router.post("/loans/{loan_id}/damage")
def student_report_damage(loan_id: int, data: DamageReportInput, db: Session = Depends(get_db),
                          actor: User = Depends(allow_roles("student"))):
    lock_inventory(db)
    profile = student_profile(db, actor.user_id)
    loan = db.get(Loan, loan_id)
    if not profile or not loan or loan.student_id != profile.student_id:
        raise HTTPException(404, "Active loan not found")
    if loan.returned_at:
        raise HTTPException(400, "You can only report damage for equipment you currently have on loan")
    unit = db.get(EquipmentUnit, loan.unit_id)
    if not unit or unit.deleted_at:
        raise HTTPException(400, "This equipment is unavailable")
    if open_repair(db, unit.unit_id):
        raise HTTPException(409, "A repair has already been reported for this equipment")
    item = RepairTicket(unit_id=unit.unit_id, loan_id=loan.loan_id,
                        damage_description=data.damage_description, reported_by_user_id=actor.user_id)
    unit.condition = "worn"
    db.add(item); db.flush(); log(db, actor, "report_damage", "repair_ticket", item.repair_ticket_id)
    db.commit(); return item


@router.post("/repair-tickets")
def report_damage(data: RepairCreate, db: Session = Depends(get_db),
                  actor: User = Depends(allow_roles("manager", "laboratory_technician"))):
    expire_reservations(db)
    lock_inventory(db)
    unit = db.get(EquipmentUnit, data.unit_id)
    if not unit or unit.deleted_at:
        raise HTTPException(404, "Equipment not found")
    if unit.status == "reserved":
        raise HTTPException(409, "Cancel the approved reservation before reporting damage")
    if open_repair(db, unit.unit_id):
        raise HTTPException(409, "A repair has already been reported for this equipment")
    loan = active_loan(db, unit.unit_id)
    if data.loan_id is not None:
        linked_loan = db.get(Loan, data.loan_id)
        if not linked_loan or linked_loan.unit_id != unit.unit_id or (loan and loan.loan_id != data.loan_id):
            raise HTTPException(400, "Choose a loan for this equipment")
    if not loan:
        unit.status = "in_repair"
    item = RepairTicket(unit_id=unit.unit_id, loan_id=loan.loan_id if loan else data.loan_id,
                        damage_description=data.damage_description, reported_by_user_id=actor.user_id)
    db.add(item); db.flush(); log(db, actor, "report_damage", "repair_ticket", item.repair_ticket_id)
    db.commit(); return item


@router.get("/repair-tickets")
def list_repairs(window: Annotated[ListWindow, Depends()], db: Session = Depends(get_db), actor: User = Depends(current_user)):
    if actor.role not in ("manager", "laboratory_technician", "maintenance_technician"):
        raise HTTPException(403, "You cannot view repair tickets")
    return record_page(db, with_record_names(RepairTicket), RepairTicket, RepairTicket.repair_ticket_id, window)


@router.get("/repair-tickets/{ticket_id}")
def get_repair_ticket(ticket_id: int, db: Session = Depends(get_db), actor: User = Depends(current_user)):
    if actor.role not in ("manager", "laboratory_technician", "maintenance_technician"):
        raise HTTPException(403, "You cannot view repair tickets")
    item = db.get(RepairTicket, ticket_id)
    if not item:
        raise HTTPException(404, "Repair ticket not found")
    return named_detail(db, with_record_names(RepairTicket).where(RepairTicket.repair_ticket_id == ticket_id))


@router.patch("/repair-tickets/{ticket_id}/repaired")
def mark_repaired(ticket_id: int, db: Session = Depends(get_db),
                  actor: User = Depends(allow_roles("maintenance_technician"))):
    lock_inventory(db)
    item = db.get(RepairTicket, ticket_id)
    if not item or item.status != "pending": raise HTTPException(404, "Pending repair not found")
    if active_loan(db, item.unit_id):
        raise HTTPException(409, "Return the equipment before completing the repair")
    item.status = "repaired"; item.repaired_by_user_id = actor.user_id; item.repaired_at = datetime.now(timezone.utc)
    log(db, actor, "mark_repaired", "repair_ticket", ticket_id); db.commit(); return item


@router.patch("/repair-tickets/{ticket_id}/approve")
def approve_repair(ticket_id: int, db: Session = Depends(get_db),
                   actor: User = Depends(allow_roles("manager", "laboratory_technician"))):
    lock_inventory(db)
    item = db.get(RepairTicket, ticket_id)
    if not item or item.status != "repaired": raise HTTPException(400, "Repair has not been marked repaired")
    if active_loan(db, item.unit_id):
        raise HTTPException(409, "Return the equipment before approving the repair")
    item.status = "approved"; item.repair_approved_by_user_id = actor.user_id
    item.repair_approved_at = datetime.now(timezone.utc); item.resolved_at = datetime.now(timezone.utc)
    reopen_unit_after_repair(db, item.unit_id)
    log(db, actor, "approve_repair", "repair_ticket", ticket_id); db.commit(); return item


@router.patch("/repair-tickets/{ticket_id}/propose-unrepairable")
def propose_unrepairable(ticket_id: int, db: Session = Depends(get_db),
                         actor: User = Depends(allow_roles("maintenance_technician"))):
    lock_inventory(db)
    item = db.get(RepairTicket, ticket_id)
    if not item or item.status not in ("pending", "repaired"): raise HTTPException(400, "Ticket cannot be changed")
    item.status = "unrepairable_proposed"; item.unrepairable_proposed_by_user_id = actor.user_id
    item.unrepairable_proposed_at = datetime.now(timezone.utc)
    log(db, actor, "propose_unrepairable", "repair_ticket", ticket_id); db.commit(); return item


@router.patch("/repair-tickets/{ticket_id}/confirm-unrepairable")
def confirm_unrepairable(ticket_id: int, db: Session = Depends(get_db),
                         actor: User = Depends(allow_roles("manager", "laboratory_technician"))):
    lock_inventory(db)
    item = db.get(RepairTicket, ticket_id)
    if not item or item.status != "unrepairable_proposed": raise HTTPException(400, "No unrepairable proposal exists")
    if active_loan(db, item.unit_id):
        raise HTTPException(409, "Return the equipment before retiring it")
    item.status = "unrepairable"; item.unrepairable_confirmed_by_user_id = actor.user_id
    item.unrepairable_confirmed_at = datetime.now(timezone.utc); item.resolved_at = datetime.now(timezone.utc)
    unit = db.get(EquipmentUnit, item.unit_id); unit.status = "out_of_service"
    unit.deleted_at = datetime.now(timezone.utc)
    log(db, actor, "confirm_unrepairable", "repair_ticket", ticket_id); db.commit(); return item


@router.post("/restock-requests")
def request_restock(data: RestockCreate, db: Session = Depends(get_db),
                    actor: User = Depends(allow_roles("laboratory_technician"))):
    equipment = db.get(EquipmentType, data.type_id)
    if not equipment or not equipment.is_active:
        raise HTTPException(404, "Active equipment type not found")
    item = RestockRequest(**data.model_dump(), requested_by_user_id=actor.user_id)
    db.add(item)
    db.flush()
    log(db, actor, "create", "restock_request", item.restock_request_id, {
        "equipment": equipment.name,
        "equipment_type_id": item.type_id,
        "requested_quantity": item.requested_quantity,
        "status": item.status,
    })
    db.commit(); db.refresh(item); return item


@router.get("/restock-requests")
def list_restock(window: Annotated[ListWindow, Depends()], db: Session = Depends(get_db),
                 actor: User = Depends(allow_roles("manager", "laboratory_technician"))):
    return record_page(db, with_record_names(RestockRequest), RestockRequest, RestockRequest.restock_request_id, window)


@router.get("/restock-requests/{request_id}")
def get_restock_request(request_id: int, db: Session = Depends(get_db),
                        _=Depends(allow_roles("manager", "laboratory_technician"))):
    item = db.get(RestockRequest, request_id)
    if not item:
        raise HTTPException(404, "Restock request not found")
    return named_detail(db, with_record_names(RestockRequest).where(RestockRequest.restock_request_id == request_id))


@router.patch("/restock-requests/{request_id}/decision")
def decide_restock(request_id: int, decision: str, db: Session = Depends(get_db),
                   actor: User = Depends(allow_roles("manager"))):
    lock_inventory(db)
    item = db.get(RestockRequest, request_id)
    if not item or item.status != "proposed": raise HTTPException(404, "Proposed request not found")
    if decision not in ("approved", "rejected"): raise HTTPException(400, "Decision must be approved or rejected")
    item.status = decision; item.decided_by_user_id = actor.user_id; item.decided_at = datetime.now(timezone.utc)
    log(db, actor, decision, "restock_request", request_id); db.commit(); return item


@router.patch("/restock-requests/{request_id}/fulfill")
def fulfill_restock(request_id: int, db: Session = Depends(get_db),
                    actor: User = Depends(allow_roles("manager"))):
    """Receive approved stock and create its physical unit records in one transaction."""
    lock_inventory(db)
    item = db.get(RestockRequest, request_id)
    if not item or item.status != "approved":
        raise HTTPException(400, "Only approved restock requests can be fulfilled")

    requester = db.scalar(
        select(LaboratoryTechnician).where(
            LaboratoryTechnician.user_id == item.requested_by_user_id
        )
    )
    if not requester:
        raise HTTPException(409, "The requesting technician has no assigned laboratory")

    units = [
        EquipmentUnit(
            type_id=item.type_id,
            laboratory_id=requester.laboratory_id,
            status="available",
            condition="good",
        )
        for _ in range(item.requested_quantity)
    ]
    db.add_all(units)
    item.status = "fulfilled"
    db.flush()
    log(db, actor, "fulfill", "restock_request", request_id, {
        "type_id": item.type_id,
        "quantity_added": item.requested_quantity,
        "laboratory_id": requester.laboratory_id,
        "unit_ids": [unit.unit_id for unit in units],
    })
    db.commit()
    return {
        "message": f"{len(units)} equipment units added to inventory",
        "restock_request_id": request_id,
        "status": item.status,
        "quantity_added": len(units),
        "laboratory_id": requester.laboratory_id,
    }


@router.get("/audit-logs")
def audit_logs(window: Annotated[ListWindow, Depends()], entity: str | None = None,
               facets: bool = False, db: Session = Depends(get_db),
               _=Depends(allow_roles("manager"))):
    query = (
        select(AuditLog, User.email)
        .outerjoin(User, User.user_id == AuditLog.actor_user_id)
        .order_by(AuditLog.audit_log_id.desc())
    )
    if entity:
        query = query.where(AuditLog.entity == entity)
    if window.before is not None:
        query = query.where(AuditLog.audit_log_id < window.before)
    query = matching(query, window.q, AuditLog.entity, AuditLog.action, AuditLog.entity_id,
                     AuditLog.created_at, AuditLog.details, User.email)
    entries, has_more = window_rows(db, query, window)
    legacy_loan_ids = {
        int(entry.entity_id) for entry, _ in entries
        if entry.entity == "loan" and not entry.details and entry.entity_id.isdecimal()
    }
    legacy_loans = {
        loan["loan_id"]: loan for loan in named_records(
            db, with_record_names(Loan).where(Loan.loan_id.in_(legacy_loan_ids))
        )
    } if legacy_loan_ids else {}
    result = []
    for entry, actor_email in entries:
        details = dict(entry.details or {})
        if entry.entity == "loan" and not details and entry.entity_id.isdecimal():
            loan = legacy_loans.get(int(entry.entity_id))
            if loan:
                details = {
                    "equipment": loan["equipment_name"] or f"Unit #{loan['unit_id']}",
                    "unit_id": loan["unit_id"], "laboratory": loan["laboratory_name"],
                    "borrower": loan["student_name"], "student_id": loan["student_id"],
                    "reservation_id": loan["reservation_id"], "issued_at": loan["issued_at"].isoformat(),
                    "due_at": loan["due_at"].isoformat(),
                }
                if entry.action == "return" and loan["returned_at"]:
                    details.update(returned_at=loan["returned_at"].isoformat(), return_condition=loan["return_condition"])
        result.append({
            "audit_log_id": entry.audit_log_id, "actor_user_id": entry.actor_user_id,
            "actor_email": actor_email, "action": entry.action, "entity": entry.entity,
            "entity_id": entry.entity_id, "details": details, "created_at": entry.created_at,
        })
    payload = window_result(result, window, has_more)
    if window.limit is not None and has_more:
        payload["next_before"] = result[-1]["audit_log_id"]
    if facets and window.limit is not None:
        payload["entities"] = list(db.scalars(select(AuditLog.entity).distinct().order_by(AuditLog.entity)))
    return payload


@router.get("/dashboard/summary")
def dashboard_summary(db: Session = Depends(get_db), actor: User = Depends(
    allow_roles("manager", "laboratory_technician", "maintenance_technician", "student")
)):
    expire_reservations(db)
    inventory = dict(db.execute(
        select(EquipmentUnit.status, func.count()).where(EquipmentUnit.deleted_at.is_(None))
        .group_by(EquipmentUnit.status)
    ).all())
    metrics = {"equipment": sum(inventory.values())}
    if actor.role == "maintenance_technician":
        repair_counts = dict(db.execute(
            select(RepairTicket.status, func.count()).where(RepairTicket.status.in_(("pending", "repaired")))
            .group_by(RepairTicket.status)
        ).all())
        metrics.update(pending_repairs=repair_counts.get("pending", 0), repaired=repair_counts.get("repaired", 0))
        queue = named_records(db, with_record_names(RepairTicket).where(
            RepairTicket.status.in_(("pending", "repaired", "unrepairable_proposed"))
        ).order_by(RepairTicket.repair_ticket_id.desc()).limit(3))
        return {"metrics": metrics, "inventory": inventory, "queue": queue, "featured": []}

    booking_scope = []
    loan_scope = []
    if actor.role == "student":
        profile = student_profile(db, actor.user_id)
        student_id = profile.student_id if profile else -1
        booking_scope.append(Reservation.student_id == student_id)
        loan_scope.append(Loan.student_id == student_id)
    metrics.update(
        available=db.scalar(select(func.count()).select_from(EquipmentUnit).where(
            EquipmentUnit.type_id.in_(select(EquipmentType.type_id).where(EquipmentType.is_active.is_(True))),
            EquipmentUnit.status == "available", EquipmentUnit.deleted_at.is_(None),
        )),
        pending=db.scalar(select(func.count()).select_from(Reservation)
                          .where(*booking_scope, Reservation.status == "pending")),
        active_loans=db.scalar(select(func.count()).select_from(Loan).where(*loan_scope, Loan.returned_at.is_(None))),
    )
    if actor.role == "manager":
        restock_counts = dict(db.execute(
            select(RestockRequest.status, func.count()).where(RestockRequest.status.in_(("proposed", "approved")))
            .group_by(RestockRequest.status)
        ).all())
        metrics.update(restock=restock_counts.get("proposed", 0), awaiting_delivery=restock_counts.get("approved", 0))
    bookings = with_record_names(Reservation).where(*booking_scope).order_by(Reservation.reservation_id.desc()).limit(3)
    queue = named_records(db, bookings.where(Reservation.status.in_(("pending", "approved"))))
    if not queue and actor.role == "student":
        queue = named_records(db, bookings)
    featured = catalogue_page(
        db, ListWindow(limit=4, offset=0, before=None, q="", status=None), statuses=("available",),
    )["items"]
    return {"metrics": metrics, "inventory": inventory, "queue": queue, "featured": featured}
