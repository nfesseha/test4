# Project Backlog — University Laboratory Equipment Booking System

> **Purpose:** Team-wide source of truth for planned, ongoing, and verified work across the repository. This backlog is shared by all workstreams; it is not a personal task list.
>
> **Last reviewed:** 14 December 2026  
> **Status policy:** Items are marked **Needs verification** unless completion is demonstrated in the current target branch and supported by tests or a reproducible check. Do not treat a feature on a separate branch as integrated into the project.

## 1. Project direction and constraints

The current application architecture is:

`Browser → NiceGUI frontend → HTTP/JSON → FastAPI backend → SQLAlchemy → SQLite`

- The backend is the source of truth for persistence, authentication, authorization, validation, and business rules.
- The frontend communicates with the backend through its HTTP API. It must not connect directly to SQLite, import backend models, or duplicate backend business logic.
- The current frontend direction is **NiceGUI**. Earlier Node-RED tasks and implementation plans are historical and are superseded.
- The frontend must adapt to the existing backend contract. Do not change backend behavior merely to make a frontend implementation easier.
- Keep the implementation simple: separation of concerns, modular design, loose coupling, high cohesion, and no unnecessary abstractions.
- Use the repository's existing dependency and environment conventions. The current frontend documentation specifies Python 3.13 (`>=3.13,<3.14`); check each project's `pyproject.toml` and `.python-version` before changing versions.
- Use `uv`, `pyproject.toml`, and the committed `uv.lock` where applicable. Do not casually regenerate or remove lock files.
- Never commit secrets, local environment files, local databases, caches, virtual environments, or generated user data.

## 2. Status and priority conventions

### Status

- **Needs verification** — mentioned in planning or documentation, but not confirmed in the current integration branch.
- **Ready** — requirements and dependencies are clear; implementation can begin.
- **In progress** — actively being implemented on a named branch.
- **Blocked** — cannot proceed until a dependency or decision is resolved.
- **Done** — implemented, reviewed, tested, and integrated into the agreed target branch.
- **Deferred** — intentionally postponed; keep the reason in the task notes.

Do not change an item to **Done** because code exists only in an unmerged feature branch.

### Priority

- **P0 — Essential:** required for a working, safe end-to-end application or project demonstration.
- **P1 — Important:** core workflow or important role functionality.
- **P2 — Follow-up:** valuable enhancement after the core workflows are stable.

## 3. Team workstreams and ownership

The original team division established these responsibility areas. Keep the workstream ownership unless the team explicitly reallocates it; confirm the current person/branch assignment before assigning an individual.

| Workstream | Original responsibility | Main scope |
|---|---|---|
| WS-01 | Person 1 — Documentation and backlog | Requirements, project documentation, backlog maintenance, workflow descriptions |
| WS-02 | Person 2 — Schema and backend data model | Database schema, relationships, constraints, migrations and backend contracts |
| WS-03 | Person 3 — Data ingestion | Sample/realistic data, import process, data validation and reproducibility |
| WS-04 | Person 4 — Booking logic | Booking/reservation rules, allocation, approval, loans, returns and related backend workflows |
| WS-05 | Person 5 — Frontend | Current NiceGUI frontend, API integration, role-based interface and end-to-end usability |
| WS-06 | Person 6 — QR, returns and transfers | QR identification and associated return/transfer workflows; integration must be verified |
| WS-07 | Person 7 — Testing, performance and security | Automated tests, integration checks, query/performance evaluation and security review |

**Coordination rules**
1. Develop on the assigned feature branch and push work there.
2. Keep `main` for reviewed, working code; integrate through pull requests.
3. Coordinate API/schema changes with dependent workstreams before implementation.
4. A branch name does not prove that its work is current or merged. Check the branch head and compare it with the target branch.
5. Record a task's branch, owner, dependency, and evidence when work starts or is completed.

## 4. P0 — Establish a reliable integrated application

### BL-001 — Confirm the integration baseline
- **Workstream:** WS-01, all workstreams
- **Status:** Needs verification
- **Deliverable:** A clearly identified integration branch and documented run instructions.
- **Acceptance criteria:**
  - The team agrees which branch is the current integration/source-of-truth branch.
  - The backend and frontend start using the documented commands.
  - The frontend can reach the backend API at the configured URL.
  - The README accurately reflects the current entry points, ports, environment variables, and setup steps.
  - Branch-specific work is not described as integrated until merged and checked.

