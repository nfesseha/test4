# AI.md — Team Development Guide

> Repository-wide instructions for every team member and AI coding assistant working on the University Laboratory Equipment Booking System.

## 1. Purpose of this file

This file defines shared project context, engineering principles, collaboration rules, and expectations for AI-assisted development. It applies across the repository and all workstreams: backend, frontend, database, data ingestion, testing, documentation, and equipment workflows.

It is not a replacement for the README files, API documentation, project requirements, or decisions agreed by the team. If implementation and documentation disagree, inspect the current code and tests, identify the discrepancy, and ask the responsible team members before making a consequential assumption.

## 2. Project overview

The University Laboratory Equipment Booking System is a web application for managing university laboratory equipment and its lifecycle. It is intended to help students find and request equipment, help laboratory staff manage reservations and loans, and help authorised staff maintain equipment and manage inventory.

The project includes these business areas:

- Equipment catalogue, categories, types, physical units, laboratories, and locations.
- User accounts, profiles, roles, and permissions.
- Equipment availability and reservations.
- Equipment collection, active loans, and returns.
- Damage reporting, repair tickets, and repair decisions.
- Fines and other loan-related records.
- Inventory restock requests and management decisions.
- Audit history.
- QR-based equipment identification.
- Cross-campus equipment transfers, where integrated and approved as part of the current application scope.

The project is also a database course project. Database design, data integrity, reproducible ingestion, query performance, parameterisation/security, testing, and evidence of evaluation are important deliverables—not optional extras.

## 3. Current architecture and technology

The agreed application architecture is:

```text
Browser
  |
  v
NiceGUI frontend
  |  HTTP / JSON
  v
FastAPI backend
  |
  v
SQLAlchemy
  |
  v
SQLite database
```

The backend is responsible for database access, authentication, authorisation, validation, and business rules. The frontend is a separate application and communicates with the backend through its HTTP API. The frontend must not import backend models or connect directly to the SQLite database.

### Main technologies

| Area | Technology | Responsibility |
|---|---|---|
| Frontend | NiceGUI | Browser-based application interface |
| Backend | FastAPI | HTTP API and application workflows |
| Data access | SQLAlchemy | Database models, queries, and transactions |
| Database | SQLite | Persistent relational data |
| Validation | Pydantic | API request/response validation |
| Language | Python | Application and workflow implementation |
| Dependency management | uv | Environments, dependencies, and lockfiles |
| Testing | pytest / unittest | Automated verification |

Node-RED appears in earlier planning and assignment material. The documented project decision changed the frontend to NiceGUI. Do not introduce Node-RED as a parallel frontend unless the team explicitly reverses that decision.

### Repository layout

The repository has contained separate `backend/` and `frontend/` applications, project documentation, and standalone workflow/testing material. Branches may differ in their exact file layout. Always inspect the target branch before assuming a path, entry point, or module exists.

Do not force a directory structure from another branch onto the branch being edited.

## 4. Branches and source-of-truth discipline

The repository has included these branches:

| Branch | Observed purpose / status |
|---|---|
| `main` | Default integration/project branch |
| `backend/booking-feature-updates` | Backend and booking workflow development |
| `frontend/nicegui` | NiceGUI frontend development |
| `frontend/exp` | Experimental frontend |
| `Feature/documentation` | Project charter, requirements, team and demonstration documentation |
| `Feature/schema` | Earlier schema/workflow work |
| `Feature/testing` | Earlier testing/workflow work |
| `moses/qr-returns-transfers` | Standalone QR, returns, and transfer workflow work |
| `backend_backup` | Earlier backend snapshot |

These names describe the branches observed when this guide was prepared. They do not guarantee that the branches are still active, current, or approved for integration.

Before changing code:

1. Confirm the current branch and working tree.
2. Read the branch README and relevant module documentation.
3. Inspect the latest implementation and tests on that branch.
4. Identify the owner of the affected component and coordinate cross-component changes.
5. Do not assume another branch's code has been merged.
6. Do not use an experimental or backup branch as the source of truth without team confirmation.

Use the team's agreed integration branch and pull-request process. Do not merge, rebase, force-push, or overwrite another person's work without authorisation.

## 5. Engineering principles

