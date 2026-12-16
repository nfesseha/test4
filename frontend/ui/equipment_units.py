"""Physical equipment units and their role-aware controls."""

from collections import defaultdict
import json
import re
from urllib.parse import parse_qs, urlsplit
from uuid import UUID

from nicegui import ui

from .api import call, is_role, pk, upload as send_upload
from .audit import label
from .components import record_dialog, details_list, empty_state, equipment_media, heading, status_name, status_pill
from .forms import form
from .qr_labels import qr_label_controls



def scan_label_id(payload: str) -> UUID:
    raw = payload.strip()
    if raw.lower().startswith(("http://", "https://")):
        raw = parse_qs(urlsplit(raw).query).get("qr", [""])[0]
    elif raw.lower().startswith(("http>&&", "https>&&")):
        # Keyboard-wedge scanners can remap URL punctuation and UUID hyphens.
        match = re.search(r"[?&_]+qr[=)]([0-9a-f/-]+)$", raw, re.IGNORECASE)
        raw = match.group(1).replace("/", "-") if match else ""
    return UUID(raw.removeprefix("lab-equipment:v1:"))


async def add_equipment_dialog(done):
    """Start the add flow, then open the selected workflow in its own modal."""
    type_ok, types = await call("GET", "/equipment-types", quiet=True)
    category_ok, categories = await call("GET", "/categories", quiet=True)
    lab_ok, laboratories = await call("GET", "/laboratories", quiet=True)
    units_ok, units = await call("GET", "/equipment-units", quiet=True)
    if not all((type_ok, category_ok, lab_ok, units_ok)):
        ui.notify("Could not load the equipment catalogue. Refresh and try again.", type="warning")
        return

    types = [row for row in types if row.get("is_active", True)]
    category_options = {row["category_id"]: row["name"] for row in categories}
    lab_options = {row["laboratory_id"]: row["name"] for row in laboratories}
    if not lab_options:
        ui.notify("Add a laboratory before adding equipment.", type="warning")
        return

    units_by_type = defaultdict(list)
    for unit in units:
        units_by_type[unit.get("type_id")].append(unit)

    async def add_stock_dialog(type_id, preferred_lab=None):
        with record_dialog("form-card add-equipment-dialog") as stock_dialog:
            equipment = next((row for row in types if row["type_id"] == type_id), {})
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
        image_file = {"name": None, "content": None, "type": None}
        with record_dialog("form-card add-equipment-dialog") as new_dialog:
            ui.label("Add new equipment").classes("section-title")
            ui.label("Create a catalogue entry, then add its physical units.").classes("profile-help")
            category = ui.select(category_options, label="Category", with_input=True).props("outlined").classes("w-full")
            name = ui.input("Equipment name *").props("outlined").classes("w-full")
            manufacturer = ui.input("Manufacturer").props("outlined").classes("w-full")
            model = ui.input("Model number *").props("outlined").classes("w-full")
            description = ui.textarea("Description").props("outlined autogrow").classes("w-full")
            specs = ui.textarea("Specifications (JSON object)").props("outlined autogrow").classes("w-full")
            with ui.row().classes("w-full gap-3"):
                loan_days = ui.number("Default loan days", value=7, min=1, max=15).props("outlined").classes("flex-1")
                training = ui.checkbox("Training required")
            image_picker = ui.upload(
                label="Equipment photo (optional)",
                on_upload=lambda event: image_file.update({
                    "name": event.name, "content": event.content.read(),
                    "type": event.type or "application/octet-stream",
                }),
                auto_upload=True, max_file_size=5 * 1024 * 1024,
            ).props("accept=image/jpeg,image/png,image/webp").classes("w-full")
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
                    try:
                        specifications = json.loads(specs.value or "{}")
                    except json.JSONDecodeError as error:
                        raise ValueError("Specifications must be valid JSON.") from error
                    if not isinstance(specifications, dict):
                        raise ValueError("Specifications must be a JSON object.")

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
                    if image_file["content"] is not None:
                        uploaded, _ = await send_upload(
                            f"/equipment-types/{type_id}/image", image_file["name"],
                            image_file["content"], image_file["type"],
                        )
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
                on_click=lambda: (choice_dialog.close(), open_existing_dialog()),
            ).props("outline no-caps").classes("w-full")
            ui.button(
                "Add new equipment", icon="add_circle",
                on_click=lambda: (choice_dialog.close(), open_new_equipment_dialog()),
            ).props("unelevated no-caps").classes("w-full")
            ui.button("Cancel", on_click=choice_dialog.close).props("flat no-caps")

    def open_existing_dialog():
        with record_dialog("form-card add-existing-equipment-dialog") as existing_dialog:
            ui.label("Choose existing equipment").classes("section-title")
            ui.label("Browse the catalogue and select an equipment card to add more units.").classes("profile-help")
            with ui.column().classes("w-full gap-3"):
                with ui.row().classes("w-full gap-2"):
                    category_filter = ui.select(
                        {"all": "All categories", **category_options},
                        label="Category", value="all", with_input=True,
                    ).props("outlined").classes("flex-1")
                    lab_filter = ui.select(
                        {"all": "All laboratories", **lab_options},
                        label="Laboratory", value="all", with_input=True,
                    ).props("outlined").classes("flex-1")
                with ui.row().classes("w-full gap-2"):
                    name_filter = ui.input("Search equipment name").props(
                        "outlined clearable debounce=150"
                    ).classes("flex-1")
                    id_filter = ui.input("Find by equipment ID").props(
                        "outlined clearable debounce=150"
                    ).classes("flex-1")
                feedback = ui.label().classes("profile-help")
                cards = ui.element("div").classes("catalogue-grid w-full")

            def update_matches():
                category_id = category_filter.value
                laboratory_id = lab_filter.value
                name_query = (name_filter.value or "").strip().casefold()
                id_query = (id_filter.value or "").strip().casefold()
                matching = []
                for item in types:
                    type_id = item["type_id"]
                    if category_id != "all" and item.get("category_id") != category_id:
                        continue
                    physical_units = units_by_type.get(type_id, [])
                    if laboratory_id != "all" and not any(
                        unit.get("laboratory_id") == laboratory_id for unit in physical_units
                    ):
                        continue
                    if name_query and name_query not in item.get("name", "").casefold():
                        continue
                    if id_query and id_query not in str(type_id).casefold():
                        continue
                    matching.append((item, physical_units))

                cards.clear()
                feedback.set_text(
                    f"{len(matching)} equipment item{'s' if len(matching) != 1 else ''} found."
                    if matching else "No equipment matches these filters."
                )
                with cards:
                    for item, physical_units in matching:
                        available = sum(unit.get("status") == "available" for unit in physical_units)
                        image_path = item.get("image_path") or item.get("equipment_image_path") or (physical_units[0].get("equipment_image_path") if physical_units else None)
                        with ui.element("article").classes("catalogue-card"):
                            equipment_media(image_path, category_options.get(item.get("category_id")))
                            with ui.element("div").classes("catalogue-body"):
                                with ui.row().classes("w-full items-center justify-between"):
                                    status_pill("available" if available else "unavailable")
                                    ui.label(category_options.get(item.get("category_id"), "")).classes("record-meta")
                                with ui.element("h2").classes("record-title"):
                                    ui.label(item.get("name", "Equipment"))
                                ui.label(
                                    f'ID #{type_id_label(item)} · {item.get("model_number") or "No model"}'
                                ).classes("record-meta")
                                with ui.element("div").classes("record-footer"):
                                    ui.label(
                                        f"{available} of {len(physical_units)} available"
                                    ).classes("record-meta")
                                    ui.button(
                                        "Add units", icon="add",
                                        on_click=lambda selected=item["type_id"], lab=(
                                            laboratory_id if laboratory_id != "all" else None
                                        ): open_stock_for_existing(selected, lab),
                                    ).props("unelevated no-caps")

            def open_stock_for_existing(type_id, preferred_lab):
                existing_dialog.close()
                ui.timer(0, lambda: ui.run_async(add_stock_dialog(type_id, preferred_lab)), once=True)

            def type_id_label(item):
                return item["type_id"]

            for control in (category_filter, lab_filter, name_filter, id_filter):
                control.on_value_change(lambda _event: update_matches())
            with ui.row().classes("w-full justify-end"):
                ui.button("Close", on_click=existing_dialog.close).props("flat no-caps")
            update_matches()
        existing_dialog.open()

    choice_dialog.open()

