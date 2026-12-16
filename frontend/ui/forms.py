"""OpenAPI-driven forms and reusable form actions."""

import base64
import json
from datetime import date, timedelta

from nicegui import ui

from .components import record_dialog
from .api import LOOKUPS, call, me, pk, upload as send_upload


_schema = None


async def spec() -> dict:
    global _schema
    if _schema is None:
        ok, data = await call("GET", "/openapi.json")
        if ok and isinstance(data, dict):
            _schema = data
    return _schema or {}


def resolve(doc: dict, schema: dict) -> dict:
    if "$ref" in schema:
        name = schema["$ref"].split("/")[-1]
        return resolve(doc, doc["components"]["schemas"][name])
    for key in ("anyOf", "allOf", "oneOf"):
        if key in schema:
            options = [item for item in schema[key] if item.get("type") != "null"]
            return resolve(doc, options[0]) if options else schema
    return schema


def label_of(row: dict, path: str) -> str:
    name = row.get("equipment_name") or row.get("name") or row.get("email")
    if path == "/equipment-units":
        reference = row.get("storage_location") if me().get("role") != "student" else None
    elif path == "/loans":
        reference = None
    elif path == "/students":
        reference = row.get("matriculation_number")
    else:
        reference = None
    context = row.get("laboratory_name") if path == "/equipment-units" else row.get("student_name")
    return " · ".join(str(part) for part in (name, context, reference) if part) or "Record"


async def lookup_options(path, params, search=""):
    ok, data = await call("GET", path, quiet=True, params={**params, "q": search, "limit": 35})
    if not ok or not isinstance(data, dict):
        return None
    return {pk(item, path): label_of(item, path) for item in data["items"]}


def searchable_lookup(widget, path, params):
    generation = 0

    async def find(event):
        nonlocal generation
        search = str(event.args or "").strip()[:200]
        generation += 1
        request = generation
        options = await lookup_options(path, params, search)
        if generation != request or widget.is_deleted or options is None:
            return
        selected = widget.value
        if selected is not None and selected not in options and selected in widget.options:
            options[selected] = widget.options[selected]
        widget.set_options(options, value=selected)

    widget.props("input-debounce=250")
    widget.on("input-value", find, js_handler="(value) => emit(value)")


def relevant(role: str, name: str) -> tuple[bool, str | None]:
    """Choose the user fields relevant to the selected account role."""
    student = role.startswith("student")
    technician = role.startswith(("lab", "maint"))
    if name == "employee_or_matriculation_number":
        return True, "Matriculation number" if student else "Employee number"
    if "matriculation" in name:
        return student, "Matriculation number"
    if "employee" in name:
        return not student, "Employee number"
    if "program" in name:
        return student, "Study program"
    if "lab" in name:
        return technician, "Laboratory"
    return True, None


IMAGE_ACCEPT = "image/jpeg,image/png,image/webp"
IMAGE_LIMIT = 5 * 1024 * 1024
JSON_ACCEPT = ".json,application/json"
JSON_LIMIT = 1024 * 1024


def file_picker(label, accept, limit, on_select, *, image_preview=False):
    """Stage a file in the form until the user confirms the action."""
    with ui.column().classes("w-full gap-2"):
        selected = ui.label("No file selected").classes("profile-help").props('role="status"')
        preview = ui.image().classes("w-full max-w-sm max-h-64 object-contain rounded-lg")
        preview.set_visibility(False)

        def select_file(event):
            content = event.content.read()
            content_type = event.type or "application/octet-stream"
            on_select((event.name, content, content_type))
            selected.set_text(event.name)
            if image_preview and content_type.startswith("image/"):
                encoded = base64.b64encode(content).decode("ascii")
                preview.set_source(f"data:{content_type};base64,{encoded}")
                preview.set_visibility(True)
            else:
                preview.set_visibility(False)
            picker.reset()
            clear.set_visibility(True)

        def clear_file():
            on_select(None)
            selected.set_text("No file selected")
            preview.set_visibility(False)
            clear.set_visibility(False)

        picker = ui.upload(
            label=label, on_upload=select_file, max_file_size=limit, auto_upload=True,
            on_rejected=lambda: ui.notify("Choose a supported file within the size limit.", type="warning"),
        ).props(f'accept="{accept}" hide-upload-btn').classes("w-full")
        clear = ui.button("Clear selection", on_click=clear_file).props("flat dense no-caps")
        clear.set_visibility(False)
