"""Physical equipment units and their role-aware controls."""

from asyncio import gather
import json
import re
from urllib.parse import parse_qs, urlsplit
from uuid import UUID

from nicegui import ui

from .api import call, headers, is_role, pk, upload as send_upload
from .audit import label
from .components import record_dialog, details_list, empty_state, equipment_media, heading, status_name, status_pill
from .forms import (
    IMAGE_ACCEPT, IMAGE_LIMIT, JSON_ACCEPT, JSON_LIMIT, file_picker, form, image_upload,
    specifications_from_file, specifications_upload,
)
from .pagination import paged_results
from .qr_labels import print_qr_label, scanned_id


def scan_label_id(payload: str) -> UUID:
    raw = payload.strip()
    if raw.lower().startswith(("http://", "https://")):
        raw = parse_qs(urlsplit(raw).query).get("qr", [""])[0]
    elif raw.lower().startswith(("http>&&", "https>&&")):
        # Keyboard-wedge scanners can remap URL punctuation and UUID hyphens.
        match = re.search(r"[?&_]+qr[=)]([0-9a-f/-]+)$", raw, re.IGNORECASE)
        raw = match.group(1).replace("/", "-") if match else ""
    return UUID(raw.removeprefix("lab-equipment:v1:"))


def equipment_scan_id(payload):
    try:
        return scanned_id(payload, "Equipment")
    except ValueError:
        return scan_label_id(payload)


def download_specifications(specifications, name, type_id):
    if specifications is None:
        return
    filename = re.sub(r"[^a-z0-9]+", "-", name.casefold()).strip("-") or f"equipment-{type_id}"
    ui.button(
        "Download specifications", icon="download",
        on_click=lambda: ui.download(
            json.dumps(specifications, indent=2, ensure_ascii=False).encode("utf-8"),
            filename=f"{filename}-specifications.json", media_type="application/json",
        ),
    ).props("outline no-caps")


