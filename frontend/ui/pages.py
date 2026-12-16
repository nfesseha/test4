"""Clickable collections for reservations, loans, fines, repairs and restocking."""

from asyncio import gather
from datetime import date

from nicegui import ui

from .api import call, is_role, pk
from .audit import format_time
from .components import record_dialog, details_list, empty_state, equipment_media, heading, status_name, status_pill
from .forms import form


RECORDS = {
    "/reservations": ("event", "Reservation", "Track pickup dates and review equipment requests.", "New reservation"),
    "/loans": ("swap_horiz", "Loan", "Track borrowed equipment, due dates and returns.", None),
    "/fines": ("payments", "Fine", "Review fees created automatically when equipment is returned late or damaged.", None),
    "/repair-tickets": ("build", "Repair ticket", "Follow damage reports from inspection to resolution.", "Report damage"),
    "/restock-requests": ("inventory_2", "Restock request", "Review inventory requests and decisions.", "Request stock"),
}



def attach_equipment_details(rows, units, equipment_types):
    """Add the equipment type name and photo to reservation/loan records."""
    unit_by_id = {row.get("unit_id"): row for row in units if row.get("unit_id") is not None}
    type_by_id = {row.get("type_id"): row for row in equipment_types if row.get("type_id") is not None}
    for row in rows:
        unit = unit_by_id.get(row.get("unit_id"))
        equipment_type = type_by_id.get(unit.get("type_id")) if unit else None
        if equipment_type:
            row["equipment_name"] = equipment_type.get("name") or row.get("equipment_name")
            row["equipment_image_path"] = equipment_type.get("image_path")


def calendar(value):
    return date.fromisoformat(value).strftime("%d %b %Y") if value else None


def record_status(row, path):
    if path == "/loans":
        return "returned" if row.get("returned_at") else "on_loan"
    if path == "/fines":
        return "waived" if row.get("waived_at") else "paid" if row.get("paid_at") else "unpaid"
    return row["status"]


def record_fields(row, path):
    if path == "/reservations":
        return [
            ("Requested on", format_time(row["created_at"]) if row.get("created_at") else None),
            ("Pickup", calendar(row.get("pickup_date"))),
            ("Planned return", calendar(row.get("planned_return_at"))),
            ("Decision by", row.get("decided_by_name")),
            ("Decision date", format_time(row["decided_at"]) if row.get("decided_at") else None),
            ("Expiry reason", row.get("expiration_reason")),
        ]
    if path == "/loans":
        return [
            ("Due", calendar(row.get("due_at"))),
            ("Issued", format_time(row["issued_at"]) if row.get("issued_at") else None),
            ("Returned", format_time(row["returned_at"]) if row.get("returned_at") else None),
            ("Return condition", status_name(row["return_condition"]) if row.get("return_condition") else None),
            ("Return notes", row.get("notes")),
        ]
    if path == "/fines":
        return [
            ("Amount", f"€{row['amount']:,.2f}"),
            ("Fine type", status_name(row["type"])),
            ("Reason", row.get("reason")),
            ("Paid", format_time(row["paid_at"]) if row.get("paid_at") else None),
            ("Waived", format_time(row["waived_at"]) if row.get("waived_at") else None),
        ]
    if path == "/repair-tickets":
        return [
            ("Damage report", row.get("damage_description")),
            ("Reported by", row.get("reporter_email")),
            ("Reported", format_time(row["reported_at"]) if row.get("reported_at") else None),
            ("Resolved", format_time(row["resolved_at"]) if row.get("resolved_at") else None),
        ]
    return [
        ("Requested quantity", row.get("requested_quantity")),
        ("Note", row.get("note")),
        ("Requested by", row.get("requester_email")),
        ("Decision date", format_time(row["decided_at"]) if row.get("decided_at") else None),
    ]


