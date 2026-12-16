"""Administration directories with user-facing record fields."""

from nicegui import ui

from .api import asset_url, pk
from .audit import format_time, label
from .components import record_dialog, details_list, empty_state, heading, status_pill
from .forms import form
from .pagination import paged_results


DIRECTORIES = {
    "/categories": ("category", "label", "Search categories"),
    "/laboratories": ("laboratory", "meeting_room", "Search name or location"),
    "/study-programs": ("study program", "school", "Search study programs"),
    "/students": ("student", "school", "Search student name or matriculation number"),
    "/users": ("user", "person", "Search name, email or role"),
}


@ui.refreshable
async def directory_page(title, path, create, actions):
    singular, icon, search_label = DIRECTORIES[path]
    show_users = path == "/users"
    show_students = path == "/students"
    with ui.row().classes("dashboard-heading w-full items-center justify-between"):
        heading(title)
        with ui.row().classes("items-center gap-2"):
            ui.button(icon="refresh", on_click=directory_page.refresh).props(
                f'flat round aria-label="Refresh {title.lower()}"'
            )
            if create:
                ui.button(
                    f"Add {singular}", icon="add",
                    on_click=lambda: form("POST", path, f"Add {singular}", done=directory_page.refresh),
                ).props("unelevated no-caps")

    with ui.row().classes("equipment-toolbar w-full items-center gap-3"):
        search = ui.input(search_label).props("outlined dense clearable debounce=250").classes("flex-1")
        group_filter = None
        status_filter = None
        if show_users:
            roles = ("manager", "student", "laboratory_technician", "maintenance_technician")
            group_filter = ui.select({role: label(role) for role in roles}, label="Role")
            status_filter = ui.select({"active": "Active", "inactive": "Inactive"}, label="Status")
        elif path == "/study-programs":
            group_filter = ui.select({"bachelor": "Bachelor", "master": "Master"}, label="Degree level")
        for field in (group_filter, status_filter):
            if field is not None:
                field.props("outlined dense clearable").classes("equipment-filter")

    def filters():
        params = {"q": search.value or ""}
        if group_filter and group_filter.value:
            params["role" if show_users else "degree_level"] = group_filter.value
        if status_filter and status_filter.value:
            params["status"] = status_filter.value
        return params

    async def show_details(record, name, description, status):
        selected = {**record, "id": pk(record, path)}
        with record_dialog() as dialog:
            ui.label(name).classes("section-title")
            if show_users:
                status_pill(status.lower())
                details_list((("Email", record.get("email")), ("Role", description),
                              ("Last sign-in", format_time(record.get("last_login_at"))),
                              ("Laboratory", record.get("laboratory_name")),
                              ("Study program", record.get("study_program_name"))))
                if record.get("must_change_password"):
                    ui.label("Password change required").classes("profile-help")
            elif show_students:
                details_list((
                    ("Email", record.get("email")),
                    ("Matriculation number", record.get("matriculation_number")),
                    ("Study program", record.get("study_program_name")),
                ))
                with ui.column().classes("student-history w-full gap-3"):
                    history_section(record["student_id"], "reservations", "event")
                    history_section(record["student_id"], "loans", "swap_horiz")
                    history_section(record["student_id"], "fines", "payments")
            elif description:
                ui.label(description).classes("profile-help")

            async def perform(handler):
                dialog.close()
                await handler(selected, results)

            with ui.row().classes("gap-2"):
                for action, action_icon, handler, visible in actions:
                    if visible(record) and (action != "Deactivate" or record.get("is_active")):
                        ui.button(action, icon=action_icon, on_click=lambda fn=handler: perform(fn)).props("flat no-caps")
                ui.button("Close", on_click=dialog.close).props("flat no-caps")
        dialog.open()

    def render(records, _data):
        if not records:
            empty_state(icon, "No records match", "Try adjusting the filters.")
            return

        with ui.element("div").classes("collection-grid"):
            for record in records:
                personal_name = " ".join(filter(None, (record.get("first_name"), record.get("last_name"))))
                name = (personal_name or record.get("email") if show_users else record.get("name")) or f"Unnamed {singular}"
                description, status = "", ""
                if show_users:
                    description = label(record.get("role") or "Unknown role")
                    status = "Active" if record.get("is_active") else "Inactive"
                elif path == "/laboratories":
                    description = record.get("location") or "Location unavailable"
                elif path == "/study-programs":
                    description = label(record.get("degree_level") or "Degree level unavailable")
                elif show_students:
                    description = record.get("study_program_name") or "Study program unavailable"
                with ui.element("article").classes("record-card"):
                    with ui.row().classes("w-full items-center justify-between"):
                        if photo := asset_url(record.get("photo_path")):
                            with ui.avatar(size="38px").classes("header-avatar"):
                                ui.image(photo).props('alt=""')
                        elif show_students:
                            initials = "".join(part[0] for part in name.split()[:2]).upper() or "ST"
                            with ui.avatar(size="42px").classes("student-avatar"):
                                ui.label(initials)
                        else:
                            with ui.element("div").classes("record-icon"):
                                ui.icon(icon)
                        if status:
                            status_pill(status.lower())
                    with ui.element("h2").classes("record-title"):
                        ui.label(name)
                    if show_users and record.get("email") != name:
                        ui.label(record["email"]).classes("record-meta")
                    if description:
                        ui.label(description).classes("record-meta")
                    with ui.element("div").classes("record-footer"):
                        ui.button(
                            "Manage" if actions else "Details", icon="east",
                            on_click=lambda row=record, display=name, detail=description, state=status:
                                show_details(row, display, detail, state),
                        ).props("flat no-caps")
    results = paged_results(path, filters=filters, render=render)
    for field in (search, group_filter, status_filter):
        if field is not None:
            field.on_value_change(lambda: results())
    await results()


def history_section(student_id, section, icon):
    def render(items, _data):
        if not items:
            ui.label(f"No {section} recorded.").classes("profile-help")
            return
        for item in items:
            if section == "reservations":
                title = item.get("equipment_name") or "Equipment"
                status = item.get("status", "unknown")
                detail = f"Pickup · {item.get('pickup_date', '—')}  |  Return · {item.get('planned_return_at', '—')}"
            elif section == "loans":
                title = item.get("equipment_name") or "Equipment"
                status = "returned" if item.get("returned_at") else "on_loan"
                returned = format_time(item["returned_at"]) if item.get("returned_at") else "Not yet returned"
                detail = f"Due · {item.get('due_at', '—')}  |  Returned · {returned}"
            else:
                title = f"€{item.get('amount', 0):,.2f}"
                status = "waived" if item.get("waived_at") else "paid" if item.get("paid_at") else "unpaid"
                detail = f"{label(item.get('type', 'fine'))}  |  {item.get('reason') or 'No additional details'}"
            with ui.element("article").classes("history-record"):
                with ui.row().classes("w-full items-center justify-between"):
                    ui.label(title).classes("history-record-title")
                    status_pill(status)
                ui.label(detail).classes("record-meta")

    with ui.expansion(section.capitalize(), icon=icon).classes("w-full") as expansion:
        results = paged_results(
            f"/students/{student_id}/history", filters=lambda: {"section": section}, render=render, size=8,
        )
    loaded = False

    async def opened(event):
        nonlocal loaded
        if event.value and not loaded:
            loaded = True
            await results()

    expansion.on_value_change(opened)
