# University Laboratory Equipment Booking System

LabReserve is a university equipment booking application built with a **FastAPI backend**, **SQLite database**, and **NiceGUI frontend**.

## Architecture

```text
Browser
  └── NiceGUI frontend (frontend/)
        └── HTTP/JSON API
              └── FastAPI backend (backend/)
                    └── SQLAlchemy + SQLite
```

The backend owns authentication, authorization, validation, booking rules, and persistence. The frontend communicates with it through the API; it does not access the database directly.

## Requirements

- Git
- [uv](https://docs.astral.sh/uv/)
- Python 3.11+ for the backend
- Python 3.13 for the frontend

## First-time setup

```bash
git clone --branch full-stack-ui-overhaul https://github.com/nfesseha/University-Labratory-Equiment-Booking-System.git
cd University-Labratory-Equiment-Booking-System
cp backend/.env.example backend/.env
# Edit backend/.env and set your own SECRET_KEY and MANAGER_SETUP_SECRET
uv sync --project backend
uv sync --project frontend
```

Copy `backend/.env.example` to `backend/.env` and set your own `SECRET_KEY` and `MANAGER_SETUP_SECRET`. Keep both values private and do not commit `.env` or database files. The JWT key stays stable across backend restarts, so existing sessions remain valid.

## Run the application

Open separate terminals from the repository root.

**1. Start the backend**

```bash
cd backend
uv run uvicorn app.main:app --reload
```

**2. Populate sample data**

In another terminal:

```bash
cd backend
uv run python ingest.py
```

On an empty database, the importer creates the default manager and imports the sample data without prompting. On later runs, it asks for the existing manager's credentials. It uses the running API and does not start another server.

**Default manager account**

| Field | Value |
|---|---|
| Name | Alex Morgan |
| Email | `manager@demo.example` |
| Password | `ManagerPass123!` |
| Employee number | `MGR-2026-001` |

This is a local demonstration account. Change its password after the first sign-in.

**3. Start the frontend**

```bash
cd frontend
uv run python main.py
```

Frontend: http://127.0.0.1:8080  
Backend: http://127.0.0.1:8000  
API documentation: http://127.0.0.1:8000/docs

## Tests

```bash
cd backend
uv run pytest
```

See [docs/acceptance-checklist.md](docs/acceptance-checklist.md) for role-by-role browser checks.

## Sample data

Sample CSV/JSON files and pictures are stored in `backend/sample_datas/`. `ingest.py` imports records through the normal API endpoints. The one-time setup secret authorizes only the initial manager creation; all subsequent sample-data creation uses that manager's normal authorization.

## Development rules

- Do not commit SQLite databases, local environment files, virtual environments, caches, or generated NiceGUI state.
- Keep `ingest.py` as the sample-data importer.
- Keep backend business rules and authorization in FastAPI.
- Keep frontend API access in `frontend/ui/api.py`.
- Make changes on feature branches and integrate through reviewed pull requests.
