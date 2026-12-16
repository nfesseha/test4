"""Role-specific dashboards backed by a bounded summary response."""

from datetime import datetime
from zoneinfo import ZoneInfo

from nicegui import ui

from .api import call, is_role
from .components import empty_state, equipment_media, status_pill
from .navigation import pages
from .pages import record_cards


def metric(label, icon, value, on_click):
    with ui.button(on_click=on_click).props("flat no-caps").classes("metric-card").tooltip(label):
        with ui.column().classes("w-full items-start gap-2"):
            with ui.row().classes("w-full items-center no-wrap"):
                with ui.element("div").classes("metric-icon"):
                    ui.icon(icon)
                ui.icon("north_east", size="16px").classes("metric-arrow")
            ui.label(f"{value:,}").classes("metric-value")
            ui.label(label).classes("metric-label")


def inventory_overview(totals, total):
    states = (
        ("Available", "available", "#448675"),
        ("Reserved", "reserved", "#D68B45"),
        ("On loan", "on_loan", "#477A9B"),
        ("In repair", "in_repair", "#C46B62"),
        ("Out of service", "out_of_service", "#8A969C"),
    )
    with ui.element("section").classes("inventory-overview"):
        with ui.row().classes("w-full items-center justify-between"):
            with ui.column().classes("gap-1"):
                ui.label("Inventory overview").classes("section-title")
                ui.label("Current status of physical equipment").classes("profile-help")
            ui.label(f"{total:,} units").classes("inventory-total")
        with ui.element("div").classes("inventory-bar"):
            for label, key, color in states:
                count = totals.get(key, 0)
                if count:
                    ui.element("div").classes("inventory-segment").style(
                        f"width:{count / total * 100:.2f}%;background:{color}"
                    ).tooltip(f"{label}: {count:,}")
        with ui.row().classes("inventory-legend w-full"):
            for label, key, color in states:
                with ui.row().classes("items-center gap-1"):
                    ui.element("span").classes("inventory-swatch").style(f"background:{color}")
                    ui.label(f"{label} · {totals.get(key, 0):,}").classes("record-meta")


@ui.refreshable
async def dashboard(open_page, first_name=None):
    student, manager, maintenance = (is_role(role) for role in ("student", "manager", "maint"))
    description = (
        "Find equipment and manage your reservations and loans." if student else
        "Review repair tickets and track equipment that needs attention." if maintenance else
        "Track reservations, equipment availability, and lab operations."
    )
    destination, action = ("Repairs", "Open repair queue") if maintenance else ("Equipment", "Browse equipment")
    with ui.element("section").classes("dashboard-hero"):
        with ui.column().classes("hero-content"):
            with ui.element("h1").classes("hero-title"):
                ui.label(f"Welcome, {first_name}" if first_name else "Your lab workspace")
            ui.label(description).classes("hero-copy")
            ui.button(action, icon="east", on_click=lambda: open_page(destination)).props("unelevated no-caps").classes("hero-action")
        with ui.row().classes("hero-tools items-center no-wrap"):
            ui.label(datetime.now(ZoneInfo("Europe/Berlin")).strftime("%a, %d %b %Y")).classes("dashboard-clock")
            ui.button(icon="refresh", on_click=dashboard.refresh).props('flat round dense aria-label="Refresh dashboard"')

    with ui.row().classes("items-center gap-2").props('role="status"') as loading:
        ui.spinner(size="sm")
        ui.label("Loading dashboard…").classes("profile-help")
    ok, summary = await call("GET", "/dashboard/summary", quiet=True)
    if loading.is_deleted:
        return
    loading.delete()
    if not ok or not isinstance(summary, dict):
        empty_state("sync_problem", "Dashboard could not be loaded", "Use Refresh to try again.")
        return

    counts = summary["metrics"]
    loan_page = "My loans" if student else "Loans"
    with ui.element("section").classes("metric-grid").props('aria-label="Workspace metrics"'):
        if not student:
            metric("Equipment units", "science", counts["equipment"], lambda: open_page("Equipment"))
        if maintenance:
            metric("Pending repairs", "build", counts["pending_repairs"], lambda: open_page("Repairs", "pending"))
            metric("Awaiting approval", "verified", counts["repaired"], lambda: open_page("Repairs", "repaired"))
        else:
            metric("Available units", "check_circle", counts["available"], lambda: open_page("Equipment", "available"))
            metric("Pending reservations", "event", counts["pending"], lambda: open_page("Reservations", "pending"))
            metric("Active loans", "swap_horiz", counts["active_loans"], lambda: open_page(loan_page, "on_loan"))
            if manager:
                metric("Restock requests", "inventory_2", counts["restock"], lambda: open_page("Restocking", "proposed"))
                metric("Awaiting delivery", "local_shipping", counts["awaiting_delivery"], lambda: open_page("Restocking", "approved"))

    with ui.element("section").classes("dashboard-operations-grid"):
        if not student and counts["equipment"]:
            inventory_overview(summary["inventory"], counts["equipment"])
        with ui.element("section").classes("dashboard-queue-panel"):
            queue_page = "Repairs" if maintenance else "Reservations"
            with ui.row().classes("w-full items-center justify-between"):
                with ui.element("h2").classes("section-title"):
                    ui.label("Repair queue" if maintenance else "My reservations" if student else "Reservation queue")
                with ui.row().classes("items-center gap-2"):
                    if is_role("manager", "lab"):
                        ui.button("Find reservation", icon="qr_code_scanner", on_click=lambda: open_page(
                            "Reservations", focus_lookup=True,
                        )).props("outline no-caps")
                    ui.button("View all", icon="east", on_click=lambda: open_page(queue_page)).props("flat no-caps")
            if summary["queue"]:
                icon, path, _, actions = pages()[queue_page]
                record_cards(summary["queue"], path, icon, actions, dashboard.refresh, compact=True)
            else:
                empty_state("verified" if maintenance else "event_available", "You're all caught up",
                            "New repair tickets will appear here." if maintenance else "Upcoming reservations will appear here.")
    if maintenance:
        return
    with ui.row().classes("w-full items-center justify-between"):
        with ui.element("h2").classes("section-title"):
            ui.label("Available equipment")
        ui.button("Browse catalogue", icon="east", on_click=lambda: open_page("Equipment", "available")).props("flat no-caps")
    if not summary["featured"]:
        empty_state("science", "No equipment to preview", "Check the catalogue for all units.")
        return
    with ui.element("div").classes("catalogue-grid dashboard-preview"):
        for item in summary["featured"]:
            with ui.element("article").classes("catalogue-card"):
                equipment_media(item.get("image_path"), item.get("category_name"))
                with ui.element("div").classes("catalogue-body"):
                    status_pill("available")
                    ui.label(item["name"]).classes("record-title")
                    if item.get("first_lab"):
                        ui.label(item["first_lab"]).classes("record-meta")
                    count = item["available"]
                    ui.label(f"{count:,} available").classes("record-meta")
                    with ui.element("div").classes("record-footer"):
                        ui.button("View equipment", icon="east", on_click=lambda row=item: open_page(
                            "Equipment", "available", row["type_id"]
                        )).props("flat no-caps")
