"""Shared on-demand QR print controls for equipment details."""

from base64 import b64decode

from nicegui import ui

from .api import call


def qr_label_controls(path, record_id, name, kind, frontend_url):
    panel = ui.column().classes("w-full items-center")
    panel.set_visibility(False)

    async def open_label():
        button.disable()
        try:
            ok, data = await call(
                "POST", f"{path}/{record_id}/qr-label", json={"frontend_url": frontend_url},
            )
            if not ok:
                return
            svg = data["svg"]
            with panel:
                with ui.column().classes("qr-print-label items-center"):
                    ui.label(name).classes("text-lg font-bold")
                    ui.label(kind)
                    ui.image(f"data:image/svg+xml;base64,{svg}").classes("w-56 h-56").props(
                        'alt="Equipment QR label"'
                    )
                with ui.row().classes("gap-2"):
                    ui.button("Print", icon="print").props("unelevated no-caps").on(
                        "click", js_handler="() => window.print()",
                    )
                    ui.button("Download SVG", icon="download", on_click=lambda: ui.download(
                        b64decode(svg), filename=f"equipment-{kind.lower()}-{record_id}.svg",
                        media_type="image/svg+xml",
                    )).props("flat no-caps")
            panel.set_visibility(True)
            button.set_visibility(False)
        finally:
            button.enable()

    button = ui.button("Show QR label", icon="qr_code", on_click=open_label).props("flat no-caps")