async def add_equipment_dialog(done):
    """Start the add flow, then open the selected workflow in its own modal."""
    auth = headers()
    (category_ok, categories), (lab_ok, laboratories) = await gather(
        call("GET", "/categories", quiet=True, auth_headers=auth),
        call("GET", "/laboratories", quiet=True, auth_headers=auth),
    )
    if not category_ok or not lab_ok:
        ui.notify("Could not load catalogue options. Try again.", type="warning")
        return
    category_options = {row["category_id"]: row["name"] for row in categories}
    lab_options = {row["laboratory_id"]: row["name"] for row in laboratories}
    if not lab_options:
        ui.notify("Add a laboratory before adding equipment.", type="warning")
        return

    async def add_stock_dialog(equipment, preferred_lab=None):
        type_id = equipment["type_id"]
        with record_dialog("form-card add-equipment-dialog") as stock_dialog:
            ui.label(f'Add units · {equipment.get("name", "Equipment")}').classes("section-title")
            ui.label("Choose the quantity and where the new units will be stored.").classes("profile-help")
            quantity = ui.number("Quantity to add *", value=1, min=1, step=1).props("outlined").classes("w-full")
            laboratory = ui.select(
                lab_options, label="Laboratory", value=preferred_lab if preferred_lab in lab_options else next(iter(lab_options)),
            ).props("outlined").classes("w-full")
            location = ui.input("Storage location (optional)").props("outlined").classes("w-full")

            async def submit_stock():
                try:
                    amount = int(quantity.value or 0)
                    if amount < 1:
                        raise ValueError("Enter a quantity greater than zero.")
                    added = 0
                    for _ in range(amount):
                        ok, _ = await call("POST", "/equipment-units", json={
                            "type_id": type_id, "laboratory_id": laboratory.value,
                            "storage_location": location.value.strip() or None,
                            "condition": "good",
                        })
                        if not ok:
                            ui.notify(
                                f"Added {added} of {amount} units. Fix the issue and add the remaining quantity.",
                                type="warning",
                            )
                            return
                        added += 1
                    stock_dialog.close()
                    ui.notify(f"Added {added} unit{'s' if added != 1 else ''} to inventory.", type="positive")
                    await done()
                except ValueError as error:
                    ui.notify(str(error), type="warning")

            with ui.row().classes("w-full justify-end gap-2"):
                ui.button("Back", on_click=stock_dialog.close).props("flat no-caps")
                ui.button("Add to inventory", icon="add", on_click=submit_stock).props("unelevated no-caps")
        stock_dialog.open()

    def open_new_equipment_dialog():
        files = {}

        def select_image(file):
            files["image"] = file

        def select_specifications(file):
            files["specifications"] = file

        with record_dialog("form-card add-equipment-dialog") as new_dialog:
            ui.label("Add new equipment").classes("section-title")
            ui.label("Create a catalogue entry, then add its physical units.").classes("profile-help")
            category = ui.select(category_options, label="Category", with_input=True).props("outlined").classes("w-full")
            name = ui.input("Equipment name *").props("outlined").classes("w-full")
            manufacturer = ui.input("Manufacturer").props("outlined").classes("w-full")
            model = ui.input("Model number *").props("outlined").classes("w-full")
            description = ui.textarea("Description").props("outlined autogrow").classes("w-full")
            file_picker("Specifications (.json, optional)", JSON_ACCEPT, JSON_LIMIT, select_specifications)
            with ui.row().classes("w-full gap-3"):
                loan_days = ui.number("Default loan days", value=7, min=1, max=15).props("outlined").classes("flex-1")
                training = ui.checkbox("Training required")
            file_picker("Equipment photo (optional)", IMAGE_ACCEPT, IMAGE_LIMIT, select_image)
            quantity = ui.number("Quantity to add *", value=1, min=1, step=1).props("outlined").classes("w-full")
            laboratory = ui.select(
                lab_options, label="Laboratory", value=next(iter(lab_options)),
            ).props("outlined").classes("w-full")
            location = ui.input("Storage location (optional)").props("outlined").classes("w-full")

            async def submit_new():
                try:
                    amount = int(quantity.value or 0)
                    if amount < 1:
                        raise ValueError("Enter a quantity greater than zero.")
                    if not category.value or not name.value.strip() or not model.value.strip():
                        raise ValueError("Choose a category and enter an equipment name and model number.")
                    specifications = specifications_from_file(files.get("specifications"))

                    created, result = await call("POST", "/equipment-types", json={
                        "category_id": category.value, "name": name.value.strip(),
                        "manufacturer": manufacturer.value.strip() or None,
                        "model_number": model.value.strip(),
                        "description": description.value.strip() or None,
                        "specs": specifications, "default_loan_days": int(loan_days.value or 7),
                        "requires_training": bool(training.value),
                    })
                    if not created:
                        return
                    type_id = result["type_id"]
                    if image_file := files.get("image"):
                        uploaded, _ = await send_upload(f"/equipment-types/{type_id}/image", *image_file)
                        if not uploaded:
                            return

                    added = 0
                    for _ in range(amount):
                        ok, _ = await call("POST", "/equipment-units", json={
                            "type_id": type_id, "laboratory_id": laboratory.value,
                            "storage_location": location.value.strip() or None,
                            "condition": "good",
                        })
                        if not ok:
                            ui.notify(
                                f"Equipment was created; added {added} of {amount} physical units.",
                                type="warning",
                            )
                            return
                        added += 1
                    new_dialog.close()
                    ui.notify(f"Created equipment and added {added} unit{'s' if added != 1 else ''}.", type="positive")
                    await done()
                except ValueError as error:
                    ui.notify(str(error), type="warning")

            with ui.row().classes("w-full justify-end gap-2"):
                ui.button("Cancel", on_click=new_dialog.close).props("flat no-caps")
                ui.button("Create and add", icon="add", on_click=submit_new).props("unelevated no-caps")
        new_dialog.open()

    with record_dialog("form-card add-equipment-dialog") as choice_dialog:
        ui.label("Add equipment").classes("section-title")
        ui.label("Choose how you want to add equipment to the inventory.").classes("profile-help")
        with ui.column().classes("w-full gap-3"):
            ui.button(
                "Add existing equipment", icon="inventory_2",
                on_click=lambda: open_existing_dialog(),
            ).props("outline no-caps").classes("w-full")
            ui.button(
                "Add new equipment", icon="add_circle",
                on_click=lambda: (choice_dialog.close(), open_new_equipment_dialog()),
            ).props("unelevated no-caps").classes("w-full")
            ui.button("Cancel", on_click=choice_dialog.close).props("flat no-caps")

    async def open_existing_dialog():
        choice_dialog.close()
        with record_dialog("form-card add-existing-equipment-dialog") as existing_dialog:
            ui.label("Choose existing equipment").classes("section-title")
            with ui.row().classes("w-full gap-2"):
                category = ui.select(category_options, label="Category", with_input=True, clearable=True).props("outlined").classes("flex-1")
                laboratory = ui.select(lab_options, label="Laboratory", with_input=True, clearable=True).props("outlined").classes("flex-1")
            with ui.row().classes("w-full gap-2"):
                name = ui.input("Search equipment name").props("outlined clearable debounce=250").classes("flex-1")
                identifier = ui.input("Find by equipment ID").props("outlined clearable debounce=250").classes("flex-1")

            def filters():
                return {
                    "q": name.value or "",
                    "id_query": identifier.value or "",
                    "name_only": True,
                    "category_id": [category.value] if category.value else [],
                    "laboratory_id": [laboratory.value] if laboratory.value else [],
                }

            async def add(item):
                existing_dialog.close()
                await add_stock_dialog(item, laboratory.value)

            def render(items, _data):
                if not items:
                    empty_state("science", "No equipment matches", "Try adjusting the filters.")
                    return
                with ui.element("div").classes("catalogue-grid"):
                    for item in items:
                        with ui.element("article").classes("catalogue-card"):
                            equipment_media(item.get("image_path"), item.get("category_name"))
                            with ui.element("div").classes("catalogue-body"):
                                status_pill("available" if item["available"] else "unavailable")
                                ui.label(item["name"]).classes("record-title")
                                ui.label(f'ID #{item["type_id"]} · {item.get("model_number") or "No model"}').classes("record-meta")
                                with ui.element("div").classes("record-footer"):
                                    ui.label(f'{item["available"]:,} of {item["total"]:,} available').classes("record-meta")
                                    ui.button("Add units", icon="add", on_click=lambda selected=item: add(selected)).props("unelevated no-caps")

            results = paged_results("/equipment-catalogue", filters=filters, render=render, size=12)
            for control in (category, laboratory, name, identifier):
                control.on_value_change(lambda: results())
            ui.button("Close", on_click=existing_dialog.close).props("flat no-caps")
        existing_dialog.open()
        await results()

    choice_dialog.open()

