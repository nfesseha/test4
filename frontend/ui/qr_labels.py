"""Print record identifiers and read text from scanned labels."""

from base64 import b64decode
import re

from nicegui import ui

from .api import call
from .components import record_dialog


def scanned_id(value, kind):
    match = re.fullmatch(rf"(?:{kind}:\s*)?([0-9]{{1,19}})", value.strip(), re.IGNORECASE)
    if not match:
        raise ValueError("Invalid record ID")
    number = int(match[1])
    if not 0 < number <= 2**63 - 1:
        raise ValueError("Invalid record ID")
    return number


async def print_qr_label(path, record_id, name):
    ok, data = await call("POST", f"{path}/{record_id}/qr-label")
    if not ok:
        return
    svg = data["svg"]
    payload = data["payload"]
    kind = payload.split(":", 1)[0].lower()
    with record_dialog("form-card qr-label-dialog") as dialog:
        with ui.column().classes("qr-print-label w-full items-center gap-1"):
            ui.label(name).classes("section-title text-center")
            ui.label(payload).classes("record-meta")
            ui.image(f"data:image/svg+xml;base64,{svg}").classes("w-56 h-56").props(
                f'alt="{kind.capitalize()} QR code"'
            )
        with ui.row().classes("w-full justify-end gap-2"):
            ui.button("Close", on_click=dialog.close).props("flat no-caps")
            ui.button("Download SVG", icon="download", on_click=lambda: ui.download(
                b64decode(svg), filename=f"{kind}-{record_id}.svg", media_type="image/svg+xml",
            )).props("outline no-caps")
            ui.button("Print", icon="print").props("unelevated no-caps").on(
                "click", js_handler="() => window.print()",
            )
    dialog.open()