Apply these principles across all components:

- **Separation of concerns:** each layer and module has a clear responsibility.
- **Modular design:** group related behaviour into cohesive modules.
- **Loose coupling:** avoid unnecessary dependencies between components.
- **High cohesion:** keep closely related behaviour together.
- **Simplicity:** choose the simplest solution that satisfies the requirement.
- **Root-cause fixes:** correct the underlying defect instead of adding workaround after workaround.
- **Consistency:** follow existing naming, formatting, error-handling, and testing patterns.
- **Maintainability:** write code another team member can understand and safely change.
- **Traceability:** connect important requirements and decisions to implementation and tests.

Do not overengineer. Avoid unnecessary abstractions, generic frameworks, duplicated helper layers, premature optimisation, and unrelated refactoring. Do not create a new module or dependency unless it provides a clear benefit.

## 6. Component ownership and boundaries

### Frontend

The NiceGUI frontend is responsible for:

- Rendering pages, navigation, tables, cards, and forms.
- Calling backend endpoints through a central API/client layer.
- Presenting loading, empty, success, and error states.
- Providing convenient input validation and user feedback.
- Displaying actions appropriate to the signed-in user's role.
- Uploading supported files through the API.
- Refreshing affected views after successful operations.

The frontend must not:

- Access SQLite directly.
- Import backend SQLAlchemy models or database sessions.
- duplicate backend business rules as its source of truth.
- Treat hidden buttons or navigation items as security enforcement.
- Invent endpoints or API fields.

### Backend

The backend is responsible for:

- Authentication and authorisation.
- API contracts and validation.
- Database models, relationships, constraints, and transactions.
- Equipment availability and status transitions.
- Reservation, loan, return, repair, fine, and restock business rules.
- File validation and storage.
- Audit logging.
- Protecting data integrity when requests are repeated or concurrent.

Backend changes that affect the frontend must be communicated with the API contract, expected response, error behaviour, and any migration or setup implications.

### Database and data ingestion

Database and ingestion work must preserve:

- Correct primary and foreign keys.
- Appropriate uniqueness and integrity constraints.
- Consistent relationships between users, equipment types, physical units, laboratories, reservations, and loans.
- Reproducible sample-data loading.
- Safe handling of repeated ingestion.
- Parameterised queries for external input.
- Transactional behaviour for multi-step changes.

Do not solve a database integrity problem only by hiding invalid choices in the UI.

### Testing and evaluation

Testing work should verify both expected behaviour and invalid cases. Performance claims must be supported by repeatable measurements and recorded methodology. Security claims must be supported by tests or demonstrable evidence.

### Documentation

Documentation should describe the implementation that actually exists. Update relevant setup instructions, API notes, requirements, decisions, test evidence, and demonstration steps when behaviour changes.

## 7. Roles and permissions

The project documentation and current backend model identify four main roles:

- **Student**
- **Laboratory Technician**
- **Maintenance Technician**
- **Manager**

The backend's current permission checks are authoritative. Never infer permissions solely from a page label or an older role description.

At a high level, the system supports these responsibilities:

- Students discover equipment, request reservations, view their own borrowing activity, and use permitted student workflows.
- Laboratory Technicians manage equipment and reservation/loan workflows within their assigned permissions.
- Maintenance Technicians handle permitted repair and maintenance work.
- Managers handle privileged administration, inventory decisions, and management functions.

For every new action, verify:
1. Which roles may view the relevant record?
2. Which roles may create, update, approve, reject, or delete it?
3. Is the action limited to the user's own records or assigned laboratory?
4. Does the backend enforce the same rule?
5. Are unauthorised and cross-user requests tested?

Role-based UI visibility improves usability but is never a substitute for backend authorisation.

## 8. Core domain workflows

These descriptions provide shared vocabulary. The current backend implementation, API schemas, and approved requirements determine the exact transitions and rules.

### Equipment catalogue and availability

Distinguish between:
- **Equipment category:** a broad classification.
- **Equipment type:** a model or kind of equipment, including shared specifications and potentially an image.
- **Equipment unit:** an individual physical item that can be located, reserved, loaned, maintained, or retired.
- **Laboratory:** the location associated with equipment units.