@ui.refreshable
async def equipment_units_page(
    title, path, create, actions, *, scanned_label=None,
    initial_status=None, initial_type=None, show_title=True,
):
    can_print = is_role("manager", "lab", "maint")
    student = is_role("student")

    def refresh_inventory():
        return equipment_units_page.refresh(scanned_label=None)

    with ui.row().classes("dashboard-heading w-full items-center justify-between"):
        if show_title:
            heading(title, "Browse equipment types and current availability.")
        with ui.row().classes("items-center gap-2"):
            ui.button(icon="refresh", on_click=refresh_inventory).props(
                'flat round aria-label="Refresh units"'
            )
            if can_print:
                ui.button("Scan label", icon="qr_code_scanner", on_click=lambda: scan_dialog()).props("outline no-caps")
            if create:
                ui.button("Add equipment", icon="add", on_click=lambda: add_equipment_dialog(
                    refresh_inventory,
                )).props("unelevated no-caps")

    def unit_entry(unit):
        name = unit.get("equipment_name") or "Equipment"
        laboratory = unit.get("laboratory_name") or "Laboratory unavailable"
        location = unit.get("storage_location") or "Storage location unavailable"
        return name, laboratory, location, unit["status"], {**unit, "id": pk(unit, path)}

    auth = headers()
    (category_ok, categories), (lab_ok, laboratories) = await gather(
        call("GET", "/categories", quiet=True, auth_headers=auth),
        call("GET", "/laboratories", quiet=True, auth_headers=auth),
    )
    category_options = {item["category_id"]: item["name"] for item in categories} if category_ok else {}
    lab_options = {item["laboratory_id"]: item["name"] for item in laboratories} if lab_ok else {}
    type_scope = initial_type
    status_options = ("available", "reserved", "on_loan", "in_repair", "out_of_service")

    with ui.column().classes("equipment-filters w-full"):
        with ui.row().classes("equipment-toolbar items-center"):
            search = ui.input(
                "Search equipment name or ID" if student else "Search name, model or equipment ID"
            ).props("outlined dense clearable debounce=250").classes("flex-1")
            sort = None if student else ui.select(
                {"name": "Name", "location": "Storage location", "status": "Status"}, value="name", label="Sort by",
            ).props("outlined dense").classes("equipment-filter")
        with ui.row().classes("equipment-filter-selects items-center"):
            category = ui.select(category_options, label="Category", multiple=True)
            laboratory = ui.select(lab_options, label="Laboratory", multiple=True)
            status = ui.select(
                {value: status_name(value) for value in status_options}, label="Availability" if student else "Status",
                multiple=True, value=[initial_status] if initial_status else [],
            )
            for field in (category, laboratory, status):
                field.props("outlined dense use-chips clearable").classes("equipment-filter-multi")
            if type_scope:
                type_label = ui.label(f"Equipment ID #{type_scope}").classes("profile-help")
            else:
                type_label = None

            async def clear_filters():
                nonlocal type_scope, resetting
                resetting = True
                type_scope = None
                if type_label:
                    type_label.set_visibility(False)
                for field in (category, laboratory, status):
                    field.set_value([])
                resetting = False
                await results()

            ui.button("Clear filters", icon="filter_alt_off", on_click=clear_filters).props("flat no-caps")
    resetting = False

    def filters():
        params = {
            "q": search.value or "", "category_id": category.value or [],
            "laboratory_id": laboratory.value or [], "unit_status": status.value or [],
            "sort": sort.value if sort else "name",
        }
        if type_scope is not None:
            params["type_id"] = type_scope
        return params

    async def open_scan(payload, *, on_resolved=None, report=None):
        if report is None:
            report = lambda message: ui.notify(message, type="warning")
        try:
            label_id = equipment_scan_id(payload)
        except ValueError:
            report("This code is not an equipment label. Scan a label printed from this app.")
            return False
        if isinstance(label_id, int):
            found, unit = await call("GET", f"{path}/{label_id}", quiet=True)
            can_request = found and not unit.get("deleted_at") and unit["status"] == "available"
        else:
            found, resolved = await call(
                "GET", f"/equipment/qr/{label_id}", quiet=True, params={"include_details": True}
            )
            unit = resolved["unit"] if found else resolved
            can_request = found and resolved["can_request"]
        if not found:
            if isinstance(unit, dict) and unit.get("detail") in ("Equipment label not found", "Equipment unit not found"):
                report("This equipment unit was not found in the current inventory.")
            else:
                report("Equipment lookup failed. Check your connection or sign in again.")
            return False
        if on_resolved is not None:
            on_resolved()
        show_details(unit_entry(unit), can_request=can_request)
        return True

    def scan_dialog():
        with record_dialog() as dialog:
            ui.label("Scan equipment label").classes("text-xl font-bold")
            scanner = ui.input("Scan or paste the QR contents").props(
                "outlined autofocus autocomplete=off spellcheck=false"
            ).classes("w-full")

            submitting = False
            feedback = ui.label("Scan a label or paste its contents.").classes("profile-help").props("role=status")

            async def submit_scan():
                nonlocal submitting
                if submitting:
                    return
                value = scanner.value or ""
                if not value.strip():
                    feedback.set_text("No scan received. Click the field, then try scanning again.")
                    return
                submitting = True
                find_button.disable()
                feedback.set_text("Looking up equipment…")

                def resolved():
                    dialog.close()

                try:
                    await open_scan(value, on_resolved=resolved, report=feedback.set_text)
                finally:
                    submitting = False
                    if not find_button.is_deleted:
                        find_button.enable()

            async def scan_changed(event):
                try:
                    value = str(event.value or "").strip()
                    if value.isdecimal():
                        return
                    equipment_scan_id(value)
                except ValueError:
                    feedback.set_text(
                        "Code received. Select Find unit if it doesn’t open automatically."
                        if event.value else "Scan a label or paste its contents."
                    )
                    return
                await submit_scan()

            scanner.on_value_change(scan_changed)
            scanner.on("keydown.enter", submit_scan)
            find_button = ui.button("Find unit", on_click=submit_scan).props("unelevated no-caps")
            ui.button("Cancel", on_click=dialog.close).props("flat no-caps")
        dialog.on("show", lambda: scanner.run_method("focus"))
        dialog.open()

    async def request_group(equipment, labs):
        ok, data = await call("GET", path, params={
            "type_id": equipment["type_id"], "laboratory_id": labs,
            "available_for_booking": True, "limit": 1,
        })
        if not ok:
            return
        if not data["items"]:
            ui.notify("No units of this equipment type are currently available.", type="warning")
            await results()
            return
        selected = data["items"][0]
        await form("POST", "/reservations", "Request equipment",
                   row={"unit_id": selected["unit_id"]}, done=refresh_inventory)

    def show_details(entry, *, can_request=True):
        name, laboratory, location, status, unit = entry
        can_request = can_request and unit.get("equipment_type_active", True)
        with record_dialog() as dialog:
            ui.label(name).classes("section-title")
            status_pill("unavailable" if status == "available" and not can_request else status)
            if student and (status != "available" or not can_request):
                ui.label("This unit is currently unavailable for a booking request.").classes("profile-help")
            if student:
                details_list((
                    ("Category", unit.get("category_name")),
                    ("Description", unit.get("equipment_description")),
                    ("Loan period", f"{unit['default_loan_days']} days" if unit.get("default_loan_days") else None),
                    ("Training", "Required" if unit.get("requires_training") else None),
                ))
            else:
                details_list((
                    ("Unit ID", unit["id"]),
                    ("Laboratory", laboratory),
                    ("Storage location", location),
                    ("Condition", label(unit.get("condition") or "Unknown")),
                    ("Model", unit.get("model_number")),
                    ("Category", unit.get("category_name")),
                    ("Training", "Required" if unit.get("requires_training") else None),
                    ("Purchase date", str(unit.get("purchase_date") or "")[:10]),
                    ("Warranty until", str(unit.get("warranty_until") or "")[:10]),
                ))

            async def perform(handler):
                dialog.close()
                await handler(unit, refresh_inventory)

            async def open_label():
                dialog.close()
                await print_qr_label(path, unit["id"], name)

            with ui.row().classes("w-full gap-2"):
                download_specifications(unit.get("equipment_specs"), name, unit.get("type_id"))
                if can_print and not unit.get("deleted_at"):
                    ui.button("QR label", icon="qr_code", on_click=open_label).props("outline no-caps")
                for action, icon, handler, visible in actions:
                    if not unit.get("deleted_at") and visible(unit) and (action != "Reserve" or can_request):
                        title = "Request to borrow" if action == "Reserve" else action
                        ui.button(title, icon=icon, on_click=lambda fn=handler: perform(fn)).props(
                            "unelevated no-caps" if action == "Reserve" else "outline no-caps"
                        )
                ui.button("Close", on_click=dialog.close).props("flat no-caps")
        dialog.open()

    async def show_equipment_details(summary):
        type_id = summary["type_id"]
        ok, equipment = await call("GET", f"/equipment-types/{type_id}")
        if not ok:
            return
        available_count = summary["available"]
        on_loan_count = summary["on_loan"]
        repair_count = summary["in_repair"]
        unavailable_count = max(0, summary["total"] - available_count - on_loan_count - repair_count)
        image_path = equipment.get("image_path")
        with record_dialog("form-card equipment-detail-dialog") as dialog:
            with ui.row().classes("w-full items-start justify-between gap-4"):
                with ui.column().classes("gap-1 min-w-0"):
                    ui.label(equipment.get("name", "Equipment")).classes("section-title")
                    ui.label(f"Equipment ID #{type_id}").classes("record-meta")
                status_pill("available" if available_count else "unavailable")
            equipment_media(image_path, equipment.get("category_name"))
            details_list((
                ("Category", equipment.get("category_name")),
                ("Manufacturer", equipment.get("manufacturer")),
                ("Model", equipment.get("model_number")),
                ("Description", equipment.get("description")),
                ("Total quantity", summary["total"]),
                ("Available", available_count),
                ("On loan", on_loan_count),
                ("Under repair", repair_count),
                ("Other unavailable", unavailable_count),
                ("Default loan period", f'{equipment.get("default_loan_days")} days' if equipment.get("default_loan_days") else None),
                ("Training required", "Yes" if equipment.get("requires_training") else "No"),
                ("Catalogue status", "Active" if equipment.get("is_active", True) else "Inactive"),
            ))

            async def edit_equipment():
                dialog.close()
                await form("PATCH", "/equipment-types/{id}", "Edit equipment", ids=type_id, row=equipment, done=refresh_inventory)

            def change_image():
                dialog.close()
                image_upload(f"/equipment-types/{type_id}/image", "Change equipment image", refresh_inventory)

            def change_specifications():
                dialog.close()
                specifications_upload(type_id, refresh_inventory)

            with ui.row().classes("w-full items-center gap-2"):
                download_specifications(equipment.get("specs"), equipment["name"], type_id)
                if is_role("manager"):
                    ui.button("Change image", icon="image", on_click=change_image).props("outline no-caps")
                    ui.button("Upload specifications", icon="upload_file", on_click=change_specifications).props(
                        "outline no-caps"
                    )
            with ui.row().classes("w-full justify-end gap-2"):
                if is_role("manager") and equipment.get("is_active", True):
                    ui.button("Edit equipment", icon="edit", on_click=edit_equipment).props("unelevated no-caps")
                ui.button("Close", on_click=dialog.close).props("flat no-caps")
        dialog.open()
    def render(items, _data):
        if not items:
            empty_state("science", "No equipment matches", "Try adjusting the search or filters.")
            return
        labs = tuple(laboratory.value or ())
        with ui.element("div").classes("catalogue-grid"):
            for item in items:
                available, total = item["available"], item["total"]
                with ui.element("article").classes("catalogue-card"):
                    equipment_media(item.get("image_path"), item.get("category_name"))
                    with ui.element("div").classes("catalogue-body"):
                        with ui.row().classes("catalogue-meta w-full items-center no-wrap justify-between"):
                            status_pill("available" if available else "unavailable")
                            if category_name := item.get("category_name"):
                                ui.label(category_name).classes("catalogue-category").tooltip(category_name)
                        with ui.element("h2").classes("record-title"):
                            ui.label(item["name"])
                        ui.label(f'ID #{item["type_id"]} · {item.get("model_number") or "No model"}').classes("record-meta")
                        if not student:
                            lab_count = item["lab_count"]
                            lab_text = (item["first_lab"] if lab_count == 1 else f"{lab_count} laboratories"
                                        if lab_count else "No stock assigned")
                            with ui.row().classes("items-start no-wrap gap-1"):
                                ui.icon("location_on", size="16px").classes("record-meta")
                                ui.label(lab_text).classes("record-meta")
                        with ui.element("div").classes("record-footer"):
                            ui.label(
                                f"{available:,} available" if student else f"{available:,} of {total:,} available"
                            ).classes("record-meta")
                            ui.button("Details", icon=None if student else "east",
                                      on_click=lambda selected=item: show_equipment_details(selected)).props("flat no-caps")
                            if student:
                                button = ui.button("Reserve", icon="event", on_click=lambda selected=item, scope=labs:
                                                   request_group(selected, scope)).props("unelevated no-caps")
                                button.set_enabled(bool(available))

    results = paged_results("/equipment-catalogue", filters=filters, render=render)

    async def search_changed(event):
        value = event.value or ""
        try:
            if not value.strip().lower().startswith("equipment:"):
                scan_label_id(value)
            else:
                scanned_id(value, "Equipment")
        except ValueError:
            await results()
        else:
            await open_scan(value, on_resolved=lambda: search.set_value(""))

    def filter_changed():
        if not resetting:
            return results()

    search.on_value_change(search_changed)
    for field in (category, laboratory, status, sort):
        if field is not None:
            field.on_value_change(filter_changed)
    await results()
    if scanned_label is not None:
        await open_scan(scanned_label)
