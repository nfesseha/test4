# Backend

FastAPI API for LabReserve. The backend owns authentication, authorization, validation, booking rules, and database access.

## Requirements and configuration

Python 3.11+ and uv. From this directory, create the single local environment file:

```bash
cp .env.example .env
```

Open `.env` and set your own `SECRET_KEY` and `MANAGER_SETUP_SECRET` before the first run. Both the API and the population scripts automatically read this same file. Do not create another `.env` file, and never commit `.env`.

Settings:
- `SECRET_KEY`: signs JWT access tokens; keep it private and stable so sessions survive backend restarts.
- `MANAGER_SETUP_SECRET`: authorization for creating the first manager.
- `ACCESS_TOKEN_MINUTES`: access-token lifetime in minutes (default: 60).
- `DATABASE_URL`: database connection URL (default: local SQLite database).

## Run the API

From `backend/`:

```bash
uv run uvicorn app.main:app --reload
```

API: http://127.0.0.1:8000  
Interactive documentation: http://127.0.0.1:8000/docs

## Populate sample data

With the API already running, open another terminal in `backend/` and run:

```bash
uv run python populate.py
```

- On an empty database, the script uses `MANAGER_SETUP_SECRET` from the same `.env` file to create the default manager once, then imports sample data using that manager's authorization.
- On later runs, it asks for the existing manager's email and password.
- Existing sample records are checked before insertion, so rerunning the script does not simply duplicate them.
- Population uses the running API; it does not start another server.

Default local manager: **Alex Morgan** — `manager@demo.example` / `ManagerPass123!` (employee number `MGR-2026-001`). Change this demo password after the first sign-in.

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
- `GET /fines`, `POST /fines`
- `GET /repair-tickets`, `GET /restock-requests`

See `/docs` for the live OpenAPI contract.

## Tests

```bash
uv run pytest
```

Tests use isolated temporary SQLite databases. Do not commit local database files.


## Large inventories and history

- `GET /dashboard/summary` returns role-scoped counts, up to three queue records, and up to four featured equipment types. It aggregates stock in SQLite.
- `GET /equipment-catalogue` returns one page of equipment types and their stock counts. Search and stock filters run on the server.
- Collection endpoints such as `/equipment-units`, `/reservations`, `/students`, and `/audit-logs` accept `limit` (1–100), `offset`, and server-side search. A paginated response contains `items` and `has_more`. Record and audit pages also return `next_before` when more rows exist. Pass it as `before` to continue from that ID.
- Existing collection callers that omit `limit` receive the original array response. The web app requests only bounded pages for inventory, activity, and lookup results.
- The backend adds the query indexes to new and existing SQLite databases at startup.
