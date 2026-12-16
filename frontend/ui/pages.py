"""Clickable collections for reservations, loans, fines, repairs and restocking."""

from datetime import date, datetime

from nicegui import ui

from .api import call, is_role, pk
from .audit import format_time
from .components import record_dialog, details_list, empty_state, equipment_media, heading, status_name, status_pill
from .forms import form
from .pagination import paged_results
from .qr_labels import print_qr_label, scanned_id


RECORDS = {
    "/reservations": ("event", "Reservation", "Track pickup dates and review equipment requests.", "New reservation"),
    "/loans": ("swap_horiz", "Loan", "Track borrowed equipment, due dates and returns.", None),
    "/fines": ("payments", "Fine", "Review fees created automatically when equipment is returned late or damaged.", None),
    "/repair-tickets": ("build", "Repair ticket", "Follow damage reports from inspection to resolution.", "Report damage"),
    "/restock-requests": ("inventory_2", "Restock request", "Review inventory requests and decisions.", "Request stock"),
}


def calendar(value):
    """Format API date values whether they arrive as dates or ISO timestamps."""
    if not value:
        return None
    if isinstance(value, datetime):
        return value.strftime("%d %b %Y")
    if isinstance(value, date):
        return value.strftime("%d %b %Y")
    try:
        return date.fromisoformat(str(value)[:10]).strftime("%d %b %Y")
    except ValueError:
        return str(value)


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


def record_cards(rows, path, icon, actions, refresh, *, compact=False):
    singular = RECORDS[path][1]
    student = is_role("student")
    can_print_reservation = path == "/reservations" and student

    def reservation_qr_button(row, title, *, close=None):
        async def open_label():
            if close:
                close()
            await print_qr_label(path, row["id"], title)

        ui.button("Print reservation QR", icon="qr_code", on_click=open_label).props("outline no-caps")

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
                if can_print_reservation:
                    reservation_qr_button(row, title, close=dialog.close)
                ui.button("Close", on_click=dialog.close).props("flat no-caps")
        dialog.open()

    def detail_button(row, title, status, fields):
        has_actions = any(visible(row) for _, _, _, visible in actions)
        ui.button("Review" if has_actions else "Details", icon="east",
                  on_click=lambda: show_detail(row, title, status, fields)).props("flat no-caps")

    grid_class = "collection-grid collection-grid-large" if path in ("/reservations", "/loans", "/fines") else "collection-grid"
    if compact:
        grid_class = "queue-list"
    with ui.element("div").classes(grid_class):
        for record in rows:
            row = {**record, "id": pk(record, path)}
            status = record_status(row, path)
            title = row.get("equipment_name") or singular
            context = [("Laboratory", row.get("laboratory_name"))]
            if not student:
                context.append(("Borrower", row.get("student_name")))
            if path == "/reservations":
                context.insert(0, ("Reservation ID", row["id"]))
            elif path == "/loans" and not student:
                context.insert(0, ("Equipment unit ID", row.get("unit_id")))
            fields = record_fields(row, path)
            if compact:
                with ui.element("article").classes("queue-item"):
                    with ui.element("div").classes("record-icon"):
                        ui.icon(icon)
                    with ui.column().classes("queue-information gap-1"):
                        ui.label(title).classes("record-title")
                        if path == "/reservations":
                            caption = " · ".join(filter(None, (row.get("student_name") if not student else None,
                                                               calendar(row.get("pickup_date")))))
                        else:
                            caption = row.get("laboratory_name")
                        if caption:
                            ui.label(caption).classes("record-meta")
                    status_pill(status)
                    detail_button(row, title, status, context + fields)
                continue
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
                metadata = " · ".join(value for key, value in context if value and key in ("Laboratory", "Borrower"))
                if path == "/loans" and not student:
                    ui.label(f"Equipment: {row['unit_id']}").classes("record-meta")
                if metadata:
                    ui.label(metadata).classes("record-meta")
                with ui.column().classes("gap-1 w-full"):
                    summary_fields = fields[1:5] if path == "/reservations" else fields[:3] if path == "/fines" else fields[:2]
                    for label, value in summary_fields:
                        if value is not None:
                            ui.label(f"{label} · {value}").classes("record-meta record-summary")
                with ui.element("div").classes("record-footer"):
                    if can_print_reservation:
                        reservation_qr_button(row, title)
                    detail_button(row, title, status, context + fields)


STATUSES = {
    "/reservations": ("pending", "approved", "fulfilled", "rejected", "cancelled", "expired"),
    "/loans": ("on_loan", "returned"),
    "/fines": ("unpaid", "paid", "waived"),
    "/repair-tickets": ("pending", "repaired", "approved", "unrepairable_proposed", "unrepairable"),
    "/restock-requests": ("proposed", "approved", "fulfilled", "rejected"),
}