### BL-002 — Verify backend API contract
- **Workstream:** WS-02, WS-04, WS-05
- **Status:** Needs verification
- **Deliverable:** A verified API contract for frontend integration.
- **Acceptance criteria:**
  - Review the live OpenAPI documentation at `/docs` or `/openapi.json`.
  - Record the supported authentication flow, token format, request/response schemas, status codes, and role permissions.
  - Verify the endpoints used for users/profiles, laboratories, equipment categories/types/units, reservations, loans/returns, fines, repair tickets, restocking, and audit history where present.
  - Identify unavailable or incomplete operations explicitly; do not invent endpoints.
  - Frontend requests and error handling match the actual backend contract.

### BL-003 — Implement reliable frontend API client and authentication
- **Workstream:** WS-05
- **Priority:** P0
- **Status:** Needs verification
- **Deliverable:** A small, reusable HTTP client and stable login/session flow.
- **Acceptance criteria:**
  - API base URL is configurable through the documented environment variable.
  - Authentication credentials and tokens are handled safely.
  - Authenticated requests attach the required token.
  - Expired/invalid sessions are handled consistently.
  - Network errors, validation errors, and authorization failures produce understandable feedback.
  - No secrets or credentials are hard-coded or logged.
  - API access is centralized rather than duplicated across page components.

### BL-004 — Deliver role-based application navigation
- **Workstream:** WS-05, WS-02
- **Priority:** P0
- **Status:** Needs verification
- **Deliverable:** An authenticated interface that reflects the supported roles.
- **Roles:** Student, Laboratory Technician, Maintenance Technician, Manager.
- **Acceptance criteria:**
  - Each role sees only the pages and actions appropriate to its permissions.
  - Hiding a control in the frontend is not treated as authorization; backend permission checks remain authoritative.
  - Unauthorized API responses are handled safely.
  - Navigation and access are verified for every supported role.

## 5. P0/P1 — Core equipment and reservation workflows

### BL-010 — Equipment catalogue and availability
- **Workstream:** WS-05, WS-02, WS-03
- **Priority:** P0
- **Status:** Needs verification
- **Deliverable:** A usable equipment catalogue backed by API data.
- **Acceptance criteria:**
  - Display equipment using human-readable names and useful details, not internal IDs alone.
  - Show equipment type/category and relevant laboratory/location information where returned by the API.
  - Display availability/status based on backend data.
  - Support search, filtering, sorting, loading states, empty states, and API error states.
  - Equipment images are displayed when the backend provides them.

### BL-011 — Equipment type and unit management
- **Workstream:** WS-05, WS-02
- **Priority:** P1
- **Status:** Needs verification
- **Deliverable:** Role-appropriate equipment management screens.
- **Acceptance criteria:**
  - Only Managers can access equipment-type creation/management if that is the backend's permission rule.
  - The equipment table displays the equipment type name rather than only its type ID.
  - Physical equipment units and their statuses are represented distinctly from equipment types.
  - Frontend forms follow backend validation and do not duplicate business rules.

### BL-012 — Student reservation request
- **Workstream:** WS-04, WS-05
- **Priority:** P0
- **Status:** Needs verification
- **Deliverable:** A student-facing reservation workflow.
- **Acceptance criteria:**
  - Students can view available equipment and submit a reservation request using supported API operations.
  - The interface displays request status and relevant dates.
  - Duplicate, invalid, unavailable, or conflicting requests are handled using backend responses.
  - The interface does not claim that a request is approved until the backend confirms it.

### BL-013 — Reservation review and decision
- **Workstream:** WS-04, WS-05
- **Priority:** P0
- **Status:** Needs verification
- **Deliverable:** The appropriate staff review workflow, if supported by the current backend.
- **Acceptance criteria:**
  - Verify whether reservation approval/rejection endpoints exist; do not confuse repair-ticket approval with booking approval.
  - If supported, authorized staff can review pending requests and submit the permitted decision.
  - The UI shows the backend-confirmed result and handles stale or already-processed requests.
  - If not supported, document the gap rather than simulating approval in the frontend.

