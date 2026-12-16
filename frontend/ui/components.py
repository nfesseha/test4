"""Display primitives shared by the workspace pages."""

from contextlib import contextmanager

from nicegui import context, ui

from .api import asset_url


STATUS_NAMES = {
    "on_loan": "On loan", "in_repair": "Under repair", "out_of_service": "Out of service",
    "unrepairable_proposed": "Unrepairable proposed", "returned": "Returned",
    "fulfilled": "Fulfilled", "proposed": "Awaiting decision",
}
STATUS_COLORS = {
    "available": ("#235843", "#E1F0E4"),
    "approved": ("#235843", "#E1F0E4"),
    "active": ("#235843", "#E1F0E4"),
    "paid": ("#235843", "#E1F0E4"), "fulfilled": ("#235843", "#E1F0E4"),
    "pending": ("#8A5A18", "#F8EEDC"),
    "unpaid": ("#8A5A18", "#F8EEDC"),
    "proposed": ("#8A5A18", "#F8EEDC"),
    "unrepairable_proposed": ("#96562F", "#F8E8DE"),
    "in_repair": ("#A43F46", "#F8E7E8"),
    "rejected": ("#A43F46", "#F8E7E8"),
    "unrepairable": ("#A43F46", "#F8E7E8"),
    "on_loan": ("#315D7A", "#E6EFF5"),
    "reserved": ("#456E86", "#E8F0F5"),
}


def status_name(status):
    return STATUS_NAMES.get(status, status.replace("_", " ").capitalize())


def status_pill(status):
    foreground, background = STATUS_COLORS.get(status, ("#48616B", "#EAF0F2"))
    return ui.label(status_name(status)).classes("status-pill").style(f"color:{foreground};background:{background}")


def heading(title, description=None):
    with ui.column().classes("gap-1 min-w-0"):
        with ui.element("h1").classes("dashboard-title"):
            ui.label(title)
        if description:
            ui.label(description).classes("page-description")


def empty_state(icon, title, message=None):
    with ui.element("section").classes("empty-state"):
        with ui.element("div").classes("record-icon"):
            ui.icon(icon)
        with ui.column().classes("gap-1 min-w-0"):
            ui.label(title).classes("record-title")
            if message:
                ui.label(message).classes("profile-help")


@contextmanager
def record_dialog(card_class="audit-details"):
    # A follow-up modal must outlive the detail dialog that launched it.
    with context.client.content, ui.dialog() as dialog, ui.card().classes(card_class):
        dialog.on("hide", dialog.delete)
        yield dialog


def details_list(fields):
    with ui.element("dl").classes("profile-details"):
        for title, value in fields:
            if value is not None and value != "":
                with ui.element("div"):
                    with ui.element("dt"):
                        ui.label(title)
                    with ui.element("dd"):
                        ui.label(str(value))


def equipment_media(image_path, category=None):
    key = (category or "").casefold()
    if any(word in key for word in ("biotech", "analysis")):
        art = "analysis"
    elif any(word in key for word in ("mechanical", "prototyping", "metrology", "robotics", "logistics")):
        art = "mechanical"
    elif any(word in key for word in ("computational", "digital", "media")):
        art = "computing"
    else:
        art = "electronics"

    with ui.element("div").classes("catalogue-media").props('aria-hidden="true"'):
        ui.element("div").classes(f"category-art category-{art}")
        if image_path:
            picture = ui.element("img").classes("catalogue-photo").props('alt="" loading="lazy"')
            picture.props["src"] = asset_url(image_path)
            picture.on("load", js_handler="""(event) => {
                const picture = event.target;
                picture.classList.toggle('is-photo', picture.naturalWidth > 128 || picture.naturalHeight > 128);
            }""")
