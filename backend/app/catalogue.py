"""Catalogue summaries computed in SQL before individual assets are expanded."""

from sqlalchemy import String, case, cast, func, select

from app.models import EquipmentCategory, EquipmentType, EquipmentUnit, Laboratory
from app.query_pages import matching, window_result, window_rows


UNIT_STATUSES = ("available", "reserved", "on_loan", "in_repair", "out_of_service")


def catalogue_page(
    db, window, *, type_id=None, categories=(), laboratories=(), statuses=(),
    sort="name", filtered_counts=False, name_only=False, id_query="",
):
    stock = EquipmentUnit
    unit_filter = [stock.type_id == EquipmentType.type_id, stock.deleted_at.is_(None)]
    if laboratories:
        unit_filter.append(stock.laboratory_id.in_(laboratories))
    if statuses:
        unit_filter.append(stock.status.in_(statuses))

    query = (
        select(
            EquipmentType.type_id, EquipmentType.name, EquipmentType.model_number,
            EquipmentType.image_path, EquipmentCategory.name.label("category_name"),
        )
        .join(EquipmentCategory, EquipmentCategory.category_id == EquipmentType.category_id)
        .where(EquipmentType.is_active.is_(True))
    )
    if type_id is not None:
        query = query.where(EquipmentType.type_id == type_id)
    if categories:
        query = query.where(EquipmentType.category_id.in_(categories))
    if laboratories or statuses:
        query = query.where(select(stock.unit_id).where(*unit_filter).exists())
    if id_query:
        query = query.where(cast(EquipmentType.type_id, String).icontains(id_query, autoescape=True))
    fields = (EquipmentType.name,) if name_only else (
        EquipmentType.name, EquipmentType.manufacturer, EquipmentType.model_number,
        EquipmentType.type_id, EquipmentType.description, EquipmentCategory.name,
    )
    query = matching(query, window.q, *fields)

    order = []
    if sort == "location":
        first_lab = (
            select(func.min(func.lower(Laboratory.name)))
            .select_from(stock).join(Laboratory, Laboratory.laboratory_id == stock.laboratory_id)
            .where(stock.type_id == EquipmentType.type_id, stock.deleted_at.is_(None))
            .correlate(EquipmentType).scalar_subquery()
        )
        order.append(func.coalesce(first_lab, ""))
    elif sort == "status":
        availability = select(stock.unit_id).where(
            stock.type_id == EquipmentType.type_id, stock.deleted_at.is_(None), stock.status == "available"
        ).exists()
        order.append(case((availability, 0), else_=1))

    page, has_more = window_rows(db, query.order_by(*order, func.lower(EquipmentType.name), EquipmentType.type_id), window)
    type_ids = [row.type_id for row in page]
    metrics = {}
    if type_ids:
        by_lab = (
            select(
                stock.type_id.label("type_id"), stock.laboratory_id.label("laboratory_id"),
                func.count().label("total"),
                func.sum(case((stock.status == "available", 1), else_=0)).label("available"),
                func.sum(case((stock.status == "on_loan", 1), else_=0)).label("on_loan"),
                func.sum(case((stock.status == "in_repair", 1), else_=0)).label("in_repair"),
            )
            .where(stock.type_id.in_(type_ids), stock.deleted_at.is_(None))
            .group_by(stock.type_id, stock.laboratory_id)
        )
        if filtered_counts:
            if laboratories:
                by_lab = by_lab.where(stock.laboratory_id.in_(laboratories))
            if statuses:
                by_lab = by_lab.where(stock.status.in_(statuses))
        by_lab = by_lab.subquery()
        # Aggregate stock first so the name join runs once per type/laboratory pair.
        counts = (
            select(
                by_lab.c.type_id, func.sum(by_lab.c.total).label("total"),
                func.sum(by_lab.c.available).label("available"), func.sum(by_lab.c.on_loan).label("on_loan"),
                func.sum(by_lab.c.in_repair).label("in_repair"), func.count().label("lab_count"),
                func.min(Laboratory.name).label("first_lab"),
            )
            .outerjoin(Laboratory, Laboratory.laboratory_id == by_lab.c.laboratory_id)
            .group_by(by_lab.c.type_id)
        )
        metrics = {row.type_id: dict(row._mapping) for row in db.execute(counts)}

    empty_metrics = {"total": 0, "available": 0, "on_loan": 0, "in_repair": 0,
                     "lab_count": 0, "first_lab": None}
    items = [{**dict(row._mapping), **metrics.get(row.type_id, empty_metrics)} for row in page]
    return window_result(items, window, has_more)
