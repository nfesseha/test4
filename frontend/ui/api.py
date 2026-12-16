"""HTTP boundary between the NiceGUI frontend and the backend API."""

import os

import httpx
from nicegui import app, ui

API = os.getenv("API_URL", "http://127.0.0.1:8000").rstrip("/")

# Foreign-key field -> endpoint used to populate a select.
LOOKUPS = {
    "study_program_id": "/study-programs",
    "student_id": "/students",
    "laboratory_id": "/laboratories",
    "category_id": "/categories",
    "equipment_type_id": "/equipment-types",
    "type_id": "/equipment-types",
    "unit_id": "/equipment-units",
    "equipment_unit_id": "/equipment-units",
    "loan_id": "/loans",
    "program_id": "/study-programs",
    "lab_id": "/laboratories",
}

# Endpoint -> possible names of a record's own primary key.
OWN_IDS = {
    "/users": ("user_id",),
    "/students": ("student_id",),
    "/categories": ("category_id",),
    "/laboratories": ("laboratory_id", "lab_id"),
    "/study-programs": ("study_program_id", "program_id"),
    "/equipment-types": ("equipment_type_id", "type_id"),
    "/equipment-units": ("equipment_unit_id", "unit_id"),
    "/reservations": ("reservation_id",),
    "/loans": ("loan_id",),
    "/fines": ("fine_id",),
    "/repair-tickets": ("repair_ticket_id", "ticket_id"),
    "/restock-requests": ("restock_request_id", "request_id"),
    "/audit-logs": ("audit_log_id", "log_id"),
}


def headers() -> dict:
    token = app.storage.tab.get("token")
    return {"Authorization": f"Bearer {token}"} if token else {}


def asset_url(path: str | None) -> str | None:
    """Turn a backend static-file path into a URL the browser can load."""
    return f"{API}{path}" if path else None


def pk(row: dict, path: str):
    """Return a record's own primary key, regardless of its field name."""
    for key in ("id", *OWN_IDS.get(path, ())):
        if key in row:
            return row[key]
    return next((value for key, value in row.items() if key.endswith("_id")), None)


def me() -> dict:
    return app.storage.tab.get("me") or {}


def clear_session():
    last_account = app.storage.tab.get("last_account")
    app.storage.tab.clear()
    if last_account:
        app.storage.tab["last_account"] = last_account


def is_role(*wanted: str) -> bool:
    role = str(me().get("role", "")).lower()
    return any(role.startswith(prefix) for prefix in wanted)


def _show_error(response, data):
    detail = data.get("detail", data) if isinstance(data, dict) else data
    if isinstance(detail, list):
        detail = "; ".join(
            f"{item.get('loc', ['field'])[-1]}: {item.get('msg', 'Invalid value')}"
            for item in detail if isinstance(item, dict)
        )
    message = detail if response.status_code < 500 and isinstance(detail, str) else "The booking service could not complete the request. Try again."
    ui.notify(message, type="negative", multi_line=True)


def _decode(response):
    try:
        return response.json() if response.content else None
    except ValueError:
        return response.text


async def call(method: str, path: str, *, quiet: bool = False,
               auth_headers: dict | None = None, **kwargs):
    """Make a JSON API request and return (success, response_data).

    Capture tab authentication in the caller's UI context when requests are
    spawned as background tasks (for example with asyncio.gather).
    """
    request_headers = auth_headers if auth_headers is not None else headers()
    try:
        async with httpx.AsyncClient(base_url=API, timeout=15) as client:
            response = await client.request(method, path, headers=request_headers, **kwargs)
    except httpx.HTTPError:
        if not quiet:
            ui.notify("The booking service is unavailable. Try again.", type="negative")
        return False, None

    data = _decode(response)
    if response.is_success:
        return True, data

    if response.status_code == 401 and path != "/auth/login":
        clear_session()
        ui.navigate.to("/")

    if not quiet:
        _show_error(response, data)
    return False, data


async def upload(path: str, filename: str, content: bytes, content_type: str):
    """Upload an image using the backend's multipart/form-data contract."""
    try:
        async with httpx.AsyncClient(base_url=API, timeout=30) as client:
            response = await client.post(
                path,
                headers=headers(),
                files={"photo": (filename, content, content_type)},
            )
    except httpx.HTTPError:
        ui.notify("The booking service is unavailable. Try again.", type="negative")
        return False, None

    data = _decode(response)
    if response.is_success:
        return True, data
    if response.status_code == 401:
        clear_session()
        ui.navigate.to("/")
    _show_error(response, data)
    return False, data
