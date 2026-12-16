"""Create the first demo manager when needed, then populate through the running API.

Start the backend separately, then run: uv run python populate.py
"""
import json
import os
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from app import config

API_URL = os.getenv("API_URL", "http://127.0.0.1:8000").rstrip("/")
SETUP_SECRET = os.getenv("MANAGER_SETUP_SECRET")

DEFAULT_MANAGER = {
    "email": "manager@demo.example",
    "password": "ManagerPass123!",
    "role": "manager",
    "first_name": "Alex",
    "last_name": "Morgan",
    "employee_or_matriculation_number": "MGR-2026-001",
}


def create_default_manager():
    """Create the demo manager once, through the existing API server."""
    request = Request(
        f"{API_URL}/setup/manager",
        data=json.dumps(DEFAULT_MANAGER).encode(),
        headers={
            "Content-Type": "application/json",
            "X-Setup-Secret": SETUP_SECRET or "",
        },
        method="POST",
    )
    try:
        with urlopen(request, timeout=10) as response:
            result = json.loads(response.read())
            print(f"Created the default manager: {result['email']}")
            return True
    except HTTPError as error:
        result = json.loads(error.read().decode(errors="replace"))
        if error.code == 409:
            # Another setup process may have created it after our status check.
            return False
        raise SystemExit(result.get("detail", f"Manager creation failed: {error.code}")) from error
    except URLError as error:
        raise SystemExit(f"Cannot connect to {API_URL}. Is the backend running?") from error


def main():
    try:
        with urlopen(f"{API_URL}/setup/status", timeout=3) as response:
            manager_exists = json.loads(response.read()).get("manager_exists", False)
    except OSError as error:
        raise SystemExit(
            f"Cannot connect to {API_URL}. Start the backend first with "
            "'uv run uvicorn app.main:app --reload'."
        ) from error

    # ingest.py uses API_URL when it is imported, so set it first.
    os.environ["API_URL"] = API_URL
    import ingest

    if not manager_exists:
        if create_default_manager():
            # The first import uses the known local demo account without prompting.
            ingest.main(
                manager_email=DEFAULT_MANAGER["email"],
                manager_password=DEFAULT_MANAGER["password"],
            )
        else:
            print("A manager already exists. Sign in to import the sample data.")
            ingest.main()
    else:
        print("A manager already exists. Sign in to import the sample data.")
        ingest.main()

    print("\nPopulation completed successfully.")


if __name__ == "__main__":
    main()
