# Sample data

This directory contains a large synthetic university laboratory demonstration dataset for LabReserve. It exercises catalogue browsing, inventory quantities, laboratory filters, reservations, returns, damage reports and maintenance workflows. It is not an official HSBI inventory.

## SQLite snapshot

`demo.sqlite3` is the published synthetic snapshot. On first run, the default backend copies it to `backend/booking.db`. The snapshot references the pictures in this directory and includes a completed loan and repair, a fine, and an approved restock example. The CSV and JSON files remain the source demo catalogue.

## Dataset size

| File | Records | Purpose |
|---|---:|---|
| `categories.csv` | 22 | Equipment categories |
| `equipment_types.json` | 135 | Catalogue entries, specifications and image references |
| `equipment_units.csv` | 24300 | Individual physical units |
| `laboratories.csv` | 26 | Campus laboratory locations |
| `study_programs.csv` | 20 | Study programmes |
| `users.json` | 96 | Synthetic accounts: 80 students, 12 laboratory technicians and 4 maintenance technicians |

The inventory now has **100 times as many physical units as the previous sample dataset** (24,300 instead of 243). Each of the 135 catalogue entries has 180 individual units distributed across three relevant laboratories. Unit rows include varied storage positions, conditions, purchase dates and warranty dates.

## Data quality and scope

- Equipment entries use unique model numbers and unique image filenames.
- Categories and laboratory names are consistent across the CSV and JSON files.
- Storage locations are unique per equipment model and laboratory, allowing repeat imports to identify existing units.
- Names, quantities, storage locations, purchase dates, warranties, user names and account details are synthetic. Do not treat them as real university records.
- Additional catalogue breadth is inspired by the repository's `new dataset` reference folder. Existing source notes and verification labels are retained where provided; synthetic additions are not claims about actual HSBI stock.
- Email addresses use reserved `.example` domains.
- All sample accounts use the local-demo password: `HSBIDemo!2026`.
- The first manager is created automatically by `populate.py`: Alex Morgan, `manager@demo.example`, password `ManagerPass123!` (change it after first sign-in).

## Images

Every equipment catalogue entry references a distinct filename in `pictures/equipment/`. The folder contains copies of four existing example images, renamed to the exact filenames used by the JSON records. Filenames are unique, but multiple entries share one of the small set of demonstration pictures until proper equipment photographs are added.

## Import behavior

With the FastAPI server already running, execute `uv run python populate.py` from `backend/`. It does not start another server. On an empty database it creates the default manager and imports the data without prompting; on later runs it requires the existing manager's credentials. The importer uses the normal API and remains safe to run again.

The larger inventory requires substantially more API requests than the previous sample dataset, so the first import will take longer.
