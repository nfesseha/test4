"""Single manager-facing equipment inventory page.

The backend keeps catalogue entries and physical stock separate, but the UI
presents them as one equipment inventory.
"""

from .equipment_units import equipment_units_page


async def equipment_page(
    available, *, frontend_url, scanned_label=None, initial_status=None, initial_type=None,
):
    _, units_path, create_unit, unit_actions = available["Equipment"]
    await equipment_units_page(
        "Equipment", units_path, create_unit, unit_actions, frontend_url=frontend_url,
        scanned_label=scanned_label, initial_status=initial_status, initial_type=initial_type,
    )