### BL-014 — Loan pickup and issue
- **Workstream:** WS-04, WS-05
- **Priority:** P0
- **Status:** Needs verification
- **Deliverable:** A staff workflow to issue reserved equipment and record the loan.
- **Acceptance criteria:**
  - Pickup scheduling uses one pickup date; do not ask for a redundant pickup-from and pickup-to range.
  - A reservation not collected on its pickup date follows the backend's expiry behavior.
  - Staff actions are restricted to authorized roles.
  - The loan state and due date shown in the UI come from the backend.

### BL-015 — Loan return
- **Workstream:** WS-04, WS-05, WS-06
- **Priority:** P0
- **Status:** Needs verification
- **Deliverable:** A return workflow that records the return through the backend.
- **Acceptance criteria:**
  - Staff can locate the relevant loan and submit a return using supported API operations.
  - The interface shows the confirmed return status.
  - Any late/damage penalties are calculated by the backend, not independently in the frontend.
  - QR-based identification is included only if the QR feature is present in the integration branch.

## 6. P1 — Maintenance, fines, restocking and user profiles

### BL-020 — Damage reporting
- **Workstream:** WS-04, WS-05, WS-06
- **Priority:** P1
- **Status:** Needs verification
- **Deliverable:** A damage-reporting workflow tied to the relevant loan/equipment.
- **Acceptance criteria:**
  - Students can report damage only for equipment they have actually borrowed, and only while the loan is in the appropriate active/loaded state defined by the backend.
  - The UI does not permit a student to report damage against arbitrary equipment.
  - Staff can view the resulting report where supported.
  - Backend validation remains authoritative.

### BL-021 — Repair ticket workflow
- **Workstream:** WS-04, WS-05
- **Priority:** P1
- **Status:** Needs verification
- **Deliverable:** Maintenance views for repair tickets and their permitted status transitions.
- **Acceptance criteria:**
  - Maintenance Technicians can see relevant repair work and update only permitted fields/statuses.
  - Any repair approval or unrepairable decision follows the backend's actual state machine.
  - Repair approval is not presented as reservation approval.
  - The UI displays backend-confirmed status and validation errors.

### BL-022 — Fines and penalties
- **Workstream:** WS-04, WS-05
- **Priority:** P1
- **Status:** Needs verification
- **Deliverable:** Role-appropriate fine/penalty views and supported actions.
- **Acceptance criteria:**
  - Display penalty details returned by the backend.
  - Late fees and damage penalties are never recalculated as frontend business logic.
  - Any payment, waiver, or adjustment control is shown only if a corresponding backend operation and permission exist.

### BL-023 — Restock requests and manager decisions
- **Workstream:** WS-04, WS-05
- **Priority:** P1
- **Status:** Needs verification
- **Deliverable:** A restocking workflow for the roles supported by the backend.
- **Acceptance criteria:**
  - Authorized users can submit/view restock requests where supported.
  - Only the Manager can perform manager-only decisions.
  - Status changes and quantities are confirmed by the backend.
  - Empty, pending, approved, and rejected states are communicated clearly where applicable.

### BL-024 — Profile and image handling
- **Workstream:** WS-05, WS-02
- **Priority:** P1
- **Status:** Needs verification
- **Deliverable:** Profile and equipment image controls using the backend's supported upload mechanism.
- **Acceptance criteria:**
  - Users can browse/select a local image file rather than entering a path as plain text.
  - Profile pictures and equipment pictures are supported only where the API allows them.
  - Remove the decorative profile banner/background from the profile page.
  - Image validation, upload limits, and error handling follow the backend contract.
  - Password-change UI includes a working show/hide password control.
  - Passwords are never displayed or logged.

## 7. P1/P2 — QR, transfers, reporting and auditability

### BL-030 — Verify QR feature integration
- **Workstream:** WS-06, WS-02, WS-04, WS-05
- **Priority:** P1
- **Status:** Needs verification
- **Deliverable:** A decision on the QR feature branch and an integration plan.
- **Acceptance criteria:**
  - Inspect `moses/qr-returns-transfers` and compare it with the agreed integration branch.
  - Identify which QR-related backend/frontend changes are complete, tested, and compatible.
  - Do not claim QR functionality is available until the code is merged and end-to-end verified.
  - Document QR generation, lookup, and scanning behavior supported by the actual implementation.

