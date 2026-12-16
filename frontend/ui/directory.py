"""Administration directories with user-facing record fields."""

from nicegui import ui

from .api import asset_url, call, pk
from .audit import format_time, label
from .components import record_dialog, details_list, empty_state, heading, status_pill
from .forms import form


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

    ok, records = await call("GET", path, quiet=True)
    if not ok or not isinstance(records, list):
        empty_state("sync_problem", f"{title} could not be loaded", "Use Refresh to try again.")
        return

    rows = []
    for record in records:
        personal_name = " ".join(filter(None, (record.get("first_name"), record.get("last_name"))))
        name = (personal_name or record.get("email") if show_users else record.get("name")) or f"Unnamed {singular}"
        description = ""
        status = ""
        if show_users:
            description = label(record.get("role") or "Unknown role")
            status = "Active" if record.get("is_active") else "Inactive"
        elif path == "/laboratories":
            description = record.get("location") or "Location unavailable"
        elif path == "/study-programs":
            description = label(record.get("degree_level") or "Degree level unavailable")
        elif show_students:
            description = record.get("study_program_name") or "Study program unavailable"
        rows.append((name, description, status, record))

    with ui.row().classes("equipment-toolbar w-full items-center gap-3"):
        search = ui.input(search_label).props("outlined dense clearable").classes("flex-1")
        group_filter = None
        status_filter = None
        if show_users or path == "/study-programs":
            groups = sorted({description for _, description, _, _ in rows})
            group_filter = ui.select(groups, label="Role" if show_users else "Degree level").props(
                "outlined dense clearable"
            ).classes("equipment-filter")
        if show_users:
            status_filter = ui.select(["Active", "Inactive"], label="Status").props(
                "outlined dense clearable"
            ).classes("equipment-filter")

    async def show_details(record, name, description, status):
        selected = {**record, "id": pk(record, path)}
        history = None
        if show_students:
            ok, history = await call(
                "GET", f"/students/{record['student_id']}/history", quiet=True
            )
            if not ok:
                history = None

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
                if history is None:
                    ui.label("Student history could not be loaded.").classes("profile-help")
                else:
                    reservations = history.get("reservations", [])
                    loans = history.get("loans", [])
                    fines = history.get("fines", [])
                    with ui.column().classes("student-history w-full gap-3"):
                        with ui.expansion(f"Reservations · {len(reservations)}", icon="event"):
                            if not reservations:
                                ui.label("No reservation history.").classes("profile-help")
                            for item in reservations:
                                with ui.element("article").classes("history-record"):
                                    with ui.row().classes("w-full items-center justify-between"):
                                        ui.label(item.get("equipment_name", "Equipment")).classes("history-record-title")
                                        status_pill(label(item.get("status", "unknown")).lower())
                                    ui.label(f"Pickup · {item.get('pickup_date', '—')}  |  Return · {item.get('planned_return_at', '—')}").classes("record-meta")
                        with ui.expansion(f"Loans · {len(loans)}", icon="swap_horiz"):
                            if not loans:
                                ui.label("No loan history.").classes("profile-help")
                            for item in loans:
                                state = "Returned" if item.get("returned_at") else "On loan"
                                with ui.element("article").classes("history-record"):
                                    with ui.row().classes("w-full items-center justify-between"):
                                        ui.label(item.get("equipment_name", "Equipment")).classes("history-record-title")
                                        status_pill("returned" if item.get("returned_at") else "on_loan")
                                    ui.label(f"Due · {item.get('due_at', '—')}  |  Returned · {item.get('returned_at', 'Not yet returned')}").classes("record-meta")
                        with ui.expansion(f"Fines · {len(fines)}", icon="payments"):
                            if not fines:
                                ui.label("No fines.").classes("profile-help")
                            for item in fines:
                                state = "Waived" if item.get("waived_at") else "Paid" if item.get("paid_at") else "Unpaid"
                                with ui.element("article").classes("history-record"):
                                    with ui.row().classes("w-full items-center justify-between"):
                                        ui.label(f"€{item.get('amount', 0):,.2f}").classes("history-record-title")
                                        status_pill(state.lower())
                                    ui.label(f"{label(item.get('type', 'fine'))}  |  {item.get('reason') or 'No additional details'}").classes("record-meta")
            elif description:
                ui.label(description).classes("profile-help")

            async def perform(handler):
                dialog.close()
                await handler(selected, directory_page.refresh)

            with ui.row().classes("gap-2"):
                for action, action_icon, handler, visible in actions:
                    if visible(record) and (action != "Deactivate" or record.get("is_active")):
                        ui.button(action, icon=action_icon, on_click=lambda fn=handler: perform(fn)).props("flat no-caps")
                ui.button("Close", on_click=dialog.close).props("flat no-caps")
        dialog.open()

    @ui.refreshable
    def results(limit=24):
        query = (search.value or "").strip().casefold()
        matching = [
            (name, description, status, record)
            for name, description, status, record in rows
            if query in f"{name} {description} {record.get('email', '')} {record.get('matriculation_number', '')}".casefold()
            and (group_filter is None or not group_filter.value or description == group_filter.value)
            and (status_filter is None or not status_filter.value or status == status_filter.value)
        ]
        ui.label(f"{len(matching)} of {len(rows)} · {title.lower()}").classes("profile-help")
        if not matching:
            empty_state(icon, "No records match", "Try adjusting the filters." if rows else f"Added {title.lower()} will appear here.")
            return

        with ui.element("div").classes("collection-grid"):
            for name, description, status, record in sorted(matching, key=lambda row: row[0].casefold())[:limit]:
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
        if len(matching) > limit:
            ui.button("Show more", icon="expand_more", on_click=lambda: results.refresh(limit + 24)).props("outline no-caps")

    search.on_value_change(lambda: results.refresh())
    if group_filter is not None:
        group_filter.on_value_change(lambda: results.refresh())
    if status_filter is not None:
        status_filter.on_value_change(lambda: results.refresh())
    results()
