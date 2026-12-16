# Backend

FastAPI API for LabReserve. The backend owns authentication, authorization, validation, booking rules, and database access.

## Requirements and configuration

Python 3.11+ and uv. The local demo runs with the default configuration. To customize it, create a local environment file:

```bash
cp .env.example .env
```

Set your own `SECRET_KEY` and `MANAGER_SETUP_SECRET` in `.env`. The API and population scripts read this file.

Settings:
- `SECRET_KEY`: signs JWT access tokens; keep it private and stable so sessions survive backend restarts.
- `MANAGER_SETUP_SECRET`: authorization for creating the first manager.
- `ACCESS_TOKEN_MINUTES`: access-token lifetime in minutes (default: 60).
- `DATABASE_URL`: database connection URL. Leaving it unset uses `backend/booking.db`, seeded from the bundled SQLite snapshot when that file is first created. An explicitly configured URL uses the database it points to.

## Run the API

From `backend/`:

```bash
uv run uvicorn app.main:app --reload
```

API: http://127.0.0.1:8000  
Interactive documentation: http://127.0.0.1:8000/docs

## Demo database

On a fresh clone, the default database is initialized automatically from `sample_datas/demo.sqlite3`. The snapshot contains synthetic accounts, the catalogue, physical inventory, and sample activity. Equipment and profile photos are served from the bundled demo images. Bookings and other changes are saved in the local `booking.db`.

Sign in as the demo manager `manager@demo.example` with `ManagerPass123!`. See the [project README](../README.md#run-the-demo) for the other roles.

To populate a custom database, start the API with its `DATABASE_URL` configured, then run `uv run python populate.py` from `backend/`. For a new empty database, set `MANAGER_SETUP_SECRET` first so the importer can create a manager.

## Booking dates

- Reservation pickup date and planned return date are calendar dates (`YYYY-MM-DD`), not times.
- A pickup date cannot be in the past.
- The planned return date must be after pickup and no more than 15 days later.
- An approved reservation can be issued only on its pickup date.
- Uncollected reservations expire after their pickup date; expired records remain in history.

## Restock workflow

A technician requests a quantity for an existing equipment type. A manager approves or rejects the request. Approval authorizes the restock; it does not mark the goods as arrived. When the delivery physically arrives, the manager selects **Mark fulfilled**. The API creates the requested physical equipment-unit records in the technician's assigned laboratory and marks the request fulfilled in the same transaction.

## API behavior

The frontend uses named list/detail responses for equipment, reservations, loans, fines, repairs, and restock requests. These include related display names alongside IDs.

Important endpoints include:

- `GET /auth/me`, `GET /profile`, `POST /auth/change-password`
- `GET /equipment-types`, `GET /equipment-units`
- `POST /reservations`, `PATCH /reservations/{id}/decision`
- `POST /loans/issue/{reservation_id}`, `POST /loans/{id}/return`
- `GET /fines` for charges recorded during returns. Managers can get totals with `GET /fines/summary`.
- `POST /equipment-types/{id}/specifications` replaces specifications with a manager's multipart `file` containing a JSON object up to 1 MB.
- `POST /reservations/{id}/qr-label` generates a plain-text QR label for the student's own reservation. `POST /equipment-units/{id}/qr-label` generates a plain-text unit label for staff. Clients using the equipment endpoint with `frontend_url` can still request the older URL format.
- `GET /reservations?reservation_id={id}` matches one exact reservation. `GET /loans?unit_id={id}&active_only=true` finds the active loan for a physical unit.
- `GET /repair-tickets`, `GET /restock-requests`

See `/docs` for the live OpenAPI contract.

## Tests

```bash
uv run pytest
```

Tests use isolated temporary SQLite databases and verify the bundled snapshot separately.


## Large inventories and history

- `GET /dashboard/summary` returns role-scoped counts, up to three queue records, and up to four featured equipment types. It aggregates stock in SQLite.
- `GET /equipment-catalogue` returns one page of equipment types and their stock counts. Search and stock filters run on the server.
- Collection endpoints such as `/equipment-units`, `/reservations`, `/students`, and `/audit-logs` accept `limit` (1–100), `offset`, and server-side search. A paginated response contains `items` and `has_more`. Record and audit pages also return `next_before` when more rows exist. Pass it as `before` to continue from that ID.
- Existing collection callers that omit `limit` receive the original array response. The web app requests only bounded pages for inventory, activity, and lookup results.
- The backend adds the query indexes to new and existing SQLite databases at startup.