@ui.refreshable
async def equipment_units_page(
    title, path, create, actions, *, frontend_url, scanned_label=None,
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

    ok, units = await call("GET", path, quiet=True)
    types_ok, equipment_types = await call("GET", "/equipment-types", quiet=True)
    if not ok or not isinstance(units, list) or not types_ok or not isinstance(equipment_types, list):
        empty_state("sync_problem", "Equipment could not be loaded", "Use Refresh to try again.")
        return

    def unit_entry(unit):
        name = unit.get("equipment_name") or "Equipment"
        laboratory = unit.get("laboratory_name") or "Laboratory unavailable"
        location = unit.get("storage_location") or "Storage location unavailable"
        status = unit["status"]
        return name, laboratory, location, status, {**unit, "id": pk(unit, path)}

    entries = [unit_entry(unit) for unit in units]
    units_by_type = defaultdict(list)
    for entry in entries:
        units_by_type[entry[4]["type_id"]].append(entry)
    selected_filters = {
        "category": [],
        "laboratory": [],
        "status": [initial_status] if initial_status else [],
    }

    with ui.column().classes("equipment-filters w-full"):
        with ui.row().classes("equipment-toolbar items-center"):
            search = ui.input(
                "Search equipment name or ID" if student else "Search name, model or equipment ID"
            ).props("outlined dense clearable debounce=160").classes("flex-1")
            sort = None if student else ui.select(
                {"name": "Name", "location": "Storage location", "status": "Status"}, value="name", label="Sort by",
            ).props("outlined dense").classes("equipment-filter")

        def set_filter(key, values):
            selected_filters[key] = list(values or [])
            filter_panel.refresh()
            results.refresh()

        def clear_filters():
            for key in selected_filters:
                selected_filters[key] = []
            filter_panel.refresh()
            results.refresh()

        @ui.refreshable
        def filter_panel():
            categories = sorted({item.get("category_name") for item in equipment_types if item.get("category_name")})
            laboratories_available = sorted({entry[1] for entry in entries if entry[1]})
            status_values = sorted(
                {entry[3] for entry in entries} | ({initial_status} if initial_status else set()),
                key=status_name,
            )

            with ui.row().classes("equipment-filter-selects items-center"):
                for key, label_text, options in (
                    ("category", "Category", categories),
                    ("laboratory", "Laboratory", laboratories_available),
                    ("status", "Availability" if student else "Status", status_values),
                ):
                    selector = ui.select(
                        options, label=label_text, multiple=True,
                        value=selected_filters[key],
                    ).props("outlined dense use-chips clearable").classes("equipment-filter-multi")
                    selector.on_value_change(
                        lambda event, selected_key=key: set_filter(selected_key, event.value or [])
                    )
                if any(selected_filters.values()):
                    ui.button("Clear filters", icon="filter_alt_off", on_click=clear_filters).props(
                        "flat no-caps"
                    )

        filter_panel()

    async def open_scan(payload, *, on_resolved=None, report=None):
        if report is None:
            report = lambda message: ui.notify(message, type="warning")
        try:
            label_id = scan_label_id(payload)
        except ValueError:
            report("This code is not an equipment label. Scan a label printed from this app.")
            return False
        found, resolved = await call(
            "GET", f"/equipment/qr/{label_id}", quiet=True, params={"include_details": True}
        )
        if not found:
            if isinstance(resolved, dict) and resolved.get("detail") == "Equipment label not found":
                report("This label was not found in the current inventory.")
            else:
                report("Equipment lookup failed. Check your connection or sign in again.")
            return False
        unit = resolved["unit"]
        if on_resolved is not None:
            on_resolved()
        show_details(unit_entry(unit), can_request=resolved["can_request"])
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
                    scan_label_id(event.value or "")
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

    async def request_group(group):
        # Students reserve an equipment type, not a particular physical asset.
        candidates = [
            entry for entry in group
            if entry[3] == "available" and entry[4].get("equipment_type_active", True)
        ]
        if not candidates:
            ui.notify("No units of this equipment type are currently available.", type="warning")
            return
        selected = candidates[0][4]
        await form("POST", "/reservations", "Request equipment",
                   row={"unit_id": selected["id"]}, done=refresh_inventory)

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
                    *((key.replace("_", " ").capitalize(), value)
                      for key, value in (unit.get("equipment_specs") or {}).items()
                      if key not in {"verification_status", "source_id", "source_title", "source_url",
                                     "sample_policy_values", "campuses", "programmes"}),
                ))
            else:
                details_list((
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

            if can_print and not unit.get("deleted_at"):
                qr_label_controls(path, unit["id"], name, "Unit", frontend_url)

            with ui.row().classes("gap-2"):
                for action, icon, handler, visible in actions:
                    if not unit.get("deleted_at") and visible(unit) and (action != "Reserve" or can_request):
                        title = "Request to borrow" if action == "Reserve" else action
                        ui.button(title, icon=icon, on_click=lambda fn=handler: perform(fn)).props(
                            "unelevated no-caps" if action == "Reserve" else "outline no-caps"
                        )
                ui.button("Close", on_click=dialog.close).props("flat no-caps")
        dialog.open()

    def show_equipment_details(equipment, group):
        """Show catalogue-level details rather than individual stock units."""
        type_id = equipment["type_id"]
        available_count = sum(entry[3] == "available" and entry[4].get("equipment_type_active", True) for entry in group)
        on_loan_count = sum(entry[3] == "on_loan" for entry in group)
        repair_count = sum(entry[3] == "in_repair" for entry in group)
        unavailable_count = max(0, len(group) - available_count - on_loan_count - repair_count)
        image_path = equipment.get("image_path") or (group[0][4].get("equipment_image_path") if group else None)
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
                ("Total quantity", len(group)),
                ("Available", available_count),
                ("On loan", on_loan_count),
                ("Under repair", repair_count),
                ("Other unavailable", unavailable_count),
                ("Default loan period", f'{equipment.get("default_loan_days")} days' if equipment.get("default_loan_days") else None),
                ("Training required", "Yes" if equipment.get("requires_training") else "No"),
                ("Catalogue status", "Active" if equipment.get("is_active", True) else "Inactive"),
                ("Specifications", json.dumps(equipment.get("specs") or {}, indent=2, ensure_ascii=False) if equipment.get("specs") else None),
            ))

            async def edit_equipment():
                dialog.close()
                await form("PATCH", "/equipment-types/{id}", "Edit equipment", ids=type_id, row=equipment, done=refresh_inventory)

            with ui.row().classes("w-full justify-end gap-2"):
                specifications = equipment.get("specs") or {}
                filename = re.sub(r"[^a-z0-9]+", "-", equipment.get("name", "equipment").casefold()).strip("-") or f"equipment-{type_id}"
                ui.button(
                    "Download specifications", icon="download",
                    on_click=lambda: ui.download(
                        json.dumps(specifications, indent=2, ensure_ascii=False),
                        f"{filename}-specifications.json",
                        "application/json",
                    ),
                ).props("outline no-caps")
                if is_role("manager") and equipment.get("is_active", True):
                    ui.button("Edit equipment", icon="edit", on_click=edit_equipment).props("unelevated no-caps")
                ui.button("Close", on_click=dialog.close).props("flat no-caps")
        dialog.open()
    @ui.refreshable
    def results(limit=48):
        query = (search.value or "").strip().casefold()

        def matching_units(type_id):
            group = units_by_type.get(type_id, [])
            if selected_filters["laboratory"]:
                group = [entry for entry in group if entry[1] in selected_filters["laboratory"]]
            if selected_filters["status"]:
                group = [entry for entry in group if entry[3] in selected_filters["status"]]
            return group

        matching_types = []
        for equipment in equipment_types:
            type_id = equipment["type_id"]
            group = units_by_type.get(type_id, [])
            filtered_group = matching_units(type_id)
            if selected_filters["category"] and equipment.get("category_name") not in selected_filters["category"]:
                continue
            if selected_filters["laboratory"] and not filtered_group:
                continue
            if selected_filters["status"] and not filtered_group:
                continue
            searchable = (
                equipment.get("name"), equipment.get("manufacturer"),
                equipment.get("model_number"), equipment.get("type_id"),
                equipment.get("description"), equipment.get("category_name"),
            )
            if query and query not in " ".join(str(value) for value in searchable if value).casefold():
                continue
            matching_types.append((equipment, filtered_group if student else group))

        if not matching_types:
            empty_state("science", "No equipment matches", "Try adjusting the search or filters." if equipment_types else "Added equipment will appear here.")
            return

        def type_sort_key(pair):
            equipment, group = pair
            if sort is None or sort.value == "name":
                return (equipment.get("name", "").casefold(), equipment["type_id"])
            if sort.value == "location":
                laboratories = sorted({entry[1].casefold() for entry in group if entry[1]})
                return (laboratories[0] if laboratories else "", equipment.get("name", "").casefold())
            available_count = sum(entry[3] == "available" for entry in group)
            return (0 if available_count else 1, equipment.get("name", "").casefold())

        matching_types.sort(key=type_sort_key)
        ui.label(
            f"{len(matching_types)} equipment type" + ("s" if len(matching_types) != 1 else "")
        ).classes("profile-help")

        with ui.element("div").classes("catalogue-grid"):
            for equipment, group in matching_types[:limit]:
                type_id = equipment["type_id"]
                available = sum(
                    entry[3] == "available" and entry[4].get("equipment_type_active", True)
                    for entry in group
                )
                total = len(group)
                labs = sorted({entry[1] for entry in group if entry[1]})
                image_path = equipment.get("image_path") or (
                    group[0][4].get("equipment_image_path") if group else None
                )
                category_name = equipment.get("category_name") or "Uncategorised"
                with ui.element("article").classes("catalogue-card"):
                    equipment_media(image_path, category_name)
                    with ui.element("div").classes("catalogue-body"):
                        with ui.row().classes("w-full items-center justify-between"):
                            status_pill("available" if available else "unavailable")
                            if equipment.get("category_name"):
                                ui.label(equipment["category_name"]).classes("record-meta")
                        with ui.element("h2").classes("record-title"):
                            ui.label(equipment.get("name", "Equipment"))
                        ui.label(
                            f'ID #{type_id} · {equipment.get("model_number") or "No model"}'
                        ).classes("record-meta")
                        if not student:
                            lab_text = (
                                labs[0] if len(labs) == 1
                                else f"{len(labs)} laboratories" if labs
                                else "No stock assigned"
                            )
                            with ui.row().classes("items-start no-wrap gap-1"):
                                ui.icon("location_on", size="16px").classes("record-meta").style("flex-shrink:0;margin-top:2px;")
                                ui.label(lab_text).classes("record-meta")
                        with ui.element("div").classes("record-footer"):
                            ui.label(
                                f"{available} available" if student else f"{available} of {total} available"
                            ).classes("record-meta")
                            if student:
                                with ui.row().classes("gap-1"):
                                    ui.button(
                                        "Details",
                                        on_click=lambda item=equipment, selected=group: show_equipment_details(item, selected),
                                    ).props("flat no-caps")
                                    request_button = ui.button(
                                        "Reserve", icon="event",
                                        on_click=lambda selected=group: request_group(selected),
                                    ).props("unelevated no-caps")
                                    if available == 0:
                                        request_button.disable()
                            else:
                                ui.button(
                                    "Details", icon="east",
                                    on_click=lambda item=equipment, selected=group: show_equipment_details(item, selected),
                                ).props("flat no-caps")
        if len(matching_types) > limit:
            ui.button("Show more", icon="expand_more", on_click=lambda: results.refresh(limit + 48)).props("outline no-caps")

    async def search_changed(event):
        value = event.value or ""
        try:
            scan_label_id(value)
        except ValueError:
            results.refresh()
        else:
            await open_scan(value, on_resolved=lambda: search.set_value(""))

    search.on_value_change(search_changed)
    if sort is not None:
        sort.on_value_change(lambda: results.refresh())
    results()
    if scanned_label is not None:
        await open_scan(scanned_label)