def specifications_from_file(file):
    if not file:
        return None
    name, content, _ = file
    if not name.lower().endswith(".json"):
        raise ValueError("Choose a .json specifications file.")
    try:
        specifications = json.loads(content)
        json.dumps(specifications, allow_nan=False, ensure_ascii=False).encode("utf-8")
    except (ValueError, RecursionError):
        raise ValueError("Specifications must contain a valid JSON object.") from None
    if not isinstance(specifications, dict):
        raise ValueError("Specifications must contain a valid JSON object.")
    return specifications


def confirm_file_upload(path, title, *, accept, limit, help_text, field="photo", done=None):
    """Let the user confirm or cancel before changing the saved file."""
    file = None
    with record_dialog("form-card") as dialog:
        ui.label(title).classes("section-title")
        ui.label(help_text).classes("profile-help")

        def stage(selection):
            nonlocal file
            file = selection
            confirm.set_enabled(file is not None)

        async def submit():
            if file is None or not confirm.enabled:
                return
            confirm.disable()
            confirm.props("loading")
            cancel.disable()
            dialog.props("persistent")
            try:
                ok, _ = await send_upload(path, *file, field=field)
            finally:
                if not confirm.is_deleted:
                    confirm.enable()
                    confirm.props(remove="loading")
                    cancel.enable()
                    dialog.props(remove="persistent")
            if ok:
                dialog.close()
                ui.notify("File uploaded", type="positive")
                if done:
                    result = done()
                    if hasattr(result, "__await__"):
                        await result

        file_picker(
            "Choose a file", accept, limit, stage,
            image_preview=accept == IMAGE_ACCEPT,
        )
        with ui.row().classes("w-full justify-end gap-2"):
            cancel = ui.button("Cancel", on_click=dialog.close).props("flat no-caps")
            confirm = ui.button("Confirm upload", icon="upload", on_click=submit).props("unelevated no-caps")
            confirm.disable()
    dialog.open()


def image_upload(path: str, title: str, done=None):
    confirm_file_upload(
        path, title, accept=IMAGE_ACCEPT, limit=IMAGE_LIMIT,
        help_text="JPG, PNG or WebP up to 5 MB.", done=done,
    )


def specifications_upload(type_id, done=None):
    confirm_file_upload(
        f"/equipment-types/{type_id}/specifications", "Upload specifications",
        accept=JSON_ACCEPT, limit=JSON_LIMIT, help_text="Choose a .json file up to 1 MB.",
        field="file", done=done,
    )