Do not confuse an equipment type ID with a physical unit ID. Display readable names where available, while retaining identifiers for API operations.

### Reservations and borrowing

The documented workflow is:

```text
Student request
    |
    v
Pending reservation
    |             |
 Approved       Rejected
    |
 Equipment collection / loan issue
    |
 Active loan
    |
 Return
```

The current backend branch documents a single calendar `pickup_date` and a calendar `planned_return_at`. Reservations not collected by the permitted pickup date are expired by backend logic. Do not reintroduce a pickup-from/pickup-to range unless the API and team requirements change.

The project requirements have specified a maximum loan duration of 15 days in the current frontend work. Verify the current backend rule and API contract before changing or duplicating that validation.

Approval, allocation, expiry, and loan issuance must be enforced by the backend and database, not only by frontend checks.

### Returns, damage, and repair

A return records the equipment condition. An undamaged return can make the unit available again. A damaged return should keep the unit unavailable and follow the repair-ticket workflow.

The project documentation describes repair outcomes that may include repaired and approved, or unrepairable. Verify the exact current states and who may perform each transition before implementation.

Multi-step return operations should be consistent and transactional: the return/inspection, loan closure, equipment status, repair ticket, fine, and audit history must not be left in contradictory states.

### Fines

Fines are associated with loans and have a type, amount, and optional reason. Do not calculate, waive, or alter fine rules in the frontend. Confirm the backend's current calculation and permission rules.

### Restock requests

Laboratory staff can submit restock requests and authorised managers can decide them. Preserve the request history and decision. Do not assume that automatic demand forecasting exists; the documentation has described manual restock requests.

### QR identification and transfers

A standalone workflow branch contains QR label, return inspection, repair, and cross-campus transfer logic/tests. The documentation also notes that integration into the main backend must be verified.

Before using these workflows in the main application:
- Confirm that the functionality exists on the target integration branch.
- Confirm API endpoints, data models, permissions, and status values.
- Confirm whether QR labels identify equipment units or equipment types.
- Verify duplicate scans/submissions and invalid identifiers.
- For transfers, verify dispatch, receipt, location changes, and active-transfer constraints.

Do not claim a standalone module is integrated merely because its tests pass on another branch.

## 9. API and integration rules

- Treat the API contract as the boundary between frontend and backend.
- Inspect the current OpenAPI documentation and schemas before writing API calls.
- Use the existing shared API client where available.
- Use the actual HTTP method, path, request fields, response fields, and status codes.
- Handle authentication expiry and permission errors consistently.
- Distinguish network errors, validation errors, missing records, and server errors.
- Do not silently swallow exceptions or show raw stack traces to users.
- Do not add a frontend workaround for a backend contract defect without documenting it and coordinating with the backend owner.
- When changing an endpoint, identify every consumer and update tests and documentation.

For API changes, communicate:
- Endpoint and method.
- Request schema and required fields.
- Response schema.
- Authentication and role requirements.
- Expected error responses.
- Database or sample-data implications.

## 10. Security, privacy, and file handling

- Never commit secrets, passwords, API tokens, private keys, or populated environment files.
- Keep local configuration in ignored environment files; provide safe example files where needed.
- Never log passwords, tokens, or unnecessary personal data.
- Use password hashing and the existing authentication mechanisms; never store plaintext passwords.
- Use parameterised database access for user-controlled input.
- Enforce permissions on the backend for every protected operation.
- Validate uploaded file type and size on the server. Frontend validation is only a usability aid.
- Avoid exposing local filesystem paths or internal exception details.
- Do not commit generated user storage files, local databases, personal records, or uploaded user files unless they are intentionally approved fixtures.

## 11. Python and dependency management

The repository uses `uv` and `pyproject.toml` for Python dependency management. The frontend branch inspected for this guide pins Python 3.13 (`>=3.13,<3.14`). Backend and other branches may have their own Python constraints; inspect each application's `pyproject.toml` and `.python-version` before running commands.

Rules:

- Declare dependencies in the relevant application's `pyproject.toml`.
- Keep the corresponding `uv.lock` in sync.
- Do not manually patch generated lockfile internals.
- Do not mix unrelated dependency managers.
- Do not upgrade major dependency versions without checking compatibility and tests.
- Do not commit virtual environments or generated caches.

