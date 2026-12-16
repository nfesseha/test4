from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_api_root():
    response = client.get("/")
    assert response.status_code == 200
    assert response.json()["docs"] == "/docs"



def test_reservation_accepts_date_only_return_date():
    from datetime import date
    from app.schemas import ReservationCreate

    request = ReservationCreate(
        unit_id=1,
        pickup_date=date(2026, 12, 10),
        planned_return_at=date(2026, 12, 20),
    )
    assert request.pickup_date == date(2026, 12, 10)
    assert request.planned_return_at == date(2026, 12, 20)


def test_reservation_and_loan_deadlines_are_date_columns():
    from sqlalchemy import Date

    from app.models import Loan, Reservation

    assert isinstance(Reservation.__table__.c.planned_return_at.type, Date)
    assert isinstance(Loan.__table__.c.due_at.type, Date)


def test_naive_reservation_datetime_is_interpreted_as_berlin_time():
    from datetime import datetime, timezone
    from zoneinfo import ZoneInfo

    from app.routers import as_utc

    result = as_utc(datetime(2026, 12, 10, 17, 0), ZoneInfo("Europe/Berlin"))

    assert result == datetime(2026, 12, 10, 16, 0, tzinfo=timezone.utc)


def test_aware_reservation_datetime_is_converted_to_utc():
    from datetime import datetime, timezone
    from zoneinfo import ZoneInfo

    from app.routers import as_utc

    berlin = ZoneInfo("Europe/Berlin")
    result = as_utc(datetime(2026, 7, 10, 17, 0, tzinfo=berlin), berlin)

    assert result == datetime(2026, 7, 10, 15, 0, tzinfo=timezone.utc)


def test_legacy_deadlines_migrate_to_berlin_calendar_dates():
    from sqlalchemy import create_engine

    from app.main import migrate_return_dates

    engine = create_engine("sqlite://")
    with engine.begin() as connection:
        connection.exec_driver_sql("CREATE TABLE reservations (reservation_id INT, planned_return_at TEXT)")
        connection.exec_driver_sql("CREATE TABLE loans (loan_id INT, due_at TEXT)")
        connection.exec_driver_sql("INSERT INTO reservations VALUES (1, '2026-12-10 23:30:00'), (2, '2026-12-11')")
        connection.exec_driver_sql("INSERT INTO loans VALUES (1, '2026-07-10T22:30:00+00:00')")
        migrate_return_dates(connection)
        migrate_return_dates(connection)
        assert connection.exec_driver_sql("SELECT planned_return_at FROM reservations ORDER BY reservation_id").scalars().all() == [
            "2026-12-11", "2026-12-11",
        ]
        assert connection.exec_driver_sql("SELECT due_at FROM loans").scalar_one() == "2026-07-11"



def test_sqlite_integrity_triggers_reject_invalid_roles():
    import pytest
    from sqlalchemy import create_engine
    from sqlalchemy.exc import IntegrityError

    from app.database import Base
    from app.main import install_integrity_triggers

    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    try:
        with engine.begin() as connection:
            install_integrity_triggers(connection)
            with pytest.raises(IntegrityError):
                connection.exec_driver_sql(
                    "INSERT INTO users "
                    "(email, password_hash, role, is_active, must_change_password, updated_at) "
                    "VALUES ('invalid@example.com', 'hash', 'administrator', 1, 1, CURRENT_TIMESTAMP)"
                )
    finally:
        engine.dispose()