### BL-031 — Equipment transfer workflow
- **Workstream:** WS-06, WS-02, WS-04
- **Priority:** P2
- **Status:** Needs verification
- **Deliverable:** A traceable equipment transfer workflow, if supported by the backend.
- **Acceptance criteria:**
  - Verify transfer endpoints, permitted roles, source/destination locations, and status transitions.
  - Record transfers through the backend.
  - Preserve equipment location/history and prevent unsupported frontend-only state changes.

### BL-032 — Manager dashboard and reporting
- **Workstream:** WS-05, WS-02, WS-04
- **Priority:** P2
- **Status:** Needs verification
- **Deliverable:** A manager-facing summary using real backend data.
- **Acceptance criteria:**
  - Show only metrics that can be derived from supported API responses.
  - Include sensible loading, empty, and error states.
  - Do not invent statistics or query the SQLite database from the frontend.
  - Keep the dashboard separate from operational workflows.

### BL-033 — Audit history
- **Workstream:** WS-02, WS-04, WS-05
- **Priority:** P1
- **Status:** Needs verification
- **Deliverable:** A role-appropriate view of audit events, if exposed by the backend.
- **Acceptance criteria:**
  - Verify the audit API and its permission rules.
  - Display actor, action, target, and timestamp fields when provided.
  - Do not expose sensitive information or provide frontend controls to alter audit history.

## 8. P0/P1 — Data quality, testing, performance and security

### BL-040 — Reproducible sample-data ingestion
- **Workstream:** WS-03, WS-02
- **Priority:** P1
- **Status:** Needs verification
- **Deliverable:** Documented, repeatable sample-data setup.
- **Acceptance criteria:**
  - Sample data is loaded through the supported importer/API workflow.
  - Import behavior is documented, including prerequisites and whether repeated runs are safe.
  - Invalid references and malformed records are reported clearly.
  - No one is instructed to run destructive migrations, reset a database, or re-import data without understanding the impact.

### BL-041 — Backend automated tests
- **Workstream:** WS-07, WS-02, WS-04
- **Priority:** P0
- **Status:** Needs verification
- **Deliverable:** Automated tests for backend routes, validation, permissions, and business rules.
- **Acceptance criteria:**
  - Tests cover successful and failing cases for core equipment, reservation, loan, return, repair, and role-protected operations.
  - Important state transitions and boundary conditions are covered.
  - Tests use isolated/test data and do not damage a developer's real database.
  - Test commands and prerequisites are documented.

### BL-042 — Frontend and API integration tests
- **Workstream:** WS-07, WS-05
- **Priority:** P0
- **Status:** Needs verification
- **Deliverable:** Repeatable checks of the main user journeys across the UI and API.
- **Acceptance criteria:**
  - Verify login and role access for all supported roles.
  - Verify catalogue → reservation → staff decision (if supported) → pickup/loan → return.
  - Verify damage, repair, fines, restocking, and QR flows where implemented.
  - Verify API failures and invalid inputs do not leave misleading UI state.
  - Record the test environment and results.

### BL-043 — Security review
- **Workstream:** WS-07, WS-02, WS-05
- **Priority:** P0
- **Status:** Needs verification
- **Deliverable:** A focused security review of authentication, authorization, input handling, and configuration.
- **Acceptance criteria:**
  - Backend enforces authorization for every protected operation.
  - Frontend does not expose secrets, tokens, or passwords.
  - Queries and data access remain parameterized/ORM-based on the backend.
  - Uploads are validated and restricted according to backend rules.
  - Error messages do not reveal secrets or unnecessary internal details.
  - `.env`, local databases, and credentials are excluded from commits.

### BL-044 — Performance and database evaluation
- **Workstream:** WS-07, WS-02
- **Priority:** P1
- **Status:** Needs verification
- **Deliverable:** Measured evidence for relevant database and API performance.
- **Acceptance criteria:**
  - Identify representative queries and realistic data volumes.
  - Measure performance using a reproducible procedure.
  - Document indexes or query changes with evidence and rationale.
  - Avoid premature optimization and preserve correctness/integrity.

