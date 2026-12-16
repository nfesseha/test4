"""Role-aware navigation and the actions available on each page."""

from nicegui import ui

from .components import record_dialog
from .api import call, is_role, pk
from .forms import form, image_upload, run


def always(_row):
    return True


def has_status(*statuses):
    return lambda row: row.get("status") in statuses


def act(label, icon, method, template, visible=always):
    async def handler(row, refresh):
        await form(method, template, label, ids=row["id"], row=row, done=refresh)

    return label, icon, handler, visible


def decide(template, decision, icon, pending_status="pending"):
    async def handler(row, refresh):
        await run("PATCH", template.format(row["id"]), refresh, params={"decision": decision})

    label = "Approve" if decision == "approved" else "Reject"
    return label, icon, handler, lambda row: row.get("status") == pending_status


async def upload_equipment_image(row, refresh):
    image_upload(
        f"/equipment-types/{row['id']}/image",
        "Upload equipment image",
        refresh,
    )


async def reset_user_password(row, refresh):
    ok, data = await call("POST", f"/users/{row['id']}/reset-password")
    if not ok:
        return
    with record_dialog("form-card") as dialog:
        ui.label("Temporary password").classes("text-lg font-bold")
        password = str(data.get("temporary_password", ""))
        ui.input(value=password, password=False).props("readonly").classes("w-full")
        ui.button("Close", on_click=dialog.close)
    dialog.open()
    refresh()


def pages() -> dict:
    """Return pages available to the signed-in role.

    Each entry is (icon, API path, allow_create, row_actions).
    """
    manager, lab, maint, student = (
        is_role(role) for role in ("manager", "lab", "maint", "student")
    )
    staff = manager or lab
    edit = lambda path: [act("Edit", "edit", "PATCH", path + "/{id}")] if manager else []
    result = {}

    unit_actions = edit("/equipment-units")
    if student:
        unit_actions.append((
            "Reserve", "event",
            lambda row, refresh: form(
                "POST", "/reservations", "Request equipment",
                row={"unit_id": row["id"]}, done=refresh,
            ),
            lambda row: row.get("status") == "available",
        ))
    if manager:
        unit_actions.append(act("Retire", "archive", "PATCH", "/equipment-units/{id}/retire",
                                has_status("available", "out_of_service")))
    if manager or lab:
        unit_actions.append((
            "Report damage", "build",
            lambda row, refresh: form(
                "POST", "/repair-tickets", "Report damage",
                row={"unit_id": row["id"]}, done=refresh,
            ),
            has_status("available", "on_loan"),
        ))
    if staff:
        async def open_return(row, refresh):
            ok, loans = await call("GET", "/loans", params={"unit_id": row["id"], "active_only": True})
            if not ok:
                return
            if len(loans) != 1:
                ui.notify("The active loan could not be found. Check the Loans page.", type="warning")
                return
            loan = loans[0]
            await form("POST", "/loans/{id}/return", "Record return",
                       ids=pk(loan, "/loans"), done=refresh)

        unit_actions.insert(0, ("Record return", "keyboard_return", open_return, has_status("on_loan")))
    result["Equipment"] = ("science", "/equipment-units", manager, unit_actions)

    if manager:
        type_actions = edit("/equipment-types")
        type_actions.extend([
            act("Deactivate", "block", "PATCH", "/equipment-types/{id}/deactivate"),
            ("Replace photo", "image", upload_equipment_image, always),
        ])
        result["Equipment types"] = ("category", "/equipment-types", True, type_actions)
    if manager:
        result["Categories"] = ("label", "/categories", True, edit("/categories"))
        result["Laboratories"] = ("meeting_room", "/laboratories", True, edit("/laboratories"))
        result["Study programs"] = ("school", "/study-programs", True, edit("/study-programs"))
    if manager or lab:
        result["Students"] = ("group", "/students", False, [])

    reservation_actions = []
    if lab:
        reservation_actions.extend([
            decide("/reservations/{}/decision", "approved", "check"),
            decide("/reservations/{}/decision", "rejected", "close"),
        ])
    if staff:
        reservation_actions.append((
            "Issue", "output",
            lambda row, refresh: run("POST", f"/loans/issue/{row['id']}", refresh),
            lambda row: row.get("status") == "approved",
        ))
    if staff or student:
        reservation_actions.append(act(
            "Cancel", "delete", "DELETE", "/reservations/{id}",
            lambda row: row.get("status") == "pending" if student else row.get("status") in ("pending", "approved"),
        ))
    if staff or student:
        result["Reservations"] = (
            "event", "/reservations", student or staff, reservation_actions
        )

    loan_actions = []
    if staff:
        loan_actions.extend([
            act("Return", "keyboard_return", "POST", "/loans/{id}/return",
                lambda row: not row.get("returned_at")),
            ("Add fine", "euro", lambda row, refresh: form(
                "POST", "/fines", "Add fine",
                row={"loan_id": row["id"]}, done=refresh,
            ), always),
        ])
    elif student:
        loan_actions.append(act(
            "Report damage", "build", "POST", "/loans/{id}/damage",
            lambda row: not row.get("returned_at"),
        ))
    if staff or student:
        result["My loans" if student else "Loans"] = ("swap_horiz", "/loans", False, loan_actions)

    fine_actions = []
    unpaid = lambda row: not row.get("paid_at") and not row.get("waived_at")
    if staff:
        fine_actions.append(act("Mark paid", "paid", "PATCH", "/fines/{id}/paid", unpaid))
    if manager:
        fine_actions.append(act("Waive", "money_off", "PATCH", "/fines/{id}/waive", unpaid))
    if staff or student:
        result["Fines"] = ("euro", "/fines", staff, fine_actions)

    if manager or lab or maint:
        repair_actions = []
        if maint:
            repair_actions.extend([
                act("Repaired", "handyman", "PATCH", "/repair-tickets/{id}/repaired",
                    has_status("pending")),
                act("Propose unrepairable", "report", "PATCH",
                    "/repair-tickets/{id}/propose-unrepairable",
                    has_status("pending", "repaired")),
            ])
        if staff:
            repair_actions.extend([
                act("Approve repair", "verified", "PATCH", "/repair-tickets/{id}/approve",
                    has_status("repaired")),
                act("Confirm unrepairable", "delete_forever", "PATCH",
                    "/repair-tickets/{id}/confirm-unrepairable",
                    has_status("unrepairable_proposed")),
            ])
        result["Repairs"] = (
            "build", "/repair-tickets", manager or lab, repair_actions
        )

    if manager or lab:
        restock_actions = []
        if manager:
            restock_actions.extend([
                decide("/restock-requests/{}/decision", "approved", "check", "proposed"),
                decide("/restock-requests/{}/decision", "rejected", "close", "proposed"),
                ("Mark fulfilled", "inventory", lambda row, refresh: run(
                    "PATCH", f"/restock-requests/{row['id']}/fulfill", refresh
                ), has_status("approved")),
            ])
        result["Restocking"] = ("inventory", "/restock-requests", lab, restock_actions)

    if manager:
        result["Users"] = ("group", "/users", True, [
            act("Edit", "edit", "PATCH", "/users/{id}"),
            act("Deactivate", "block", "PATCH", "/users/{id}/deactivate"),
            ("Reset password", "lock_reset", reset_user_password, always),
        ])
        result["Audit log"] = ("history", "/audit-logs", False, [])

    return result
