"""Role-specific dashboards backed by the same records as the work queues."""

from asyncio import gather
from datetime import datetime
from zoneinfo import ZoneInfo

from nicegui import ui

from .api import call, headers, is_role
from .components import empty_state, equipment_media, heading, status_pill
from .navigation import pages
from .pages import attach_equipment_details, record_cards


def metric(label, icon, value, on_click):
    with ui.button(on_click=on_click).props("flat no-caps").classes("metric-card").tooltip(label):
        with ui.column().classes("w-full items-start gap-2"):
            with ui.row().classes("w-full items-center no-wrap"):
                with ui.element("div").classes("metric-icon"):
                    ui.icon(icon)
                ui.icon("north_east", size="16px").classes("metric-arrow")
            ui.label(str(value) if value is not None else "Unavailable").classes(
                "metric-value" + (" metric-unavailable" if value is None else "")
            )
            ui.label(label).classes("metric-label")


@ui.refreshable
async def dashboard(open_page, first_name=None):
    student, manager, maintenance = (is_role(role) for role in ("student", "manager", "maint"))
    available = pages()
    data_pages = ["Equipment", "Repairs"] if maintenance else ["Equipment", "Reservations", "Loans"]
    if student:
        data_pages[-1] = "My loans"
    elif manager:
        data_pages += ["Repairs", "Restocking"]
    else:
        data_pages += ["Repairs"]

    auth_headers = headers()
    responses = await gather(*(
        call("GET", available[page][1], quiet=True, auth_headers=auth_headers)
        for page in data_pages
    ))
    records = {
        page: rows if ok and isinstance(rows, list) else None
        for page, (ok, rows) in zip(data_pages, responses)
    }

    def count(page, keep=lambda row: True):
        data = records.get(page)
        return sum(keep(row) for row in data) if data is not None else None

    with ui.row().classes("dashboard-heading w-full items-center justify-between"):
        intro = (
            "Find equipment and keep track of your requests." if student else
            "Review repair work and keep equipment ready." if maintenance else
            "Review equipment, reservations and laboratory operations."
        )
        heading(f"Welcome, {first_name}" if first_name else "Dashboard", intro)
        with ui.row().classes("items-center gap-2"):
            ui.label(datetime.now(ZoneInfo("Europe/Berlin")).strftime("%A, %d %B %Y")).classes("dashboard-clock")
            ui.button(icon="refresh", on_click=dashboard.refresh).props('flat round aria-label="Refresh dashboard"')

    loan_page = "My loans" if student else "Loans"
    with ui.element("section").classes("metric-grid").props('aria-label="Workspace metrics"'):
        metric("Equipment units", "science", count("Equipment"), lambda: open_page("Equipment"))
        if maintenance:
            metric("Pending repairs", "build", count("Repairs", lambda row: row["status"] == "pending"),
                   lambda: open_page("Repairs", "pending"))
            metric("Awaiting approval", "verified", count("Repairs", lambda row: row["status"] == "repaired"),
                   lambda: open_page("Repairs", "repaired"))
        else:
            metric("Available units", "check_circle", count("Equipment", lambda row: (
                row["status"] == "available" and row.get("equipment_type_active", True)
            )), lambda: open_page("Equipment", "available"))
            metric("Pending reservations", "event", count("Reservations", lambda row: row["status"] == "pending"),
                   lambda: open_page("Reservations", "pending"))
            metric("Active loans", "swap_horiz", count(loan_page, lambda row: not row["returned_at"]),
                   lambda: open_page(loan_page, "on_loan"))
            if manager:
                metric("Restock requests", "inventory_2", count("Restocking", lambda row: row["status"] == "proposed"),
                       lambda: open_page("Restocking", "proposed"))
                metric("Awaiting delivery", "local_shipping", count("Restocking", lambda row: row["status"] == "approved"),
                       lambda: open_page("Restocking", "approved"))

    # Keep operational context together: inventory distribution beside the live queue.
    with ui.element("section").classes("dashboard-operations-grid dashboard-student-operations" if student else "dashboard-operations-grid"):
        with ui.element("div").classes("dashboard-inventory-column"):
                inventory = records.get("Equipment") or []
                if not student and inventory:
                    states = (
                        ("Available", "available", "#6689A1"),
                        ("Reserved", "reserved", "#D68B45"),
                        ("On loan", "on_loan", "#477A9B"),
                        ("In repair", "in_repair", "#C46B62"),
                        ("Out of service", "out_of_service", "#8A969C"),
                    )
                    totals = {key: sum(1 for row in inventory if row.get("status") == key) for _, key, _ in states}
                    total = len(inventory)
                    with ui.element("section").classes("inventory-overview"):
                        with ui.row().classes("w-full items-center justify-between"):
                            with ui.column().classes("gap-1"):
                                ui.label("Inventory overview").classes("section-title")
                                ui.label("Current status of physical equipment").classes("profile-help")
                            ui.label(f"{total} units").classes("inventory-total")
                        if total:
                            with ui.element("div").classes("inventory-bar"):
                                for label, key, color in states:
                                    if totals[key]:
                                        ui.element("div").classes("inventory-segment").style(
                                            f"width:{totals[key] / total * 100:.2f}%;background:{color}"
                                        ).tooltip(f"{label}: {totals[key]}")
                        with ui.row().classes("inventory-legend w-full"):
                            for label, key, _ in states:
                                with ui.row().classes("items-center gap-2"):
                                    ui.label(f"{label} · {totals[key]}").classes("record-meta")
        with ui.element("div").classes("dashboard-queue-column"):
                queue_page = "Repairs" if maintenance else "Reservations"
                with ui.row().classes("w-full items-center justify-between"):
                    with ui.element("h2").classes("section-title"):
                        ui.label("Repair queue" if maintenance else "My reservations" if student else "Reservation queue")
                    ui.button("View all", icon="east", on_click=lambda: open_page(queue_page)).props("flat no-caps")
                queue = records.get(queue_page)
                if queue is None:
                    empty_state("sync_problem", "This queue could not be loaded", "Refresh the dashboard to try again.")
                else:
                    current = [row for row in queue if row["status"] in (
                        ("pending", "repaired", "unrepairable_proposed") if maintenance else ("pending", "approved")
                    )]
                    previews = current[:3] if not student else (current or queue)[:3]
                    icon, path, _, actions = available[queue_page]
                    if previews:
                        if not maintenance:
                            type_ok, equipment_types = await call("GET", "/equipment-types", quiet=True)
                            if type_ok:
                                attach_equipment_details(previews, inventory, equipment_types or [])
                        record_cards(previews, path, icon, actions, dashboard.refresh)
                    else:
                        empty_state("event_available" if not maintenance else "verified", "You're all caught up",
                                    "New repair tickets will appear here." if maintenance else "Upcoming reservations will appear here.")
    if maintenance:
        return
    with ui.row().classes("w-full items-center justify-between"):
        with ui.element("h2").classes("section-title"):
            ui.label("Available equipment")
        ui.button("Browse catalogue", icon="east", on_click=lambda: open_page("Equipment", "available")).props("flat no-caps")
    featured = {}
    for unit in records.get("Equipment") or []:
        if unit["status"] == "available" and unit.get("equipment_type_active", True):
            featured.setdefault(unit["type_id"], unit)
    if not featured:
        empty_state("science", "No equipment to preview",
                    "Refresh to try again." if records["Equipment"] is None else "Check the catalogue for all units.")
        return
    with ui.element("div").classes("catalogue-grid dashboard-preview"):
        for unit in list(featured.values())[:4]:
            with ui.element("article").classes("catalogue-card"):
                equipment_media(unit.get("equipment_image_path"), unit.get("category_name"))
                with ui.element("div").classes("catalogue-body"):
                    status_pill("available")
                    name = unit.get("equipment_name") or "Equipment"
                    ui.label(name).classes("record-title")
                    if unit.get("laboratory_name"):
                        ui.label(unit["laboratory_name"]).classes("record-meta")
                    available_count = sum(
                        1 for stock in records.get("Equipment") or []
                        if stock.get("type_id") == unit.get("type_id")
                        and stock.get("status") == "available"
                    )
                    ui.label(f"{available_count} available units").classes("record-meta")
                    with ui.element("div").classes("record-footer"):
                        ui.button("View equipment", icon="east", on_click=lambda row=unit: open_page(
                            "Equipment", "available", row["type_id"]
                        )).props("flat no-caps")
