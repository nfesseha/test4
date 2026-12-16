"""Manager audit history and per-event details."""

from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from nicegui import ui

from .components import record_dialog, details_list, empty_state, heading
from .pagination import paged_results


EVENT_NAMES = {
    ("user", "create"): "Account created",
    ("user", "bootstrap"): "First manager created",
    ("user", "login"): "Signed in",
    ("loan", "issue"): "Equipment borrowed",
    ("loan", "return"): "Equipment returned",
    ("reservation", "request"): "Booking requested",
    ("restock_request", "create"): "Restock requested",
}


def format_time(value):
    if not value:
        return "—"
    try:
        timestamp = datetime.fromisoformat(value)
    except ValueError:
        return value
    if timestamp.tzinfo is None:
        timestamp = timestamp.replace(tzinfo=timezone.utc)
    return timestamp.astimezone(ZoneInfo("Europe/Berlin")).strftime("%d %b %Y, %H:%M:%S %Z")


def label(value):
    return value.replace("_", " ").capitalize()


@ui.refreshable
async def audit_page():
    with ui.row().classes("dashboard-heading w-full items-center justify-between"):
        heading("Audit log", "Review account activity and equipment history.")
        ui.button("Refresh", icon="refresh", on_click=audit_page.refresh).props("flat no-caps")

    with ui.row().classes("equipment-toolbar items-center"):
        search = ui.input("Search activity").props("outlined dense clearable debounce=250").classes("flex-1")
        category = ui.select({}, label="Record type").props("outlined dense clearable").classes("w-48")

    def filters():
        params = {"q": search.value or "", "facets": not category.options}
        if category.value:
            params["entity"] = category.value
        return params

    def show_details(row):
        entry = row["entry"]
        with record_dialog() as dialog:
            ui.label(row["event"]).classes("section-title")
            safe_details = {
                key: value for key, value in (entry.get("details") or {}).items()
                if not key.endswith("_id")
            }
            details_list((
                ("When", row["timestamp"]), ("Performed by", row["actor"]), ("Record", row["record"]),
                *((label(key), value) for key, value in safe_details.items()),
            ))
            ui.button("Close", on_click=dialog.close).props("flat no-caps")
        dialog.open()

    def render(events, data):
        if "entities" in data:
            category.set_options({entity: label(entity) for entity in data["entities"]})
        if not events:
            empty_state("history", "No matching activity", "Try adjusting the search or record type.")
            return
        with ui.element("section").classes("activity-list w-full"):
            for event in events:
                details = event.get("details") or {}
                entity, action = event["entity"], event["action"]
                row = {
                    "entry": event, "timestamp": format_time(event["created_at"]),
                    "event": EVENT_NAMES.get((entity, action), f"{label(action)} · {label(entity)}"),
                    "actor": event.get("actor_email") or "System account",
                    "record": details.get("equipment") or details.get("account_name") or f"{label(entity)} record",
                }
                with ui.element("article").classes("activity-event"):
                    with ui.element("div").classes("record-icon"):
                        ui.icon("history")
                    with ui.column().classes("activity-info gap-1"):
                        ui.label(row["event"]).classes("record-title")
                        ui.label(f"{row['actor']} · {row['record']}").classes("record-meta")
                    ui.label(row["timestamp"]).classes("record-meta")
                    ui.button("Details", icon="east", on_click=lambda item=row: show_details(item)).props("flat no-caps")

    results = paged_results("/audit-logs", filters=filters, render=render, size=20)
    search.on_value_change(lambda: results())
    category.on_value_change(lambda: results())
    await results()