async def form(method: str, template: str, title: str, *, ids=None, row=None, done=None):
    """Build a form from the backend's OpenAPI schema."""
    doc = await spec()
    paths = doc.get("paths", {})

    def shape(path):
        return ["{}" if part.startswith("{") else part
                for part in path.rstrip("/").split("/")]

    real = next((
        path for path in paths
        if shape(path) == shape(template) and method.lower() in paths[path]
    ), None)
    if not real:
        ui.notify(f"The backend has no {method} {template}", type="warning")
        return

    operation = paths[real][method.lower()]
    url = real
    for parameter in operation.get("parameters", []):
        if parameter["in"] == "path":
            url = url.replace("{" + parameter["name"] + "}", str(ids))

    reservation_create = method.upper() == "POST" and template.rstrip("/") == "/reservations"
    user_create = method.upper() == "POST" and template.rstrip("/") == "/users"
    staff_reservation = me().get("role") in ("manager", "laboratory_technician")
    fields = []
    for parameter in operation.get("parameters", []):
        if parameter["in"] == "query":
            fields.append((
                "query", parameter["name"], resolve(doc, parameter["schema"]),
                parameter.get("required", False),
            ))

    content = operation.get("requestBody", {}).get("content", {})
    if "application/json" in content:
        body_schema = resolve(doc, content["application/json"]["schema"])
        required_fields = body_schema.get("required", [])
        for name, schema in body_schema.get("properties", {}).items():
            if reservation_create and name == "student_id" and not staff_reservation:
                continue
            if user_create and name == "must_change_password":
                continue
            if name == "specs" and template.startswith("/equipment-types"):
                continue
            required = (
                name in required_fields
                or (reservation_create and name == "pickup_date")
                or (reservation_create and staff_reservation and name == "student_id")
                or (user_create and name in (
                    "employee_or_matriculation_number", "study_program_id", "laboratory_id",
                ))
            )
            fields.append(("body", name, resolve(doc, schema), required))

    inputs = {}
    with record_dialog("form-card") as dialog:
        ui.label(title).classes("section-title")
        for where, name, schema, required in fields:
            field_label = {
                "unit_id": "Equipment unit", "student_id": "Student", "loan_id": "Loan",
                "type_id": "Equipment type", "category_id": "Category", "laboratory_id": "Laboratory",
                "study_program_id": "Study program", "planned_return_at": "Planned return date",
            }.get(name, name.replace("_", " ").capitalize())
            label = field_label + (" *" if required else "")
            initial = (row or {}).get(name, schema.get("default"))
            kind, fmt = schema.get("type"), schema.get("format")
            choices = schema.get("enum")
            if choices:
                choices = {value: value.replace("_", " ").capitalize() for value in choices}
            lookup = LOOKUPS.get(name)
            locked_choice = method.upper() == "POST" and lookup is not None and (row or {}).get(name) is not None
            lookup_params = {}
            if reservation_create and lookup == "/equipment-units":
                lookup_params["available_for_booking"] = True
            if locked_choice:
                ok, selected = await call("GET", f"{lookup}/{initial}", quiet=True)
                if not ok:
                    ui.notify(f"The selected {field_label.lower()} is unavailable. Refresh and try again.", type="warning")
                    dialog.delete()
                    return
                ui.label(label_of(selected, lookup)).classes("profile-help")
                continue
            if lookup:
                choices = await lookup_options(lookup, lookup_params) or {}
                if initial is not None and initial not in choices:
                    found, item = await call("GET", f"{lookup}/{initial}", quiet=True)
                    if found:
                        choices[initial] = label_of(item, lookup)

            if choices is not None:
                widget = ui.select(
                    choices, label=label, value=initial if initial in choices else None,
                    with_input=True, clearable=not required,
                )
                if lookup:
                    searchable_lookup(widget, lookup, lookup_params)
            elif kind == "boolean":
                widget = ui.select({True: "Yes", False: "No"}, label=label, value=initial)
            elif kind in ("integer", "number"):
                widget = ui.number(label, value=initial, min=schema.get("minimum"),
                                   max=schema.get("maximum"), step=1 if kind == "integer" else 0.01)
            elif "password" in name:
                widget = ui.input(label, password=True, password_toggle_button=True)
            elif kind == "object" or name in ("description", "damage_description", "notes", "note", "reason"):
                value = json.dumps(initial, indent=2, ensure_ascii=False) if kind == "object" and initial is not None else initial
                widget = ui.textarea(label, value=value or "").props("autogrow")
            else:
                widget = ui.input(label, value="" if initial is None else str(initial))
                if fmt == "date-time":
                    widget.props("type=datetime-local stack-label")
                    widget.value = str(initial or "")[:16]
                elif fmt == "date":
                    widget.props("type=date stack-label")
            widget.props("outlined").classes("w-full")
            widget.props["aria-label"] = field_label
            inputs[name] = (where, widget, kind, required, widget.value)

        if reservation_create:
            ui.label("The planned return date must be 1 to 15 days after pickup.").classes("profile-help")

        # Confirmation is a frontend-only field; it is never sent to the API.
        confirm_password = None
        if "password" in inputs:
            confirm_password = ui.input(
                "Confirm password", password=True, password_toggle_button=True,
            ).props("outlined").classes("w-full")

        if not fields:
            ui.label("Please confirm this action.")

        if template.startswith("/users") and fields:
            role_input = inputs.get("role", (None, None))[1]
            if role_input:
                role_input.move(target_index=1)

            def apply_role():
                role = str(
                    role_input.value if role_input else (row or {}).get("role") or ""
                )
                for name, (_, widget, *_rest) in inputs.items():
                    if name == "role":
                        continue
                    show, field_label = relevant(role, name)
                    widget.set_visibility(
                        show and (bool(role) or not role_input or method != "POST")
                    )
                    if field_label:
                        widget.props["label"] = field_label
                        widget.props["aria-label"] = field_label
                        widget.update()

            if role_input:
                role_input.on_value_change(apply_role)
            apply_role()

        submitting = False

        async def submit():
            nonlocal submitting
            if submitting:
                return
            query, body = {}, {
                name: (row or {})[name] for where, name, _, _ in fields
                if where == "body" and name not in inputs and name in (row or {})
            }
            for name, (where, widget, kind, required, start) in inputs.items():
                if not widget.visible:
                    continue
                value = widget.value
                if value is None or value == "":
                    if required:
                        ui.notify(f"{name.replace('_', ' ')} is required", type="warning")
                        return
                    if where == "body" and method.upper() == "PATCH" and start not in (None, ""):
                        body[name] = None
                    continue
                if method.upper() == "PATCH" and row and value == start and not required:
                    continue
                if kind == "integer":
                    if int(value) != value:
                        ui.notify(f"Enter a whole number for {name.replace('_', ' ')}.", type="warning")
                        return
                    value = int(value)
                if kind == "object":
                    try:
                        value = json.loads(value)
                    except (TypeError, ValueError):
                        ui.notify("Enter a valid JSON object.", type="warning")
                        return
                    if not isinstance(value, dict):
                        ui.notify("Enter a valid JSON object.", type="warning")
                        return
                (query if where == "query" else body)[name] = value

            if confirm_password and body.get("password") != confirm_password.value:
                ui.notify("The passwords do not match.", type="warning")
                return

            if reservation_create:
                try:
                    pickup = date.fromisoformat(body["pickup_date"])
                    planned_return = date.fromisoformat(body["planned_return_at"])
                except (KeyError, TypeError, ValueError):
                    ui.notify("Enter a valid pickup date and return date.", type="warning")
                    return
                if planned_return <= pickup:
                    ui.notify("The return date must be after the pickup day.", type="warning")
                    return
                if planned_return > pickup + timedelta(days=15):
                    ui.notify("The maximum loan period is 15 days.", type="warning")
                    return

            kwargs = {"params": query}
            if content:
                kwargs["json"] = body
            submitting = True
            button.props("loading")
            try:
                ok, _ = await call(method, url, **kwargs)
                if ok:
                    dialog.close()
                    ui.notify("Reservation requested" if reservation_create else "Changes saved", type="positive")
                    if done:
                        result = done()
                        if hasattr(result, "__await__"):
                            await result
            finally:
                submitting = False
                if not button.is_deleted:
                    button.props(remove="loading")

        with ui.row().classes("w-full justify-end"):
            ui.button("Cancel", on_click=dialog.close).props("flat no-caps")
            button = ui.button("Send request" if reservation_create else "Save" if fields else "Confirm",
                               on_click=submit).props("unelevated no-caps")
    dialog.open()


async def run(method: str, url: str, done, **kwargs):
    ok, _ = await call(method, url, **kwargs)
    if ok:
        ui.notify("Done", type="positive")
        if done:
            result = done()
            if hasattr(result, "__await__"):
                await result
