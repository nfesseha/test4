"""Bounded list queries for the web app, with opt-in pagination for API callers."""

from fastapi import Query
from sqlalchemy import String, case, cast, func, or_
from sqlalchemy.orm import aliased

from app.models import (
    AuditLog, EquipmentType, Fine, Laboratory, LaboratoryTechnician, Loan,
    RepairTicket, Reservation, RestockRequest, Student, User,
)
from app.read_models import named_record


class ListWindow:
    def __init__(
        self,
        limit: int | None = Query(None, ge=1, le=100),
        offset: int = Query(0, ge=0),
        before: int | None = Query(None, ge=1),
        q: str = Query("", max_length=200),
        status: str | None = Query(None, max_length=40),
    ):
        self.limit = limit
        self.offset = offset
        self.before = before
        self.q = q.strip()
        self.status = status


def matching(query, search, *fields):
    for word in search.split():
        query = query.where(or_(*(cast(field, String).icontains(word, autoescape=True) for field in fields)))
    return query


def window_rows(db, query, window):
    if window.limit is not None:
        query = query.offset(window.offset).limit(window.limit + 1)
    rows = db.execute(query).all()
    if window.limit is None:
        return rows, False
    return rows[:window.limit], len(rows) > window.limit


def window_result(rows, window, has_more):
    return {"items": rows, "has_more": has_more} if window.limit is not None else rows


def page_records(db, query, window, transform=named_record):
    if window.limit is None:
        return [transform(row) for row in db.execute(query)]
    rows, has_more = window_rows(db, query, window)
    return window_result([transform(row) for row in rows], window, has_more)


def record_page(db, query, model, key, window):
    status = getattr(model, "status", None)
    if model is Loan:
        status = case((Loan.returned_at.is_(None), "on_loan"), else_="returned")
    elif model is Fine:
        status = case(
            (Fine.waived_at.is_not(None), "waived"),
            (Fine.paid_at.is_not(None), "paid"),
            else_="unpaid",
        )
    if window.status and status is not None:
        # Keep the active-loan filter usable by the loan index.
        if model is Loan and window.status in ("on_loan", "returned"):
            query = query.where(Loan.returned_at.is_(None) if window.status == "on_loan" else Loan.returned_at.is_not(None))
        else:
            query = query.where(status == window.status)

    if window.q:
        fields = [key, EquipmentType.name]
        if model is not RestockRequest:
            fields.append(Laboratory.name)
        if model in (Reservation, Loan, Fine):
            fields.append(Student.first_name + " " + Student.last_name)
        fields.extend({
            Reservation: (Reservation.pickup_date, Reservation.planned_return_at,
                          Reservation.expiration_reason, LaboratoryTechnician.first_name, LaboratoryTechnician.last_name),
            Loan: (Loan.due_at, Loan.notes, Loan.return_condition),
            Fine: (Fine.type, Fine.amount, Fine.reason),
            RepairTicket: (RepairTicket.damage_description, User.email),
            RestockRequest: (RestockRequest.note, RestockRequest.requested_quantity, User.email),
        }[model])
        query = matching(query, window.q, *fields)
    return descending_records(db, query, key, window)


def descending_records(db, query, key, window):
    if window.before is not None:
        query = query.where(key < window.before)
    payload = page_records(db, query.order_by(key.desc()), window)
    if window.limit is not None and payload["has_more"]:
        payload["next_before"] = payload["items"][-1][key.key]
    return payload


def account_query():
    """Join profile and reference names without materializing every user profile."""
    from app.models import MaintenanceTechnician, Manager, StudyProgram

    models = (Student, LaboratoryTechnician, MaintenanceTechnician, Manager)
    profiles = [aliased(model) for model in models]
    student, laboratory, maintenance, _ = profiles
    query = User.__table__.select()
    for profile in profiles:
        query = query.outerjoin(profile, profile.user_id == User.user_id)
    lab_id = func.coalesce(laboratory.laboratory_id, maintenance.laboratory_id)
    first = func.coalesce(*(profile.first_name for profile in profiles))
    last = func.coalesce(*(profile.last_name for profile in profiles))
    query = (
        query.outerjoin(Laboratory, Laboratory.laboratory_id == lab_id)
        .outerjoin(StudyProgram, StudyProgram.study_program_id == student.study_program_id)
        .with_only_columns(
            User.user_id, User.email, User.role, User.is_active, User.must_change_password, User.last_login_at,
            first.label("first_name"), last.label("last_name"), lab_id.label("laboratory_id"),
            Laboratory.name.label("laboratory_name"), student.study_program_id,
            StudyProgram.name.label("study_program_name"),
            func.coalesce(*(profile.photo_path for profile in profiles)).label("photo_path"),
            maintain_column_froms=True,
        )
    )
    return query, first, last
