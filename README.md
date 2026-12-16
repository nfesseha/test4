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

## Run the demo

Clone the project, then start the backend and frontend in separate terminals.

```bash
git clone https://github.com/nfesseha/test4.git
cd test4
```

**Backend**

```bash
cd backend
uv run uvicorn app.main:app --reload
```

The first start copies the bundled SQLite demo to `backend/booking.db`. The app opens with 24,300 equipment units, demo accounts, and sample booking history. Existing local databases are reused.

**Frontend**

In another terminal, from the repository root:

```bash
cd frontend
uv run python main.py
```

Open [LabReserve](http://127.0.0.1:8080/). The [API documentation](http://127.0.0.1:8000/docs) is also available locally.

| Demo role | Email | Password |
|---|---|---|
| Manager | `manager@demo.example` | `ManagerPass123!` |
| Student | `hannah.mueller@student.demo.example` | `HSBIDemo!2026` |
| Laboratory technician | `anna.mueller@lab.demo.example` | `HSBIDemo!2026` |
| Maintenance technician | `lea.mueller@maintenance.demo.example` | `HSBIDemo!2026` |

For custom database and authentication settings, see the [backend configuration](backend/README.md#requirements-and-configuration).

## Equipment files and QR labels

- Managers can replace equipment images or upload specifications from **Equipment → Details**. Choose a file, then select **Confirm upload**. Specifications are available as a JSON download.
- Managers can open **Fines** to see total collections and counts for paid, unpaid, and waived fines.
- Students can print or download a QR label from a reservation card. Laboratory technicians can enter its ID or the full scanned text in **Reservations → Find reservation**. The dashboard queue has a shortcut to this lookup.
- For returns, scan the label on the physical unit. Enter its ID or the full scanned text in **Loans → Find active loan**, then open the matched loan and select **Return**.

New labels contain plain text such as `Reservation: 42` or `Equipment: 87`. The ID is also printed below the equipment name.

## Tests

```bash
cd backend
uv run pytest
```

See [docs/acceptance-checklist.md](docs/acceptance-checklist.md) for role-by-role browser checks.

## Sample data

The SQLite snapshot, source CSV/JSON files, and pictures are stored in [backend/sample_datas](backend/sample_datas/). The importer is available for explicitly configured databases.

## Development rules

- Keep working databases, local environment files, virtual environments, caches, and NiceGUI state out of version control. The synthetic demo snapshot is the shared fixture.
- Keep `ingest.py` as the sample-data importer.
- Keep backend business rules and authorization in FastAPI.
- Keep frontend API access in `frontend/ui/api.py`.
- Make changes on feature branches and integrate through reviewed pull requests.
