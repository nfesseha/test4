# Frontend

NiceGUI web application for LabReserve. It communicates with the FastAPI backend over HTTP and does not connect directly to SQLite.

## Requirements

Python 3.13 and uv. The project uses the committed `pyproject.toml` and `uv.lock`.

## Run

Start the backend first. Then, from `frontend/`:

```bash
uv run python main.py
```

Open http://127.0.0.1:8080.

The frontend connects to `http://127.0.0.1:8000` by default. Override the address when needed:

```bash
API_URL=http://127.0.0.1:8000 uv run python main.py
```

## Session behavior

Authentication state is stored per browser tab. This allows different accounts and roles to be used in separate tabs without sharing access tokens.

## Main areas

- Student: equipment catalogue, reservation requests, own loans, fines, profile.
- Laboratory Technician: reservations and decisions, loans and returns, damage reports, restocking, equipment operations.
- Maintenance Technician: repair queue and repair status actions.
- Manager: equipment and reference data, users, fines, repairs, restocking decisions, audit log.

The backend remains authoritative for role permissions and business rules. A hidden frontend control is not a substitute for backend authorization.


## Large data sets

The dashboard uses a compact API summary. Catalogue, record, directory, and audit pages request one page of results at a time. Search and filters apply across the full database. Student history loads when you open a history section, and typing into a record picker searches beyond its first set of options.
