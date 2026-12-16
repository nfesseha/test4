"""Application entry point for the NiceGUI frontend."""

import os
from pathlib import Path

from fastapi import Request
from nicegui import app, ui

from ui.api import asset_url, call
from ui.audit import audit_page
from ui.dashboard import dashboard
from ui.directory import DIRECTORIES, directory_page
from ui.equipment_types import equipment_page
from ui.navigation import pages
from ui.pages import list_view
from ui.profile import logout, profile_page
from ui.sign_in import account_screen, sign_in
from ui.theme import STYLE


media = Path(__file__).with_name("assets")
if media.is_dir():
    app.add_static_files("/workspace-media", media)


@ui.page("/")
async def index(request: Request, qr: str | None = None):
    ui.add_head_html(f"<style>{STYLE}</style>")
    ui.colors(primary="#216455")

    with ui.row().classes("fixed inset-0 items-center justify-center gap-3") as loading:
        ui.spinner("dots", size="2em")
        ui.label("Loading your workspace...")

    await ui.context.client.connected()
    loading.delete()

    if not app.storage.tab.get("token"):
        sign_in()
        return

    ok, user = await call("GET", "/auth/me", quiet=True)
    if not ok:
        with account_screen("Verify your session"):
            ui.label("Your session could not be verified.").classes("text-negative")
            ui.button("Retry", on_click=ui.navigate.reload).props("unelevated no-caps")
            ui.button("Sign out", on_click=logout).props("flat no-caps")
        return
    app.storage.tab["me"] = user

    ok, profile = await call("GET", "/profile", quiet=True)
    if not ok:
        profile = {}
    details = profile.get("details") or {}
    name = " ".join(
        value for key in ("first_name", "last_name")
        if (value := str(details.get(key) or "").strip())
    )
    account = name or user.get("email") or "Signed-in user"
    if user.get("email"):
        app.storage.tab["last_account"] = {"name": name, "email": user["email"]}
    role = user.get("role", "").replace("_", " ").title()
    initials = "".join(word[0] for word in name.split()[:2]).upper() or account[0].upper()

    available = pages()
    frontend_url = os.getenv("QR_PUBLIC_URL") or str(request.url.replace(query=""))
    initial_page = "Equipment" if qr else "Dashboard"
    nav_buttons = {}

    @ui.refreshable
    async def body(page, status=None, type_id=None, scanned_label=None):
        if page == "Dashboard":
            await dashboard(open_page, details.get("first_name"))
        elif page == "Equipment":
            await equipment_page(available, frontend_url=frontend_url, scanned_label=scanned_label,
                                 initial_status=status, initial_type=type_id)
        elif page == "Audit log":
            await audit_page()
        elif page == "My profile":
            profile_page(profile)
        else:
            _, path, create, actions = available[page]
            if path in DIRECTORIES:
                await directory_page(page, path, create, actions)
            else:
                await list_view(page, path, create, actions, initial_status=status)

    def open_page(page, status=None, type_id=None):
        current_page.set_text(page)
        for label, button in nav_buttons.items():
            if label == page:
                button.classes("nav-active").props('aria-current="page"')
            else:
                button.classes(remove="nav-active").props(remove="aria-current")
        ui.run_javascript("if (window.innerWidth < 900) document.activeElement?.blur(); window.scrollTo(0, 0)")
        body.refresh(page, status, type_id)

    with ui.dialog() as sign_out_dialog, ui.card().classes("form-card"):
        ui.label("Sign out?").classes("section-title")
        with ui.row().classes("w-full justify-end"):
            ui.button("Cancel", on_click=sign_out_dialog.close).props("flat no-caps")
            ui.button("Sign out", on_click=logout).props("unelevated no-caps")

    with ui.header().classes("app-header items-center justify-between"):
        with ui.row().classes("items-center no-wrap gap-3"):
            ui.button(icon="menu", on_click=lambda: drawer.toggle()).props('flat round aria-label="Toggle navigation"')
            ui.image("/workspace-media/labreserve-logo.svg").classes("app-header-logo").props(
                'alt="LabReserve — University laboratories"'
            )
            ui.element("div").classes("header-divider")
            current_page = ui.label(initial_page).classes("header-page").props('aria-live="polite"')
        with ui.row().classes("items-center no-wrap gap-3"):
            with ui.avatar(size="34px").classes("header-avatar"):
                if photo := asset_url(details.get("photo_path")):
                    ui.image(photo).props('alt=""')
                else:
                    ui.label(initials)
            with ui.column().classes("app-account gap-0"):
                ui.label(account).classes("app-account-name").tooltip(account)
                ui.label(role).classes("app-role")
            ui.button(icon="logout", on_click=sign_out_dialog.open).props('flat round aria-label="Sign out"').tooltip("Sign out")

    with ui.left_drawer(bordered=True).props(":breakpoint=900 :width=236").classes("app-drawer") as drawer:
        with ui.element("div").classes("brand"):
            ui.image("/workspace-media/labreserve-logo.svg").classes("brand-logo").props(
                'alt="LabReserve — University laboratories"'
            )

        async def navigate(page):
            if await ui.run_javascript("window.matchMedia('(max-width: 900px)').matches"):
                drawer.hide()
            open_page(page)

        def nav_item(name, icon):
            button = ui.button(name, icon=icon, on_click=lambda: navigate(name)).props(
                "flat align=left no-caps"
            ).classes("nav-item w-full")
            if name == initial_page:
                button.classes("nav-active").props('aria-current="page"')
            nav_buttons[name] = button

        if user.get("role") == "student":
            groups = (("Workspace", ("Dashboard", "Equipment", "Reservations", "My loans", "Fines")),)
        else:
            groups = (
                ("Workspace", ("Dashboard", "Equipment", "Reservations", "My loans", "Loans", "Fines")),
                ("Operations", ("Repairs", "Restocking")),
                ("Directory", ("Laboratories", "Categories", "Study programs", "Students", "Users", "Audit log")),
            )
        with ui.element("nav").classes("sidebar-nav").props('aria-label="Main navigation"'):
            for title, names in groups:
                visible = [name for name in names if name == "Dashboard" or name in available]
                if visible:
                    with ui.element("div").classes("nav-group"):
                        if title:
                            ui.label(title).classes("nav-caption")
                        for entry in visible:
                            nav_item(entry, "space_dashboard" if entry == "Dashboard" else available[entry][0])
        with ui.element("div").classes("nav-footer"):
            nav_item("My profile", "person_outline")

    with ui.column().classes("workspace workspace-student" if user.get("role") == "student" else "workspace workspace-staff").props('role="main" aria-label="Workspace content"'):
        if user.get("must_change_password"):
            with ui.row().classes("w-full items-center gap-3 rounded-lg bg-amber-1 p-3 text-amber-10"):
                ui.icon("warning")
                ui.label("Please change your temporary password.")
                ui.button("Change password", on_click=lambda: open_page("My profile")).props("flat no-caps")
        await body(initial_page, scanned_label=qr)


if __name__ in {"__main__", "__mp_main__"}:
    ui.run(
        title="LabReserve",
        port=int(os.getenv("PORT", "8080")),
        reload=False,
        show=False,
    )
