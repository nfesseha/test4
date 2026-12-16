import os
from pathlib import Path
from shutil import copyfileobj
from tempfile import NamedTemporaryFile

from sqlalchemy import URL, create_engine, event, make_url
from sqlalchemy.orm import DeclarativeBase, sessionmaker

from app.config import BACKEND_DIR


DEMO_DATABASE = BACKEND_DIR / "sample_datas" / "demo.sqlite3"


def initialize_demo_database(destination: Path, snapshot: Path = DEMO_DATABASE) -> None:
    """Install the published fixture on first run, without replacing an existing database."""
    if destination.exists() or not snapshot.is_file():
        return

    temporary = None
    try:
        with NamedTemporaryFile(dir=destination.parent, prefix=".booking-", suffix=".db", delete=False) as copy:
            temporary = Path(copy.name)
            with snapshot.open("rb") as source:
                copyfileobj(source, copy)
        try:
            # Publish only a complete copy. Another worker may already have initialized it.
            if os.name == "nt":
                temporary.rename(destination)
            else:
                os.link(temporary, destination)
        except FileExistsError:
            pass
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


DATABASE_URL = os.getenv("DATABASE_URL")
if DATABASE_URL is None:
    local_database = BACKEND_DIR / "booking.db"
    initialize_demo_database(local_database)
    DATABASE_URL = URL.create("sqlite", database=str(local_database))

sqlite = make_url(DATABASE_URL).get_backend_name() == "sqlite"
engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False} if sqlite else {})

if sqlite:
    @event.listens_for(engine, "connect")
    def enable_foreign_keys(connection, _):
        connection.execute("PRAGMA foreign_keys=ON")


SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


class Base(DeclarativeBase):
    pass


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
