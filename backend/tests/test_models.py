from app.database import Base
from app import models


def test_all_tables_are_registered():
    expected = {
        "users", "study_programs", "laboratories", "students",
        "laboratory_technicians", "maintenance_technicians", "managers",
        "equipment_categories", "equipment_types", "equipment_units",
        "reservations", "loans", "fines", "repair_tickets",
        "restock_requests", "audit_logs",
    }
    assert expected.issubset(set(Base.metadata.tables))



def test_image_fields_are_available():
    from app.models import EquipmentType, Manager

    assert "image_path" in EquipmentType.__table__.columns
    assert "photo_path" in Manager.__table__.columns