## 9. P1 — Documentation and project handover

### BL-050 — Keep project documentation aligned
- **Workstream:** WS-01, all workstreams
- **Priority:** P1
- **Status:** Needs verification
- **Deliverable:** Accurate root and component documentation.
- **Acceptance criteria:**
  - Root README explains architecture, setup, run commands, ports, and test commands.
  - Backend and frontend READMEs describe their own responsibilities and setup.
  - API and workflow documentation matches implemented behavior.
  - Historical Node-RED instructions are removed or clearly labelled as obsolete.
  - Environment variables and required Python versions are consistent with project configuration.

### BL-051 — Final demonstration and handover
- **Workstream:** All workstreams
- **Priority:** P1
- **Status:** Needs verification
- **Deliverable:** A reproducible project demonstration and concise handover notes.
- **Acceptance criteria:**
  - Demonstrate the core role-based workflows with known test accounts/data.
  - Explain the frontend/backend boundary and how to start both services.
  - Show test results and known limitations.
  - Clearly distinguish completed functionality from deferred or branch-only work.

## 10. Historical frontend task mapping

The earlier frontend plan used tasks T-32 to T-39 for Node-RED. That implementation direction has been replaced by NiceGUI. Preserve the underlying requirements, not the old technology:

| Historical task | Original intent | Current backlog item |
|---|---|---|
| T-32 | Connect frontend to data/API | BL-002, BL-003 |
| T-33 | Equipment availability view | BL-010 |
| T-34 | Filters and sorting | BL-010 |
| T-35 | Booking request form | BL-012 |
| T-36 | Staff approval view | BL-013 |
| T-37 | Manager dashboard | BL-032 |
| T-38 | Secure interface queries | BL-003, BL-043 |
| T-39 | Export/document frontend flows | BL-050, BL-051 (NiceGUI documentation and handover) |

Do not revive Node-RED-specific tasks unless the team explicitly changes the frontend decision.

## 11. Dependencies and coordination

- **Schema/backend contract → ingestion and frontend:** WS-02 must communicate stable entity relationships and API schemas to WS-03 and WS-05.
- **Ingestion → testing/demo:** WS-03 provides reproducible, non-sensitive data for WS-07 and demonstrations.
- **Booking rules → frontend workflows:** WS-04 defines and implements business rules; WS-05 presents the supported operations without reimplementing them.
- **QR/transfers → backend and frontend integration:** WS-06 coordinates with WS-02/WS-04 and WS-05 before claiming an end-to-end feature.
- **Testing → integration:** WS-07 verifies the behavior before a pull request is considered ready for integration.
- **Documentation → all workstreams:** update the relevant documentation when commands, contracts, workflows, or supported features change.

## 12. How to maintain this backlog

For every task moved to **In progress**, add or maintain:
- Current owner/workstream.
- Working branch.
- Any blocking dependency.
- A short implementation note if scope needs clarification.

For every task moved to **Done**, require:
- Code merged into the agreed integration branch.
- Relevant tests/checks passing.
- Documentation updated where needed.
- A pull request or commit reference recorded in the task notes.

When requirements change:
1. Update the relevant task instead of creating duplicate tasks.
2. Mark superseded work as **Deferred** and explain why.
3. Re-check dependent tasks.
4. Keep this file technology-neutral where possible and keep implementation details in the component README or source code.

## 13. Current known uncertainties

The following points must be verified against the current integration branch and live API before implementation or demonstration:
- Which branch the team currently treats as the integration branch.
- Which backend endpoints and role permissions are currently available.
- Whether reservation approval is supported separately from repair-ticket approval.
- Whether the 15-day maximum loan period and pickup-date expiry rule are enforced by the current backend.
- Which image upload operations and file constraints are supported.
- Whether QR scanning, equipment transfers, audit history, and dashboard metrics are integrated.
- Which tasks from the original team allocation have been completed, reassigned, or merged.

**Guiding rule:** This backlog records agreed work and explicit verification needs. The running code, current API contract, tests, and reviewed pull requests determine what is actually implemented.
