"""Manager audit history and per-event details."""

from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from nicegui import ui

from .api import call
from .components import record_dialog, details_list, empty_state, heading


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

    ok, events = await call("GET", "/audit-logs", quiet=True)
    if not ok or not isinstance(events, list):
        empty_state("sync_problem", "Audit history could not be loaded", "Use Refresh to try again.")
        return
    if not events:
        empty_state("history", "No recorded activity yet")
        return

    rows = []
    for event in events:
        details = event.get("details") or {}
        entity = event["entity"]
        action = event["action"]
        actor = event.get("actor_email") or "System account"
        reference = f"{label(entity)} record"
        rows.append({
            "id": event["audit_log_id"],
            "timestamp": format_time(event["created_at"]),
            "event": EVENT_NAMES.get((entity, action), f"{label(action)} · {label(entity)}"),
            "actor": actor,
            "record": details.get("equipment") or details.get("account_name") or reference,
            "reference": reference,
            "category": label(entity),
        })
    events_by_id = {event["audit_log_id"]: event for event in events}

    with ui.row().classes("equipment-toolbar items-center"):
        search = ui.input("Search activity").props("outlined dense clearable debounce=180").classes("flex-1")
        category = ui.select(
            sorted({row["category"] for row in rows}), label="Record type",
        ).props("outlined dense clearable").classes("w-48")

    def show_details(row):
        entry = events_by_id[row["id"]]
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

    @ui.refreshable
    def results(limit=20):
        query = (search.value or "").strip().casefold()
        matching = [
            row for row in rows
            if (not category.value or category.value == row["category"])
            and query in " ".join(
                [str(value) for value in row.values()]
                + [str(value) for value in (events_by_id[row["id"]].get("details") or {}).values()]
            ).casefold()
        ]
        if not matching:
            empty_state("history", "No matching activity", "Try adjusting the search or record type.")
            return
        with ui.element("section").classes("activity-list w-full"):
            for row in matching[:limit]:
                with ui.element("article").classes("activity-event"):
                    with ui.element("div").classes("record-icon"):
                        ui.icon("history")
                    with ui.column().classes("activity-info gap-1"):
                        ui.label(row["event"]).classes("record-title")
                        ui.label(f"{row['actor']} · {row['record']}").classes("record-meta")
                    ui.label(row["timestamp"]).classes("record-meta")
                    ui.button("Details", icon="east", on_click=lambda item=row: show_details(item)).props("flat no-caps")
        if len(matching) > limit:
            ui.button("Show more", icon="expand_more", on_click=lambda: results.refresh(limit + 20)).props("outline no-caps")

    search.on_value_change(lambda: results.refresh())
    category.on_value_change(lambda: results.refresh())
    results()
