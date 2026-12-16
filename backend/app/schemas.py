from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, EmailStr, Field


class Login(BaseModel):
    email: EmailStr
    password: str


class PasswordChange(BaseModel):
    old_password: str
    new_password: str = Field(min_length=8)


class UserCreate(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8)
    role: Literal["manager", "laboratory_technician", "maintenance_technician", "student"]
    first_name: str
    last_name: str
    employee_or_matriculation_number: str | None = None
    laboratory_id: int | None = None
    study_program_id: int | None = None


class UserUpdate(BaseModel):
    email: EmailStr | None = None
    first_name: str | None = None
    last_name: str | None = None
    study_program_id: int | None = None
    laboratory_id: int | None = None


class CategoryCreate(BaseModel):
    name: str


class LaboratoryCreate(BaseModel):
    name: str
    location: str | None = None


class StudyProgramCreate(BaseModel):
    name: str
    degree_level: Literal["bachelor", "master"]


class EquipmentTypeCreate(BaseModel):
    category_id: int
    name: str
    manufacturer: str | None = None
    model_number: str
    description: str | None = None
    specs: dict[str, Any] | None = None
    default_loan_days: int = Field(default=7, ge=1, le=15)
    requires_training: bool = False


class EquipmentUnitCreate(BaseModel):
    type_id: int
    laboratory_id: int
    storage_location: str | None = None
    condition: Literal["new", "good", "worn"] = "good"
    purchase_date: datetime | None = None
    warranty_until: datetime | None = None


class EquipmentUnitUpdate(BaseModel):
    storage_location: str | None = None
    condition: Literal["new", "good", "worn"] | None = None


class ReservationCreate(BaseModel):
    unit_id: int
    student_id: int | None = None
    pickup_date: date
    planned_return_at: date


class FineCreate(BaseModel):
    loan_id: int
    type: Literal["late_return", "damage"]
    amount: float = Field(gt=0)
    reason: str | None = None


class DamageReportInput(BaseModel):
    damage_description: str = Field(min_length=3, max_length=2000)


class RepairCreate(BaseModel):
    unit_id: int
    loan_id: int | None = None
    damage_description: str = Field(min_length=3, max_length=2000)


class RestockCreate(BaseModel):
    type_id: int
    requested_quantity: int = Field(gt=0)
    note: str | None = None


class ReturnInput(BaseModel):
    return_condition: Literal["good", "damaged"]
    notes: str | None = None
