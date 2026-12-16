# Role-based acceptance checklist

Use this checklist for the browser-level acceptance pass after starting the backend, importing the sample data and starting the frontend. The automated backend tests and frontend syntax check do not replace these interactive checks.

## Test accounts

All sample accounts use the shared demo password documented in `backend/sample_datas/README.md`.

- Student: `hannah.mueller@student.demo.example`
- Laboratory technician: `anna.mueller@lab.demo.example`
- Maintenance technician: `lea.mueller@maintenance.demo.example`
- Manager: the manager account created during initialization

## 1. Session isolation

- Open the application in two separate browser tabs.
- Sign in as manager in tab A and as student in tab B.
- Confirm each tab keeps its own role, navigation, name and permissions.
- Reload both tabs and confirm neither account replaces the other.
- Sign out of one tab and confirm the other tab remains signed in.

## 2. Student workflow

- Confirm the equipment catalogue groups physical units by equipment type.
- Confirm each type shows available quantity and laboratory, without exposing internal unit IDs or storage details.
- Request equipment with a future pickup date and a planned return date after pickup.
- Confirm past pickup dates, same-day return dates and return periods over 15 days are rejected.
- Confirm the student sees only their own reservations, loans and fines.
- Confirm a student cannot approve/reject reservations, issue loans, mark fines paid, manage users or access another student's history.
- Confirm the student can report damage only for an active loan belonging to that student.
- Confirm the student can view their own profile and change their password.

## 3. Laboratory technician workflow

- Confirm the technician can see the reservation queue and student directory.
- Approve one pending reservation and reject another; verify the decision maker and decision date appear in reservation details.
- Confirm an approved reservation can be issued only on its pickup date.
- Issue the loan and return it once in good condition.
- Return another loan as damaged and confirm a repair ticket is created.
- Create a restock request and verify it appears in the manager's restock queue.
- Confirm the technician cannot create manager accounts, manage roles or mark a repair as completed.

## 4. Maintenance technician workflow

- Confirm the technician sees the repair queue and equipment context needed for repair.
- Mark a pending repair as repaired.
- Confirm the technician cannot approve the repaired ticket, issue/return loans, decide reservations, manage fines or manage users.
- Confirm a repair cannot be completed while the related loan is still active.

## 5. Manager workflow

- Create a user and confirm the temporary-password-change requirement is always enabled.
- Add an equipment type and physical units; upload or replace the equipment picture.
- Open a user and student record; verify related laboratory/programme names and student history are shown.
- Review reservations, loans, fines, repair tickets, restock requests and audit events.
- Mark a fine paid or waive it, then confirm the status is reflected in the student account.
- Approve or reject a completed repair and a restock request.
- Confirm manager-only reference-data and user-management pages are not visible to other roles.

## 6. Shared edge cases

- Try to reserve equipment when no units are available.
- Have two students request the same last available unit; approve one request and confirm the other cannot also be issued.
- Leave a reservation uncollected past its pickup date; confirm it expires with the late-pickup reason.
- Try to return the same loan twice.
- Try to report damage against a loan belonging to another student.
- Upload a valid JPG/PNG/WEBP image and reject an unsupported file or one larger than 5 MB.
- Restart the backend and confirm database records remain; confirm no database file is tracked by Git.
- Inspect SQLite triggers and attempt invalid role, status, date, fine and restock values directly; the database should reject them.

## 7. Business rules still needing confirmation

- **Late-return fine rate:** the current backend supports manually created fines but does not yet calculate a late-return fine automatically. The proposed default is €1 per calendar day late; confirm the amount before this rule is implemented.
- **Automatic restocking threshold:** restock requests currently follow the technician-to-manager workflow. An automatic reorder rule needs a threshold (for example, trigger when fewer than two units are available, or when availability stays at zero for a defined period). Do not treat the current manual workflow as automatic replenishment.

## Test status

The repository CI workflow runs backend pytest tests and a frontend Python syntax check on every branch push. The UI checklist above still needs a real browser pass with multiple simultaneously signed-in tabs and all three role accounts.
