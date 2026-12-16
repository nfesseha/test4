"""Public sign-in and account recovery screens."""

from contextlib import contextmanager

from nicegui import app, ui

from .api import call, clear_session


@contextmanager
def account_screen(title):
    with ui.column().classes("w-full min-h-screen items-center justify-center p-4 bg-grey-1"):
        with ui.card().classes("w-full max-w-md p-8"):
            ui.image("/workspace-media/labreserve-logo.svg").classes("w-56")
            ui.label(title).classes("text-2xl font-semibold")
            ui.label("University laboratory equipment booking").classes("text-grey-7")
            yield


def sign_in():
    remembered = app.storage.tab.get("last_account") or {}

    with ui.element("main").classes("auth-shell"):
        with ui.element("aside").classes("auth-aside"):
            ui.image("/workspace-media/labreserve-logo-inverse.svg").classes("auth-aside-logo").props(
                'alt="LabReserve"'
            )
            with ui.column().classes("gap-3"):
                ui.label("Laboratory equipment, organised.").classes("auth-aside-title")
                ui.label(
                    "A shared place to find equipment, request reservations and manage laboratory resources."
                ).classes("auth-aside-copy")
            ui.label("UNIVERSITY LABORATORY EQUIPMENT BOOKING").classes("auth-aside-foot")

        with ui.column().classes("auth-main"):
            with ui.column().classes("auth-card"):
                ui.image("/workspace-media/labreserve-logo.svg").classes("auth-mobile-logo").props(
                    'alt="LabReserve"'
                )
                ui.label("Welcome back").classes("auth-title")
                ui.label("Sign in to your university account.").classes("auth-subtitle")

                if app.storage.tab.pop("signed_out", False):
                    ui.label("You’re signed out.").classes("text-positive")

                if remembered.get("email"):
                    account_name = remembered.get("name") or remembered["email"]

                    def select_account():
                        email.set_value(remembered["email"])
                        password.run_method("focus")

                    ui.button(
                        f"Log in with this account · {account_name}",
                        icon="person_outline",
                        on_click=select_account,
                    ).props("flat no-caps").classes("auth-remembered")

                    def forget_account():
                        app.storage.tab.pop("last_account", None)
                        remembered_row.set_visibility(False)

                    with ui.row().classes("w-full justify-end") as remembered_row:
                        ui.button("Not your account? Forget", on_click=forget_account).props(
                            "flat no-caps size=sm"
                        ).classes("auth-forget")

                email = ui.input("University email address").props(
                    "type=email autocomplete=username autocapitalize=none spellcheck=false"
                ).classes("w-full")
                password = ui.input(
                    "Password", password=True, password_toggle_button=True,
                ).props("autocomplete=current-password").classes("w-full")

                feedback = ui.label().classes("text-negative").props("role=alert")
                feedback.set_visibility(False)
                submitting = False

                def show_error(message):
                    feedback.set_text(message)
                    feedback.set_visibility(True)

                async def submit():
                    nonlocal submitting
                    if submitting:
                        return
                    address = (email.value or "").strip().lower()
                    if not address or not password.value:
                        show_error("Enter your email address and password.")
                        return

                    submitting = True
                    button.props("loading")
                    feedback.set_visibility(False)
                    try:
                        ok, data = await call(
                            "POST", "/auth/login", quiet=True,
                            json={"email": address, "password": password.value},
                        )
                        if not ok or not isinstance(data, dict) or not data.get("access_token"):
                            show_error(
                                "The sign-in service is unavailable. Try again."
                                if data is None
                                else "Check your email address and password and try again."
                            )
                            return

                        app.storage.tab["token"] = data["access_token"]
                        ok, user = await call("GET", "/auth/me", quiet=True)
                        if not ok:
                            clear_session()
                            show_error("Your session couldn’t be verified. Try signing in again.")
                            return

                        app.storage.tab["me"] = user
                        if remembered.get("email") != address:
                            app.storage.tab["last_account"] = {"email": address}
                        ui.navigate.reload()
                    finally:
                        submitting = False
                        button.props(remove="loading")

                button = ui.button("Sign in", on_click=submit).props(
                    "unelevated no-caps"
                ).classes("w-full")
                email.on("keydown.enter", submit)
                password.on("keydown.enter", submit)