def record_cards(rows, path, icon, actions, refresh):
    singular = RECORDS[path][1]

    def show_detail(row, title, status, fields):
        with record_dialog() as dialog:
            ui.label(title).classes("section-title")
            status_pill(status)
            details_list(fields)

            async def perform(handler):
                dialog.close()
                await handler(row, refresh)

            with ui.row().classes("w-full items-center gap-2"):
                for label, action_icon, handler, visible in actions:
                    if visible(row):
                        ui.button(label, icon=action_icon, on_click=lambda fn=handler: perform(fn)).props("outline no-caps")
                ui.button("Close", on_click=dialog.close).props("flat no-caps")
        dialog.open()

    grid_class = "collection-grid collection-grid-large" if path in ("/reservations", "/loans", "/fines") else "collection-grid"
    with ui.element("div").classes(grid_class):
        for record in rows:
            row = {**record, "id": pk(record, path)}
            status = record_status(row, path)
            title = row.get("equipment_name") or singular
            context = [("Laboratory", row.get("laboratory_name"))]
            if not is_role("student"):
                context.append(("Borrower", row.get("student_name")))
            fields = record_fields(row, path)
            with ui.element("article").classes("record-card"):
                if path in ("/reservations", "/loans"):
                    equipment_media(row.get("equipment_image_path"), row.get("category_name"))
                with ui.row().classes("w-full items-center justify-between"):
                    if path == "/reservations":
                        ui.label(f"Reservation #{row['id']}").classes("text-sm text-grey-7")
                    else:
                        with ui.element("div").classes("record-icon"):
                            ui.icon(icon)
                    status_pill(status)
                with ui.element("h2").classes("record-title"):
                    ui.label(title)
                metadata = " · ".join(value for _, value in context if value)
                if metadata:
                    ui.label(metadata).classes("record-meta")
                with ui.column().classes("gap-1 w-full"):
                    summary_fields = fields[1:5] if path == "/reservations" else fields[:3] if path == "/fines" else fields[:2]
                    for label, value in summary_fields:
                        if value is not None:
                            ui.label(f"{label} · {value}").classes("record-meta record-summary")
                with ui.element("div").classes("record-footer"):
                    has_actions = any(visible(row) for _, _, _, visible in actions)
                    ui.button(
                        "Review" if has_actions else "Details", icon="east",
                        on_click=lambda item=row, name=title, state=status, facts=context + fields:
                            show_detail(item, name, state, facts),
                    ).props("flat no-caps")


async def list_view(name, path, create, actions, *, initial_status=None):
    icon, singular, description, add_label = RECORDS[path]

    @ui.refreshable
    async def content():
        ok, rows = await call("GET", path, quiet=True)
        if not ok or not isinstance(rows, list):
            empty_state("sync_problem", f"{name} could not be loaded", "Use Refresh to try again.")
            return

        if path in ("/reservations", "/loans"):
            unit_result, type_result = await gather(
                call("GET", "/equipment-units", quiet=True),
                call("GET", "/equipment-types", quiet=True),
            )
            if unit_result[0] and type_result[0]:
                attach_equipment_details(rows, unit_result[1] or [], type_result[1] or [])

        with ui.row().classes("equipment-toolbar items-center"):
            search = ui.input(
                "Search equipment, laboratory or borrower"
                if path == "/reservations" else f"Search {name.lower()}"
            ).props("clearable debounce=180").classes("flex-1")
            reservation_id = None
            if path == "/reservations":
                reservation_id = ui.input("Reservation ID").props(
                    "clearable debounce=180"
                ).classes("w-40")
            statuses = sorted({record_status(row, path) for row in rows} | ({initial_status} if initial_status else set()))
            status = ui.select(
                {value: status_name(value) for value in statuses}, value=initial_status, label="Status",
            ).props("outlined dense clearable").classes("equipment-filter")

        @ui.refreshable
        def results(limit=18):
            query = (search.value or "").strip().casefold()
            shown = [
                row for row in rows
                if (not status.value or record_status(row, path) == status.value)
                and (
                    not reservation_id
                    or not (reservation_id.value or "").strip()
                    or str(pk(row, path)).startswith((reservation_id.value or "").strip())
                )
                and query in " ".join(
                    str(value) for value in (
                        row.get("equipment_name"), row.get("laboratory_name"), row.get("student_name"),
                        pk(row, path), *(value for _, value in record_fields(row, path)),
                    ) if value is not None
                ).casefold()
            ]
            if not shown:
                empty_state(icon, f"No {name.lower()} to display",
                            "Try a different search or status." if rows else f"New {name.lower()} will appear here.")
                return
            ui.label(f"{len(shown)} {singular.lower() if len(shown) == 1 else name.lower()}").classes("profile-help")
            record_cards(shown[:limit], path, icon, actions, content.refresh)
            if len(shown) > limit:
                ui.button("Show more", icon="expand_more", on_click=lambda: results.refresh(limit + 18)).props("outline no-caps")

        search.on_value_change(lambda: results.refresh())
        if reservation_id:
            reservation_id.on_value_change(lambda: results.refresh())
        status.on_value_change(lambda: results.refresh())
        results()

    with ui.row().classes("dashboard-heading w-full items-center justify-between"):
        heading(name, description)
        with ui.row().classes("items-center gap-2"):
            ui.button(icon="refresh", on_click=content.refresh).props('flat round aria-label="Refresh records"')
            if create and add_label:
                ui.button(add_label, icon="add", on_click=lambda: form(
                    "POST", path, add_label, done=content.refresh
                )).props("unelevated no-caps")
    await content()
