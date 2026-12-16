"""User profile and account security views."""

from nicegui import app, ui

from .api import asset_url, call, clear_session, me
from .forms import image_upload


def change_password_form(done):
    old = ui.input(
        "Current password", password=True, password_toggle_button=True,
    ).props("outlined autocomplete=current-password").classes("w-full")
    new = ui.input(
        "New password", password=True, password_toggle_button=True,
    ).props("outlined autocomplete=new-password").classes("w-full")
    confirm = ui.input(
        "Confirm new password", password=True, password_toggle_button=True,
    ).props("outlined autocomplete=new-password").classes("w-full")

    async def save():
        if not old.value or not new.value or not confirm.value:
            ui.notify("Complete all password fields.", type="warning")
            return
        if len(new.value) < 8:
            ui.notify("The new password must contain at least 8 characters.", type="warning")
            return
        if new.value != confirm.value:
            ui.notify("The new passwords do not match.", type="warning")
            return
        ok, _ = await call(
            "POST", "/auth/change-password",
            json={"old_password": old.value, "new_password": new.value},
        )
        if ok:
            for field in (old, new, confirm):
                field.value = ""
            ui.notify("Password changed", type="positive")
            result = done()
            if hasattr(result, "__await__"):
                await result

    ui.button("Update password", icon="lock", on_click=save).props("unelevated no-caps")


def profile_page(profile: dict):
    # Profile details are nested by role; flatten them for display.
    data = {}
    for source in (me(), profile):
        for key, value in source.items():
            data.update(value if isinstance(value, dict) else {key: value})

    full = (
        f"{data.get('first_name', '')} {data.get('last_name', '')}".strip()
        or data.get("email", "User")
    )
    initials = "".join(word[0] for word in full.split()[:2]).upper()
    role = str(data.get("role", "")).replace("_", " ").title()
    hidden = (
        "password", "token", "first_name", "last_name", "role",
        "must_change", "photo_path",
    )
    details = {
        key: value for key, value in data.items()
        if value not in (None, "") and key != "id" and not key.endswith("_id")
        and not any(item in key for item in hidden)
    }
    photo = asset_url(data.get("photo_path"))

    with ui.column().classes("profile-page"):
        with ui.element("header").classes("profile-heading"):
            with ui.element("h1").classes("dashboard-title profile-title"):
                ui.label("My profile")

        with ui.element("div").classes("profile-layout"):
            with ui.element("section").classes("profile-identity"):
                if photo:
                    ui.image(photo).classes("profile-avatar").props('alt="Profile photo"')
                else:
                    ui.avatar(initials, size="84px").classes("profile-avatar profile-initials")
                with ui.element("h2").classes("profile-name"):
                    ui.label(full)
                ui.label(role).classes("profile-role")
                ui.button(
                    "Change photo", icon="photo_camera",
                    on_click=lambda: image_upload(
                        "/profile/photo", "Upload profile photo", ui.navigate.reload,
                    ),
                ).props("outline no-caps").classes("profile-photo-button")

            with ui.column().classes("profile-sections"):
                with ui.element("section").classes("profile-section"):
                    with ui.element("h2").classes("profile-section-title"):
                        ui.label("Personal information")
                    with ui.element("dl").classes("profile-details"):
                        for key, value in details.items():
                            with ui.element("div"):
                                with ui.element("dt"):
                                    ui.label(key.replace("_", " ").capitalize())
                                with ui.element("dd"):
                                    ui.label(("Yes" if value else "No") if isinstance(value, bool) else str(value))

                with ui.element("section").classes("profile-section"):
                    with ui.element("h2").classes("profile-section-title"):
                        ui.label("Security")
                    with ui.column().classes("profile-password"):
                        ui.label("Use at least 8 characters for your new password.").classes("profile-help")
                        change_password_form(ui.navigate.reload)


def logout():
    clear_session()
    app.storage.tab["signed_out"] = True
    ui.navigate.to("/")
