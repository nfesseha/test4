"""Render one server-side result window, discarding responses to stale searches."""

from nicegui import ui

from .api import call
from .components import empty_state


def paged_results(path, *, filters, render, size=24):
    content = ui.column().classes("w-full gap-3")
    generation = 0
    cursors = {}

    async def load(offset=0):
        nonlocal generation
        if content.is_deleted:
            return
        if not offset:
            cursors.clear()
        generation += 1
        request = generation
        params = {**filters(), "limit": size}
        if offset in cursors:
            params["before"] = cursors[offset]
        else:
            params["offset"] = offset
        content.clear()
        with content:
            with ui.row().classes("items-center gap-2").props('role="status"'):
                ui.spinner(size="sm")
                ui.label("Loading results…").classes("profile-help")
        # Pagination removes the clicked button. Use a slot that survives that update.
        with content.client.content:
            ok, data = await call("GET", path, quiet=True, params=params)
        if request != generation or content.is_deleted:
            return

        content.clear()
        with content:
            if not ok or not isinstance(data, dict):
                empty_state("sync_problem", "Results could not be loaded")
                ui.button("Retry", on_click=lambda: load(offset)).props("outline no-caps")
                return

            rows = data["items"]
            if "next_before" in data:
                cursors[offset + size] = data["next_before"]
            render(rows, data)
            if offset or data["has_more"]:
                with ui.row().classes("w-full items-center justify-between").props('aria-label="Pagination"'):
                    previous = ui.button("Previous", icon="west", on_click=lambda: load(max(0, offset - size))).props("flat no-caps")
                    ui.label(f"Page {offset // size + 1}").classes("profile-help").props('aria-live="polite"')
                    next_page = ui.button("Next", icon="east", on_click=lambda: load(offset + size)).props("outline no-caps")
                    previous.set_enabled(bool(offset))
                    next_page.set_enabled(data["has_more"])

    return load
