"""Display fields for API records that reference other entities."""

from sqlalchemy import select

from app.models import (
    EquipmentCategory, EquipmentType, EquipmentUnit, Fine, Laboratory, LaboratoryTechnician, Loan,
    RepairTicket, Reservation, RestockRequest, Student, User,
)


def equipment_type_query():
    return (
        select(EquipmentType, EquipmentCategory.name.label("category_name"))
        .outerjoin(EquipmentCategory, EquipmentCategory.category_id == EquipmentType.category_id)
    )


def with_record_names(model):
    """Build a joined read query while retaining the record's original identifiers."""
    query = select(model)
    if model is RestockRequest:
        return (
            query.outerjoin(EquipmentType, EquipmentType.type_id == model.type_id)
            .outerjoin(User, User.user_id == model.requested_by_user_id)
            .add_columns(
                EquipmentType.name.label("equipment_name"),
                EquipmentType.image_path.label("equipment_image_path"),
                User.email.label("requester_email"),
            )
        )

    if model is Fine:
        query = query.outerjoin(Loan, Loan.loan_id == Fine.loan_id)
        unit_id = Loan.unit_id
        query = query.add_columns(Loan.unit_id.label("unit_id"))
    else:
        unit_id = model.unit_id

    if model is not EquipmentUnit:
        query = query.outerjoin(EquipmentUnit, EquipmentUnit.unit_id == unit_id)
    query = (
        query.outerjoin(EquipmentType, EquipmentType.type_id == EquipmentUnit.type_id)
        .outerjoin(Laboratory, Laboratory.laboratory_id == EquipmentUnit.laboratory_id)
        .add_columns(
            EquipmentType.name.label("equipment_name"),
            EquipmentType.image_path.label("equipment_image_path"),
            Laboratory.name.label("laboratory_name"),
        )
    )
    if model is EquipmentUnit:
        return query.outerjoin(
            EquipmentCategory, EquipmentCategory.category_id == EquipmentType.category_id
        ).add_columns(
            EquipmentCategory.name.label("category_name"),
            EquipmentType.model_number,
            EquipmentType.manufacturer,
            EquipmentType.requires_training,
            EquipmentType.description.label("equipment_description"),
            EquipmentType.specs.label("equipment_specs"),
            EquipmentType.default_loan_days,
            EquipmentType.is_active.label("equipment_type_active"),
            Laboratory.location.label("laboratory_location"),
        )
    if model is RepairTicket:
        return query.outerjoin(User, User.user_id == model.reported_by_user_id).add_columns(
            User.email.label("reporter_email")
        )

    student_id = Loan.student_id if model is Fine else model.student_id
    query = query.outerjoin(Student, Student.student_id == student_id).add_columns(
        (Student.first_name + " " + Student.last_name).label("student_name")
    )
    if model is Reservation:
        query = query.outerjoin(
            LaboratoryTechnician, LaboratoryTechnician.user_id == Reservation.decided_by_user_id
        ).add_columns(
            (LaboratoryTechnician.first_name + " " + LaboratoryTechnician.last_name).label("decided_by_name")
        )
    return query


def named_record(row):
    record = row[0]
    values = {column.key: getattr(record, column.key) for column in record.__table__.columns}
    return {**values, **{key: row._mapping[key] for key in row._fields[1:]}}


def named_records(db, query):
    return [named_record(row) for row in db.execute(query)]


def named_detail(db, query):
    row = db.execute(query).one()
    return named_record(row)