async def list_view(name, path, create, actions, *, initial_status=None, focus_lookup=False):
    icon, _, description, add_label = RECORDS[path]
    is_reservations = path == "/reservations"
    is_staff_loans = path == "/loans" and is_role("manager", "lab")
    show_fine_totals = path == "/fines" and is_role("manager")
    exact_id = None

    @ui.refreshable
    async def fine_totals():
        with ui.element("section").classes("w-full fine-overview") as overview:
            with ui.element("h2").classes("section-title"):
                ui.label("Fine payments")
            ok, data = await call("GET", "/fines/summary", quiet=True)
            if overview.is_deleted:
                return
            if not ok:
                ui.label("Payment totals could not be loaded. Use Refresh to try again.").classes("profile-help")
                return

            values = (
                ("payments", "Total collected", f"€{data['collected']:,.2f}"),
                ("receipt_long", "Total fines", data["total"]),
                ("check_circle", "Paid", data["paid"]),
                ("schedule", "Unpaid", data["unpaid"]),
                ("money_off", "Waived", data["waived"]),
            )
            with ui.element("div").classes("metric-grid"):
                for metric_icon, title, value in values:
                    with ui.column().classes("fine-metric gap-2"):
                        with ui.element("div").classes("metric-icon"):
                            ui.icon(metric_icon)
                        ui.label(f"{value:,}" if isinstance(value, int) else value).classes("metric-value")
                        ui.label(title).classes("metric-label")

    async def refresh_records():
        await results()
        if show_fine_totals:
            await fine_totals.refresh()

    with ui.row().classes("dashboard-heading w-full items-center justify-between"):
        heading(name, description)
        with ui.row().classes("items-center gap-2"):
            ui.button(icon="refresh", on_click=refresh_records).props('flat round aria-label="Refresh records"')
            if create and add_label:
                ui.button(add_label, icon="add", on_click=lambda: form(
                    "POST", path, add_label, done=refresh_records,
                )).props("unelevated no-caps")
    if show_fine_totals:
        await fine_totals()

    lookup = None
    if is_reservations or is_staff_loans:
        kind = "Reservation" if is_reservations else "Equipment"
        field_label = "Reservation ID" if is_reservations else "Equipment unit ID"
        button_label = "Find reservation" if is_reservations else "Find active loan"
        with ui.element("section").classes("exact-lookup w-full"):
            with ui.row().classes("w-full items-center gap-2"):
                ui.icon("qr_code_scanner", size="24px").classes("text-primary")
                lookup = ui.input(field_label, placeholder=f"{kind}: 123").props(
                    "outlined dense clearable autocomplete=off spellcheck=false"
                ).classes("flex-1")
                if focus_lookup:
                    lookup.props("autofocus")
                ui.button(button_label, on_click=lambda: find_exact()).props("unelevated no-caps")
            lookup_feedback = ui.label("Enter the ID or paste the scanned QR text.").classes("profile-help").props('role="status"')

    with ui.row().classes("equipment-toolbar items-center"):
        search = ui.input(
            "Search equipment, laboratory or borrower" if is_reservations else f"Search {name.lower()}"
        ).props("outlined dense clearable debounce=250").classes("flex-1")
        status = ui.select(
            {value: status_name(value) for value in STATUSES[path]}, value=initial_status, label="Status",
        ).props("outlined dense clearable").classes("equipment-filter")

    def filters():
        if exact_id is not None:
            return {"reservation_id": exact_id} if is_reservations else {"unit_id": exact_id, "active_only": True}
        params = {"q": search.value or ""}
        if status.value:
            params["status"] = status.value
        return params

    def render(rows, _data):
        if rows:
            record_cards(rows, path, icon, actions, refresh_records)
        elif exact_id is not None:
            text = f"No reservation with ID {exact_id}" if is_reservations else f"No active loan for equipment unit {exact_id}"
            empty_state(icon, text, "Check the scanned ID or clear the lookup to browse all records.")
        else:
            empty_state(icon, "No records to display", "Try adjusting the search or status.")

    results = paged_results(path, filters=filters, render=render, size=18)

    async def find_exact():
        nonlocal exact_id
        try:
            exact_id = scanned_id(lookup.value or "", kind)
        except ValueError:
            lookup_feedback.set_text(f"Enter a valid {field_label.lower()}, such as {kind}: 123.")
            return
        lookup_feedback.set_text(f"Showing the exact match for {kind.lower()} {exact_id}.")
        await results()

    async def clear_lookup(event):
        nonlocal exact_id
        if not (event.value or "").strip():
            lookup_feedback.set_text("Enter the ID or paste the scanned QR text.")
            if exact_id is not None:
                exact_id = None
                await results()

    async def apply_filters():
        nonlocal exact_id
        exact_id = None
        if lookup is not None:
            lookup.set_value("")
        await results()

    if lookup is not None:
        lookup.on("keydown.enter", find_exact)
        lookup.on_value_change(clear_lookup)
    search.on_value_change(apply_filters)
    status.on_value_change(apply_filters)
    await results()