Typical commands, from the relevant application directory:

```bash
uv sync --locked
uv run pytest
```

When dependencies change:

```bash
uv lock
uv sync --locked
```

Use the actual test command documented by that application. Some standalone workflow tests use Python's `unittest`; do not assume every test suite uses the same runner.

## 12. Testing expectations

Before marking work complete:

1. Run the smallest relevant test suite.
2. Run broader tests when shared code, API contracts, database models, or common UI components change.
3. Add tests for new behaviour and important edge cases.
4. Test invalid input and unauthorised access where applicable.
5. Test repeated submissions and failure paths for state-changing operations.
6. Verify database constraints and transaction behaviour for multi-record operations.
7. For frontend work, verify the page against a running backend when possible.
8. Record tests that could not be run and explain why.

Do not report a test as passing if it was not run. Separate:
- Implemented but not tested.
- Static checks completed.
- Unit/integration tests passed.
- End-to-end behaviour verified.

## 13. Git and team collaboration

- Start by checking `git status` and the current branch.
- Pull or fetch the intended base branch before starting work, following the team's workflow.
- Work in the branch assigned to the task.
- Keep commits focused and use descriptive commit messages.
- Do not include unrelated formatting or generated files in a feature commit.
- Do not rewrite shared history or force-push without explicit team agreement.
- Do not discard another developer's uncommitted changes.
- Review diffs before committing.
- Open a pull request for integration where the team workflow requires it.
- Explain cross-branch dependencies and required merge order.
- Resolve conflicts deliberately; do not blindly choose one side.

When a task crosses boundaries, coordinate with the relevant owners rather than independently changing multiple components.

## 14. Instructions for AI coding assistants

Before making changes:

1. Read this file and the relevant README/documentation.
2. Inspect the current branch, working tree, and target files.
3. Search for existing implementations before adding new ones.
4. Trace the relevant data flow and API contract.
5. Identify which component owns the behaviour.
6. State any assumptions that could affect correctness.

While making changes:

- Make only changes needed for the requested task.
- Preserve established patterns unless they are the source of the defect.
- Keep code straightforward and maintainable.
- Avoid broad rewrites when a focused fix is sufficient.
- Do not invent requirements or claim unverified integration.
- Do not alter another workstream's code without a clear need and coordination.
- Never expose or commit secrets.

After making changes:

1. Summarise files changed and why.
2. Report tests and commands actually run.
3. State any untested behaviour, assumptions, or blockers.
4. Identify API or cross-team coordination required.
5. Mention any documentation that should be updated.

If a requirement is ambiguous and a wrong assumption could cause data loss, security issues, a breaking API change, or conflicting team work, stop and ask the smallest necessary clarification.

## 15. Documentation and project decisions

Keep project documentation aligned with the implementation. Important project documents have included:

- `README.md` — repository setup and overview.
- `backend/README.md` — backend setup, API, sample data, and backend tests.
- `frontend/README.md` — frontend setup and usage, when present on the target branch.
- `docs/charter.md` — project scope, actors, workflows, and architecture.
- `docs/requirements.md` — mandatory requirements and evidence.
- `docs/team.md` — team roles and contribution responsibilities.
- `docs/decision-log.md` — decisions and changes in project direction.
- `docs/demo-plan.md` — demonstration scenarios and evidence.

Some documentation branches contain historical or inconsistent references (for example, older Node-RED wording, older role names, or a startup command that may not match the current file tree). Verify instructions against the target branch before copying them into new documentation.

Record significant changes in the decision log rather than silently changing the project scope.

## 16. Definition of done

A task is complete when:

- The requested behaviour is implemented in the correct component.
- Existing functionality has not been unintentionally broken.
- API and database boundaries are respected.
- Permissions and data integrity are enforced in the correct layer.
- Relevant tests have been added or updated and run where possible.
- Documentation is updated when setup, behaviour, or contracts change.
- The diff contains only relevant files.
- The handoff clearly states what changed, what was tested, and what remains.

---

**Guiding rule:** Build one coherent system as a team. Keep responsibilities clear, respect component boundaries, verify behaviour against the current code, and prefer simple, tested, well-documented changes over clever or rushed workarounds.
