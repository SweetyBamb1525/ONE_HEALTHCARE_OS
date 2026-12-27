import hashlib
import os
import secrets
import time
from datetime import datetime, timedelta, timezone
from typing import Annotated, Literal

from fastapi import Depends, FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from jose import JWTError, jwt
from passlib.context import CryptContext
from pydantic import BaseModel, Field
from sqlalchemy import (
    CheckConstraint,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    UniqueConstraint,
    create_engine,
    func,
    select,
    text,
)
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, relationship


DB_PASSWORD = os.environ.get("DB_PASSWORD")
DEMO_PASSWORD = os.environ.get("DEMO_PASSWORD")
JWT_SECRET = os.environ.get("JWT_SECRET")
DB_HOST = os.environ.get("DB_HOST", "127.0.0.1")
DB_PORT = int(os.environ.get("DB_PORT", "5433"))

if not DB_PASSWORD:
    raise RuntimeError("DB_PASSWORD is required")
if not DEMO_PASSWORD:
    raise RuntimeError("DEMO_PASSWORD is required")
if not JWT_SECRET:
    raise RuntimeError("JWT_SECRET is required")

engine = create_engine(
    f"postgresql+psycopg://postgres:{DB_PASSWORD}@{DB_HOST}:{DB_PORT}/ohos",
    pool_size=20,
    max_overflow=40,
    pool_pre_ping=True,
)


class Base(DeclarativeBase):
    pass


class TenantMixin:
    hospital_id: Mapped[int] = mapped_column(
        ForeignKey("hospitals.id"), index=True, nullable=False
    )


class Hospital(Base):
    __tablename__ = "hospitals"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    code: Mapped[str] = mapped_column(String(30), unique=True)
    is_active: Mapped[bool] = mapped_column(default=True)


class Branch(Base):
    __tablename__ = "branches"
    id: Mapped[int] = mapped_column(primary_key=True)
    hospital_id: Mapped[int] = mapped_column(ForeignKey("hospitals.id"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    code: Mapped[str] = mapped_column(String(30))
    __table_args__ = (UniqueConstraint("hospital_id", "code"),)


class User(TenantMixin, Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), index=True)
    email: Mapped[str] = mapped_column(String(254), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    role: Mapped[str] = mapped_column(String(50))
    active: Mapped[bool] = mapped_column(default=True)
    fails: Mapped[int] = mapped_column(default=0)
    locked_until: Mapped[datetime | None] = mapped_column(nullable=True)
    __table_args__ = (
        CheckConstraint("role IN ('super_admin','hospital_owner','administrator','branch_administrator','department_head','doctor','specialist_doctor','nurse','head_nurse','receptionist','pharmacist','laboratory_technician','radiologist','ot_technician','icu_staff','billing_executive','accountant','hr_manager','inventory_manager','ambulance_coordinator','insurance_executive','quality_manager','housekeeping_staff','patient','patient_caregiver')", "valid_role"),
    )


class Patient(TenantMixin, Base):
    __tablename__ = "patients"
    id: Mapped[int] = mapped_column(primary_key=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), index=True)
    uhid: Mapped[str] = mapped_column(String(50))
    name: Mapped[str] = mapped_column(String(100))
    phone: Mapped[str] = mapped_column(String(20))
    sex: Mapped[str | None] = mapped_column(String(20), nullable=True)
    date_of_birth: Mapped[datetime | None] = mapped_column(nullable=True)
    deleted_at: Mapped[datetime | None] = mapped_column(nullable=True)
    __table_args__ = (
        UniqueConstraint("hospital_id", "uhid"),
        Index("ix_patients_hospital_name", "hospital_id", "name"),
    )


class Bed(TenantMixin, Base):
    __tablename__ = "beds"
    id: Mapped[int] = mapped_column(primary_key=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), index=True)
    ward: Mapped[str] = mapped_column(String(50))
    label: Mapped[str] = mapped_column(String(50))
    status: Mapped[str] = mapped_column(String(20), default="available")
    patient_id: Mapped[int | None] = mapped_column(nullable=True)
    version: Mapped[int] = mapped_column(default=1)
    __table_args__ = (
        UniqueConstraint("hospital_id", "label"),
        CheckConstraint("status IN ('available','occupied','reserved','cleaning','maintenance','blocked')", "valid_bed_status"),
        ForeignKeyConstraint(["hospital_id", "patient_id"], ["patients.hospital_id", "patients.id"]),
        Index("ix_beds_hospital_status", "hospital_id", "status"),
        Index("one_occupied_patient", "patient_id", unique=True, postgresql_where=text("patient_id IS NOT NULL")),
    )


class Appointment(TenantMixin, Base):
    __tablename__ = "appointments"
    id: Mapped[int] = mapped_column(primary_key=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), index=True)
    patient_id: Mapped[int] = mapped_column(nullable=False)
    doctor_id: Mapped[int] = mapped_column(nullable=False)
    slot: Mapped[datetime] = mapped_column(nullable=False)
    status: Mapped[str] = mapped_column(String(20), default="booked")
    idempotency_key: Mapped[str | None] = mapped_column(String(100), nullable=True)
    __table_args__ = (
        CheckConstraint("status IN ('booked','cancelled','completed','missed')", "valid_appointment_status"),
        ForeignKeyConstraint(["hospital_id", "patient_id"], ["patients.hospital_id", "patients.id"]),
        ForeignKeyConstraint(["hospital_id", "doctor_id"], ["users.hospital_id", "users.id"]),
        UniqueConstraint("hospital_id", "doctor_id", "slot", "status", name="uq_hospital_doctor_slot"),
        Index("ix_appointments_hospital_slot", "hospital_id", "slot"),
    )


class AuditEvent(TenantMixin, Base):
    __tablename__ = "audit_events"
    id: Mapped[int] = mapped_column(primary_key=True)
    branch_id: Mapped[int | None] = mapped_column(ForeignKey("branches.id"), nullable=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("users.id"), nullable=True)
    action: Mapped[str] = mapped_column(String(100))
    entity_type: Mapped[str] = mapped_column(String(100))
    entity_id: Mapped[str | None] = mapped_column(String(100), nullable=True)
    details: Mapped[str | None] = mapped_column(nullable=True)
    created_at: Mapped[datetime] = mapped_column(default=lambda: datetime.now(timezone.utc), index=True)


class Department(TenantMixin, Base):
    __tablename__ = "departments"
    id: Mapped[int] = mapped_column(primary_key=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), index=True)
    name: Mapped[str] = mapped_column(String(100))
    code: Mapped[str] = mapped_column(String(30))
    __table_args__ = (UniqueConstraint("hospital_id", "code"),)


class Admission(TenantMixin, Base):
    __tablename__ = "admissions"
    id: Mapped[int] = mapped_column(primary_key=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), index=True)
    patient_id: Mapped[int] = mapped_column(nullable=False)
    bed_id: Mapped[int | None] = mapped_column(nullable=True)
    doctor_id: Mapped[int | None] = mapped_column(nullable=True)
    reason: Mapped[str] = mapped_column(String(500))
    status: Mapped[str] = mapped_column(String(20), default="admitted")
    admitted_at: Mapped[datetime] = mapped_column(default=lambda: datetime.now(timezone.utc))
    discharged_at: Mapped[datetime | None] = mapped_column(nullable=True)
    __table_args__ = (
        CheckConstraint("status IN ('admitted','transferred','discharge_pending','discharged','cancelled')", "valid_admission_status"),
        ForeignKeyConstraint(["hospital_id", "patient_id"], ["patients.hospital_id", "patients.id"]),
        ForeignKeyConstraint(["hospital_id", "bed_id"], ["beds.hospital_id", "beds.id"]),
        Index("ix_admissions_hospital_status", "hospital_id", "status"),
    )


class Vital(TenantMixin, Base):
    __tablename__ = "vitals"
    id: Mapped[int] = mapped_column(primary_key=True)
    patient_id: Mapped[int] = mapped_column(nullable=False)
    admission_id: Mapped[int | None] = mapped_column(nullable=True)
    recorded_by: Mapped[int] = mapped_column(nullable=False)
    temperature_c: Mapped[float | None] = mapped_column(nullable=True)
    pulse_bpm: Mapped[int | None] = mapped_column(nullable=True)
    systolic_mmhg: Mapped[int | None] = mapped_column(nullable=True)
    diastolic_mmhg: Mapped[int | None] = mapped_column(nullable=True)
    spo2_percent: Mapped[int | None] = mapped_column(nullable=True)
    recorded_at: Mapped[datetime] = mapped_column(default=lambda: datetime.now(timezone.utc), index=True)
    __table_args__ = (
        ForeignKeyConstraint(["hospital_id", "patient_id"], ["patients.hospital_id", "patients.id"]),
        ForeignKeyConstraint(["hospital_id", "recorded_by"], ["users.hospital_id", "users.id"]),
    )


class Prescription(TenantMixin, Base):
    __tablename__ = "prescriptions"
    id: Mapped[int] = mapped_column(primary_key=True)
    patient_id: Mapped[int] = mapped_column(nullable=False)
    doctor_id: Mapped[int] = mapped_column(nullable=False)
    admission_id: Mapped[int | None] = mapped_column(nullable=True)
    medicines: Mapped[str] = mapped_column(nullable=False)
    instructions: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="issued")
    created_at: Mapped[datetime] = mapped_column(default=lambda: datetime.now(timezone.utc))
    __table_args__ = (
        CheckConstraint("status IN ('draft','issued','dispensed','cancelled')", "valid_prescription_status"),
        ForeignKeyConstraint(["hospital_id", "patient_id"], ["patients.hospital_id", "patients.id"]),
        ForeignKeyConstraint(["hospital_id", "doctor_id"], ["users.hospital_id", "users.id"]),
    )


class LabOrder(TenantMixin, Base):
    __tablename__ = "lab_orders"
    id: Mapped[int] = mapped_column(primary_key=True)
    patient_id: Mapped[int] = mapped_column(nullable=False)
    ordered_by: Mapped[int] = mapped_column(nullable=False)
    test_name: Mapped[str] = mapped_column(String(200))
    status: Mapped[str] = mapped_column(String(20), default="ordered")
    result: Mapped[str | None] = mapped_column(nullable=True)
    verified_by: Mapped[int | None] = mapped_column(nullable=True)
    verified_at: Mapped[datetime | None] = mapped_column(nullable=True)
    created_at: Mapped[datetime] = mapped_column(default=lambda: datetime.now(timezone.utc))
    __table_args__ = (
        CheckConstraint("status IN ('ordered','collected','processing','resulted','verified','rejected','cancelled')", "valid_lab_status"),
        ForeignKeyConstraint(["hospital_id", "patient_id"], ["patients.hospital_id", "patients.id"]),
        ForeignKeyConstraint(["hospital_id", "ordered_by"], ["users.hospital_id", "users.id"]),
    )


class InventoryItem(TenantMixin, Base):
    __tablename__ = "inventory_items"
    id: Mapped[int] = mapped_column(primary_key=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), index=True)
    name: Mapped[str] = mapped_column(String(200))
    sku: Mapped[str] = mapped_column(String(100))
    category: Mapped[str] = mapped_column(String(100))
    quantity: Mapped[int] = mapped_column(default=0)
    reorder_level: Mapped[int] = mapped_column(default=0)
    unit_price_paise: Mapped[int] = mapped_column(default=0)
    __table_args__ = (UniqueConstraint("hospital_id", "sku"), CheckConstraint("quantity >= 0", "nonnegative_inventory"))


class StockMovement(TenantMixin, Base):
    __tablename__ = "stock_movements"
    id: Mapped[int] = mapped_column(primary_key=True)
    item_id: Mapped[int] = mapped_column(nullable=False)
    user_id: Mapped[int] = mapped_column(nullable=False)
    change: Mapped[int] = mapped_column(nullable=False)
    reason: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(default=lambda: datetime.now(timezone.utc), index=True)
    __table_args__ = (
        ForeignKeyConstraint(["hospital_id", "item_id"], ["inventory_items.hospital_id", "inventory_items.id"]),
    )


class Invoice(TenantMixin, Base):
    __tablename__ = "invoices"
    id: Mapped[int] = mapped_column(primary_key=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), index=True)
    patient_id: Mapped[int] = mapped_column(nullable=False)
    invoice_number: Mapped[str] = mapped_column(String(50))
    amount_paise: Mapped[int] = mapped_column(nullable=False)
    paid_paise: Mapped[int] = mapped_column(default=0)
    status: Mapped[str] = mapped_column(String(20), default="issued")
    idempotency_key: Mapped[str | None] = mapped_column(String(100), nullable=True)
    created_at: Mapped[datetime] = mapped_column(default=lambda: datetime.now(timezone.utc), index=True)
    __table_args__ = (
        UniqueConstraint("hospital_id", "invoice_number"),
        UniqueConstraint("hospital_id", "idempotency_key"),
        CheckConstraint("amount_paise >= 0 AND paid_paise >= 0 AND paid_paise <= amount_paise", "valid_invoice_amount"),
        ForeignKeyConstraint(["hospital_id", "patient_id"], ["patients.hospital_id", "patients.id"]),
    )


class Task(TenantMixin, Base):
    __tablename__ = "tasks"
    id: Mapped[int] = mapped_column(primary_key=True)
    branch_id: Mapped[int] = mapped_column(ForeignKey("branches.id"), index=True)
    title: Mapped[str] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    assignee_id: Mapped[int | None] = mapped_column(nullable=True)
    priority: Mapped[str] = mapped_column(String(20), default="normal")
    status: Mapped[str] = mapped_column(String(20), default="open")
    due_at: Mapped[datetime | None] = mapped_column(nullable=True)
    created_at: Mapped[datetime] = mapped_column(default=lambda: datetime.now(timezone.utc))
    __table_args__ = (
        CheckConstraint("priority IN ('low','normal','high','critical')", "valid_task_priority"),
        CheckConstraint("status IN ('open','in_progress','blocked','done','cancelled')", "valid_task_status"),
    )


class Notification(TenantMixin, Base):
    __tablename__ = "notifications"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int] = mapped_column(nullable=False)
    title: Mapped[str] = mapped_column(String(200))
    message: Mapped[str] = mapped_column(String(1000))
    channel: Mapped[str] = mapped_column(String(20), default="in_app")
    status: Mapped[str] = mapped_column(String(20), default="pending")
    created_at: Mapped[datetime] = mapped_column(default=lambda: datetime.now(timezone.utc), index=True)
    __table_args__ = (
        CheckConstraint("channel IN ('in_app','email','sms','push','whatsapp')", "valid_notification_channel"),
        CheckConstraint("status IN ('pending','sent','failed','read')", "valid_notification_status"),
    )


class PatientConsent(TenantMixin, Base):
    __tablename__ = "patient_consents"
    id: Mapped[int] = mapped_column(primary_key=True)
    patient_id: Mapped[int] = mapped_column(nullable=False)
    purpose: Mapped[str] = mapped_column(String(200))
    destination_hospital_id: Mapped[int] = mapped_column(nullable=False)
    granted_at: Mapped[datetime] = mapped_column(default=lambda: datetime.now(timezone.utc))
    expires_at: Mapped[datetime | None] = mapped_column(nullable=True)
    revoked_at: Mapped[datetime | None] = mapped_column(nullable=True)
    __table_args__ = (
        ForeignKeyConstraint(["hospital_id", "patient_id"], ["patients.hospital_id", "patients.id"]),
        ForeignKeyConstraint(["destination_hospital_id"], ["hospitals.id"]),
    )


password_context = CryptContext(schemes=["bcrypt"], deprecated="auto")


def utcnow():
    return datetime.now(timezone.utc)


def create_access_token(subject: str, hospital_id: int, role: str, branch_id: int):
    now = utcnow()
    payload = {
        "sub": subject,
        "hid": hospital_id,
        "bid": branch_id,
        "role": role,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(hours=8)).timestamp()),
    }
    return jwt.encode(payload, JWT_SECRET, algorithm="HS256")


def set_tenant(db: Session, hospital_id: int):
    db.execute(text("SELECT set_config('app.hospital_id', :hospital_id, true)"),
               {"hospital_id": str(hospital_id)})


def db():
    with Session(engine) as session:
        yield session


def current_user(authorization: Annotated[str | None, Header()] = None,
                 s: Session = Depends(db)):
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(401, "not signed in")
    try:
        payload = jwt.decode(authorization.removeprefix("Bearer "), JWT_SECRET, algorithms=["HS256"])
        user_id = int(payload["sub"])
        set_tenant(s, int(payload["hid"]))
    except (JWTError, KeyError, ValueError):
        raise HTTPException(401, "not signed in")
    user = s.get(User, user_id)
    if not user or not user.active or user.hospital_id != payload["hid"]:
        raise HTTPException(401, "not signed in")
    return user


def require_role(*roles: str):
    def check(u: User = Depends(current_user)):
        if u.role not in roles:
            raise HTTPException(403, "not allowed")
        return u
    return check


def audit(s: Session, u: User | None, action: str, entity_type: str, entity_id: str | None = None, details: str | None = None):
    s.add(AuditEvent(
        hospital_id=u.hospital_id if u else 0,
        branch_id=u.branch_id if u else None,
        user_id=u.id if u else None,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        details=details,
    ))


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=8, max_length=100)


class PatientCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    phone: str = Field(min_length=3, max_length=20)
    sex: Literal["male", "female", "other", "unknown"] | None = None
    date_of_birth: datetime | None = None


class AppointmentCreate(BaseModel):
    patient_id: int
    doctor_id: int
    slot: datetime
    idempotency_key: str | None = Field(default=None, max_length=100)


class BedUpdate(BaseModel):
    patient_id: int | None = None
    status: Literal["available", "occupied", "reserved", "cleaning", "maintenance", "blocked"] | None = None


class AdmissionCreate(BaseModel):
    patient_id: int
    bed_id: int | None = None
    doctor_id: int | None = None
    reason: str = Field(min_length=1, max_length=500)


class VitalCreate(BaseModel):
    patient_id: int
    admission_id: int | None = None
    temperature_c: float | None = Field(default=None, ge=25, le=45)
    pulse_bpm: int | None = Field(default=None, ge=20, le=300)
    systolic_mmhg: int | None = Field(default=None, ge=50, le=300)
    diastolic_mmhg: int | None = Field(default=None, ge=30, le=200)
    spo2_percent: int | None = Field(default=None, ge=50, le=100)


class PrescriptionCreate(BaseModel):
    patient_id: int
    admission_id: int | None = None
    medicines: str = Field(min_length=1, max_length=10000)
    instructions: str | None = Field(default=None, max_length=1000)


class LabOrderCreate(BaseModel):
    patient_id: int
    test_name: str = Field(min_length=1, max_length=200)


class LabVerification(BaseModel):
    result: str = Field(min_length=1, max_length=10000)
    status: Literal["resulted", "verified", "rejected"]


class InventoryCreate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    sku: str = Field(min_length=1, max_length=100)
    category: str = Field(min_length=1, max_length=100)
    quantity: int = Field(default=0, ge=0)
    reorder_level: int = Field(default=0, ge=0)
    unit_price_paise: int = Field(default=0, ge=0)


class StockChange(BaseModel):
    item_id: int
    change: int
    reason: str = Field(min_length=1, max_length=200)


class InvoiceCreate(BaseModel):
    patient_id: int
    invoice_number: str = Field(min_length=1, max_length=50)
    amount_paise: int = Field(ge=0)
    idempotency_key: str | None = Field(default=None, max_length=100)


class TaskCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str | None = Field(default=None, max_length=1000)
    assignee_id: int | None = None
    priority: Literal["low", "normal", "high", "critical"] = "normal"
    due_at: datetime | None = None


class TaskUpdate(BaseModel):
    status: Literal["open", "in_progress", "blocked", "done", "cancelled"]


class ConsentCreate(BaseModel):
    patient_id: int
    purpose: str = Field(min_length=1, max_length=200)
    destination_hospital_id: int
    expires_at: datetime | None = None


app = FastAPI(
    title="ONE HEALTHCARE OS",
    version="0.2.0",
    docs_url="/docs",
)
app.add_middleware(
    CORSMiddleware,
    allow_origin_regex=r"http://(localhost|127\.0\.0\.1):\d+",
    allow_methods=["*"],
    allow_headers=["*"],
)


def apply_rls():
    Base.metadata.create_all(engine)
    rls_sql = """
    ALTER TABLE users ENABLE ROW LEVEL SECURITY;
    ALTER TABLE patients ENABLE ROW LEVEL SECURITY;
    ALTER TABLE beds ENABLE ROW LEVEL SECURITY;
    ALTER TABLE appointments ENABLE ROW LEVEL SECURITY;
    ALTER TABLE audit_events ENABLE ROW LEVEL SECURITY;
    ALTER TABLE departments ENABLE ROW LEVEL SECURITY;
    ALTER TABLE admissions ENABLE ROW LEVEL SECURITY;
    ALTER TABLE vitals ENABLE ROW LEVEL SECURITY;
    ALTER TABLE prescriptions ENABLE ROW LEVEL SECURITY;
    ALTER TABLE lab_orders ENABLE ROW LEVEL SECURITY;
    ALTER TABLE inventory_items ENABLE ROW LEVEL SECURITY;
    ALTER TABLE stock_movements ENABLE ROW LEVEL SECURITY;
    ALTER TABLE invoices ENABLE ROW LEVEL SECURITY;
    ALTER TABLE tasks ENABLE ROW LEVEL SECURITY;
    ALTER TABLE notifications ENABLE ROW LEVEL SECURITY;
    ALTER TABLE patient_consents ENABLE ROW LEVEL SECURITY;
    DROP POLICY IF EXISTS tenant_users ON users;
    DROP POLICY IF EXISTS tenant_patients ON patients;
    DROP POLICY IF EXISTS tenant_beds ON beds;
    DROP POLICY IF EXISTS tenant_appointments ON appointments;
    DROP POLICY IF EXISTS tenant_audit ON audit_events;
    DROP POLICY IF EXISTS tenant_departments ON departments;
    DROP POLICY IF EXISTS tenant_admissions ON admissions;
    DROP POLICY IF EXISTS tenant_vitals ON vitals;
    DROP POLICY IF EXISTS tenant_prescriptions ON prescriptions;
    DROP POLICY IF EXISTS tenant_lab_orders ON lab_orders;
    DROP POLICY IF EXISTS tenant_inventory ON inventory_items;
    DROP POLICY IF EXISTS tenant_stock_movements ON stock_movements;
    DROP POLICY IF EXISTS tenant_invoices ON invoices;
    DROP POLICY IF EXISTS tenant_tasks ON tasks;
    DROP POLICY IF EXISTS tenant_notifications ON notifications;
    DROP POLICY IF EXISTS tenant_consents ON patient_consents;
    CREATE POLICY tenant_users ON users
      USING (hospital_id = NULLIF(current_setting('app.hospital_id', true), '')::integer)
      WITH CHECK (hospital_id = NULLIF(current_setting('app.hospital_id', true), '')::integer);
    CREATE POLICY tenant_patients ON patients
      USING (hospital_id = NULLIF(current_setting('app.hospital_id', true), '')::integer)
      WITH CHECK (hospital_id = NULLIF(current_setting('app.hospital_id', true), '')::integer);
    CREATE POLICY tenant_beds ON beds
      USING (hospital_id = NULLIF(current_setting('app.hospital_id', true), '')::integer)
      WITH CHECK (hospital_id = NULLIF(current_setting('app.hospital_id', true), '')::integer);
    CREATE POLICY tenant_appointments ON appointments
      USING (hospital_id = NULLIF(current_setting('app.hospital_id', true), '')::integer)
      WITH CHECK (hospital_id = NULLIF(current_setting('app.hospital_id', true), '')::integer);
    CREATE POLICY tenant_audit ON audit_events
      USING (hospital_id = NULLIF(current_setting('app.hospital_id', true), '')::integer)
      WITH CHECK (hospital_id = NULLIF(current_setting('app.hospital_id', true), '')::integer);
    CREATE POLICY tenant_departments ON departments
      USING (hospital_id = NULLIF(current_setting('app.hospital_id', true), '')::integer)
      WITH CHECK (hospital_id = NULLIF(current_setting('app.hospital_id', true), '')::integer);
    CREATE POLICY tenant_admissions ON admissions
      USING (hospital_id = NULLIF(current_setting('app.hospital_id', true), '')::integer)
      WITH CHECK (hospital_id = NULLIF(current_setting('app.hospital_id', true), '')::integer);
    CREATE POLICY tenant_vitals ON vitals
      USING (hospital_id = NULLIF(current_setting('app.hospital_id', true), '')::integer)
      WITH CHECK (hospital_id = NULLIF(current_setting('app.hospital_id', true), '')::integer);
    CREATE POLICY tenant_prescriptions ON prescriptions
      USING (hospital_id = NULLIF(current_setting('app.hospital_id', true), '')::integer)
      WITH CHECK (hospital_id = NULLIF(current_setting('app.hospital_id', true), '')::integer);
    CREATE POLICY tenant_lab_orders ON lab_orders
      USING (hospital_id = NULLIF(current_setting('app.hospital_id', true), '')::integer)
      WITH CHECK (hospital_id = NULLIF(current_setting('app.hospital_id', true), '')::integer);
    CREATE POLICY tenant_inventory ON inventory_items
      USING (hospital_id = NULLIF(current_setting('app.hospital_id', true), '')::integer)
      WITH CHECK (hospital_id = NULLIF(current_setting('app.hospital_id', true), '')::integer);
    CREATE POLICY tenant_stock_movements ON stock_movements
      USING (hospital_id = NULLIF(current_setting('app.hospital_id', true), '')::integer)
      WITH CHECK (hospital_id = NULLIF(current_setting('app.hospital_id', true), '')::integer);
    CREATE POLICY tenant_invoices ON invoices
      USING (hospital_id = NULLIF(current_setting('app.hospital_id', true), '')::integer)
      WITH CHECK (hospital_id = NULLIF(current_setting('app.hospital_id', true), '')::integer);
    CREATE POLICY tenant_tasks ON tasks
      USING (hospital_id = NULLIF(current_setting('app.hospital_id', true), '')::integer)
      WITH CHECK (hospital_id = NULLIF(current_setting('app.hospital_id', true), '')::integer);
    CREATE POLICY tenant_notifications ON notifications
      USING (hospital_id = NULLIF(current_setting('app.hospital_id', true), '')::integer)
      WITH CHECK (hospital_id = NULLIF(current_setting('app.hospital_id', true), '')::integer);
    CREATE POLICY tenant_consents ON patient_consents
      USING (hospital_id = NULLIF(current_setting('app.hospital_id', true), '')::integer)
      WITH CHECK (hospital_id = NULLIF(current_setting('app.hospital_id', true), '')::integer);
    """
    with engine.begin() as conn:
        conn.execute(text(rls_sql))


def seed():
    with Session(engine) as s:
        if s.scalar(select(Hospital).limit(1)):
            return
        hospitals = [
            Hospital(name="Demo Hospital A", code="HOSP-A"),
            Hospital(name="Demo Hospital B", code="HOSP-B"),
        ]
        s.add_all(hospitals)
        s.flush()
        for hospital in hospitals:
            branches = [Branch(hospital_id=hospital.id, name="Main Campus", code="MAIN")]
            s.add_all(branches)
            s.flush()
            branch = branches[0]
            tag = "a" if hospital.code == "HOSP-A" else "b"
            for role in (
                "administrator",
                "hospital_owner",
                "branch_administrator",
                "receptionist",
                "doctor",
                "specialist_doctor",
                "nurse",
                "head_nurse",
                "pharmacist",
                "laboratory_technician",
                "radiologist",
                "billing_executive",
                "accountant",
                "hr_manager",
                "inventory_manager",
                "quality_manager",
            ):
                s.add(User(
                    hospital_id=hospital.id,
                    branch_id=branch.id,
                    email=f"{role}@{tag}.demo",
                    password_hash=password_context.hash(DEMO_PASSWORD),
                    role=role,
                ))
            s.add_all([
                Bed(hospital_id=hospital.id, branch_id=branch.id, ward="W1", label=f"W1-{n}")
                for n in range(1, 4)
            ])
        s.commit()


@app.on_event("startup")
def startup():
    Base.metadata.create_all(engine)
    seed()
    apply_rls()


@app.post("/login")
def login(body: LoginRequest, s: Session = Depends(db)):
    user = s.scalar(select(User).where(User.email == body.email))
    if not user or not user.active:
        raise HTTPException(401, "login failed")
    set_tenant(s, user.hospital_id)
    if user.locked_until and user.locked_until > utcnow():
        raise HTTPException(401, "login failed")
    if not password_context.verify(body.password, user.password_hash):
        user.fails += 1
        if user.fails >= 5:
            user.fails = 0
            user.locked_until = utcnow() + timedelta(minutes=15)
        s.commit()
        raise HTTPException(401, "login failed")
    user.fails = 0
    user.locked_until = None
    s.commit()
    return {
        "token": create_access_token(str(user.id), user.hospital_id, user.role, user.branch_id),
        "role": user.role,
    }


@app.get("/patients")
def list_patients(q: str = "", u: User = Depends(require_role("administrator", "receptionist", "doctor", "nurse")), s: Session = Depends(db)):
    st = select(Patient).where(Patient.hospital_id == u.hospital_id, Patient.deleted_at.is_(None), Patient.name.ilike(f"%{q}%"))
    rows = s.scalars(st.order_by(Patient.id.desc()).limit(100))
    return [{"id": p.id, "uhid": p.uhid, "name": p.name, "phone": p.phone} for p in rows]


@app.post("/patients")
def create_patient(body: PatientCreate, u: User = Depends(require_role("receptionist", "administrator")), s: Session = Depends(db)):
    set_tenant(s, u.hospital_id)
    uhid = f"UH-{u.hospital_id}-{secrets.token_hex(6).upper()}"
    patient = Patient(hospital_id=u.hospital_id, branch_id=u.branch_id, uhid=uhid, **body.model_dump())
    s.add(patient)
    try:
        s.flush()
    except IntegrityError:
        s.rollback()
        raise HTTPException(409, "patient could not be created")
    audit(s, u, "patient.create", "patient", str(patient.id), f"UHID={uhid}")
    s.commit()
    return {"id": patient.id, "uhid": uhid}


@app.get("/beds")
def list_beds(u: User = Depends(require_role("administrator", "receptionist", "nurse")), s: Session = Depends(db)):
    set_tenant(s, u.hospital_id)
    rows = s.scalars(select(Bed).where(Bed.hospital_id == u.hospital_id).order_by(Bed.label))
    return [{"id": b.id, "ward": b.ward, "label": b.label, "status": b.status, "patient_id": b.patient_id} for b in rows]


@app.post("/beds/{bed_id}")
def update_bed(bed_id: int, body: BedUpdate, u: User = Depends(require_role("receptionist", "administrator")), s: Session = Depends(db)):
    set_tenant(s, u.hospital_id)
    bed = s.execute(select(Bed).where(Bed.id == bed_id, Bed.hospital_id == u.hospital_id).with_for_update()).scalar_one_or_none()
    if not bed:
        raise HTTPException(404, "bed not found")
    if body.status:
        bed.status = body.status
    if body.patient_id is not None:
        patient = s.execute(select(Patient).where(Patient.id == body.patient_id, Patient.hospital_id == u.hospital_id)).scalar_one_or_none()
        if not patient:
            raise HTTPException(404, "patient not found")
        if bed.status != "available" and bed.status != "reserved":
            raise HTTPException(409, "bed unavailable")
        bed.patient_id = body.patient_id
        bed.status = "occupied"
    elif "patient_id" in body.model_fields_set:
        bed.patient_id = None
        if bed.status == "occupied":
            bed.status = "available"
    bed.version += 1
    audit(s, u, "bed.update", "bed", str(bed.id), f"status={bed.status}")
    try:
        s.commit()
    except IntegrityError:
        s.rollback()
        raise HTTPException(409, "bed allocation conflicts")
    return {"id": bed.id, "status": bed.status, "patient_id": bed.patient_id}


@app.get("/doctors")
def doctors(u: User = Depends(require_role("administrator", "receptionist")), s: Session = Depends(db)):
    set_tenant(s, u.hospital_id)
    rows = s.scalars(select(User).where(User.hospital_id == u.hospital_id, User.role.in_(["doctor", "specialist_doctor"]), User.active.is_(True)))
    return [{"id": d.id, "email": d.email} for d in rows]


@app.get("/appointments")
def appointments(u: User = Depends(require_role("administrator", "receptionist", "doctor")), s: Session = Depends(db)):
    set_tenant(s, u.hospital_id)
    st = select(Appointment).where(Appointment.hospital_id == u.hospital_id)
    if u.role in ("doctor", "specialist_doctor"):
        st = st.where(Appointment.doctor_id == u.id)
    rows = s.scalars(st.order_by(Appointment.slot.desc()).limit(100))
    return [{"id": a.id, "patient_id": a.patient_id, "doctor_id": a.doctor_id, "slot": a.slot.isoformat(), "status": a.status} for a in rows]


@app.post("/appointments")
def book_appointment(body: AppointmentCreate, u: User = Depends(require_role("receptionist", "administrator")), s: Session = Depends(db)):
    set_tenant(s, u.hospital_id)
    if body.slot.tzinfo is not None:
        raise HTTPException(422, "slot must use local time")
    if body.slot.minute % 15 or body.slot.second or body.slot.microsecond:
        raise HTTPException(422, "use 15-minute slots")
    if body.idempotency_key:
        existing = s.scalar(select(Appointment).where(Appointment.hospital_id == u.hospital_id, Appointment.idempotency_key == body.idempotency_key))
        if existing:
            return {"id": existing.id, "status": existing.status}
    patient = s.scalar(select(Patient).where(Patient.id == body.patient_id, Patient.hospital_id == u.hospital_id))
    doctor = s.scalar(select(User).where(User.id == body.doctor_id, User.hospital_id == u.hospital_id, User.role.in_(["doctor", "specialist_doctor"]), User.active.is_(True)))
    if not patient or not doctor:
        raise HTTPException(404, "patient or doctor not found")
    appointment = Appointment(hospital_id=u.hospital_id, branch_id=u.branch_id, patient_id=body.patient_id,
                              doctor_id=body.doctor_id, slot=body.slot, idempotency_key=body.idempotency_key)
    s.add(appointment)
    try:
        s.flush()
        audit(s, u, "appointment.create", "appointment", str(appointment.id))
        s.commit()
    except IntegrityError:
        s.rollback()
        raise HTTPException(409, "slot already booked")
    return {"id": appointment.id}


@app.post("/appointments/{appointment_id}/cancel")
def cancel_appointment(appointment_id: int, u: User = Depends(require_role("receptionist", "administrator")), s: Session = Depends(db)):
    set_tenant(s, u.hospital_id)
    appointment = s.scalar(select(Appointment).where(Appointment.id == appointment_id, Appointment.hospital_id == u.hospital_id).with_for_update())
    if not appointment:
        raise HTTPException(404, "appointment not found")
    appointment.status = "cancelled"
    audit(s, u, "appointment.cancel", "appointment", str(appointment.id))
    s.commit()
    return {"ok": True}


@app.get("/dashboard")
def dashboard(u: User = Depends(current_user), s: Session = Depends(db)):
    set_tenant(s, u.hospital_id)
    return {
        "patients": s.scalar(select(func.count()).select_from(Patient).where(Patient.hospital_id == u.hospital_id, Patient.deleted_at.is_(None))),
        "admissions": s.scalar(select(func.count()).select_from(Admission).where(Admission.hospital_id == u.hospital_id, Admission.status == "admitted")),
        "beds_available": s.scalar(select(func.count()).select_from(Bed).where(Bed.hospital_id == u.hospital_id, Bed.status == "available")),
        "beds_occupied": s.scalar(select(func.count()).select_from(Bed).where(Bed.hospital_id == u.hospital_id, Bed.status == "occupied")),
        "open_tasks": s.scalar(select(func.count()).select_from(Task).where(Task.hospital_id == u.hospital_id, Task.status.in_(["open", "in_progress", "blocked"]))),
        "issued_invoices": s.scalar(select(func.count()).select_from(Invoice).where(Invoice.hospital_id == u.hospital_id, Invoice.status == "issued")),
    }


@app.post("/admissions")
def admit_patient(body: AdmissionCreate, u: User = Depends(require_role("administrator", "receptionist", "nurse")), s: Session = Depends(db)):
    set_tenant(s, u.hospital_id)
    if not s.scalar(select(Patient).where(Patient.id == body.patient_id, Patient.hospital_id == u.hospital_id)):
        raise HTTPException(404, "patient not found")
    if body.bed_id:
        bed = s.scalar(select(Bed).where(Bed.id == body.bed_id, Bed.hospital_id == u.hospital_id).with_for_update())
        if not bed or bed.status != "available":
            raise HTTPException(409, "bed unavailable")
        bed.status = "occupied"
        bed.patient_id = body.patient_id
    admission = Admission(hospital_id=u.hospital_id, branch_id=u.branch_id, **body.model_dump())
    s.add(admission)
    try:
        s.flush()
        audit(s, u, "admission.create", "admission", str(admission.id))
        s.commit()
    except IntegrityError:
        s.rollback()
        raise HTTPException(409, "admission could not be created")
    return {"id": admission.id}


@app.get("/admissions")
def list_admissions(u: User = Depends(require_role("administrator", "receptionist", "nurse", "doctor")), s: Session = Depends(db)):
    set_tenant(s, u.hospital_id)
    rows = s.scalars(select(Admission).where(Admission.hospital_id == u.hospital_id).order_by(Admission.admitted_at.desc()).limit(100))
    return [{"id": a.id, "patient_id": a.patient_id, "bed_id": a.bed_id, "reason": a.reason, "status": a.status, "admitted_at": a.admitted_at.isoformat()} for a in rows]


@app.post("/vitals")
def record_vitals(body: VitalCreate, u: User = Depends(require_role("nurse", "head_nurse", "doctor", "icu_staff")), s: Session = Depends(db)):
    set_tenant(s, u.hospital_id)
    patient = s.scalar(select(Patient).where(Patient.id == body.patient_id, Patient.hospital_id == u.hospital_id))
    if not patient:
        raise HTTPException(404, "patient not found")
    vital = Vital(hospital_id=u.hospital_id, recorded_by=u.id, **body.model_dump())
    s.add(vital)
    audit(s, u, "vitals.create", "vital")
    s.commit()
    return {"id": vital.id}


@app.get("/vitals")
def list_vitals(patient_id: int, u: User = Depends(require_role("administrator", "doctor", "nurse", "head_nurse", "icu_staff")), s: Session = Depends(db)):
    set_tenant(s, u.hospital_id)
    rows = s.scalars(select(Vital).where(Vital.hospital_id == u.hospital_id, Vital.patient_id == patient_id).order_by(Vital.recorded_at.desc()).limit(100))
    return [{"id": v.id, "temperature_c": v.temperature_c, "pulse_bpm": v.pulse_bpm, "systolic_mmhg": v.systolic_mmhg, "diastolic_mmhg": v.diastolic_mmhg, "spo2_percent": v.spo2_percent, "recorded_at": v.recorded_at.isoformat()} for v in rows]


@app.post("/prescriptions")
def create_prescription(body: PrescriptionCreate, u: User = Depends(require_role("doctor", "specialist_doctor")), s: Session = Depends(db)):
    set_tenant(s, u.hospital_id)
    patient = s.scalar(select(Patient).where(Patient.id == body.patient_id, Patient.hospital_id == u.hospital_id))
    if not patient:
        raise HTTPException(404, "patient not found")
    prescription = Prescription(hospital_id=u.hospital_id, doctor_id=u.id, **body.model_dump())
    s.add(prescription)
    s.flush()
    audit(s, u, "prescription.create", "prescription", str(prescription.id))
    s.commit()
    return {"id": prescription.id}


@app.get("/prescriptions")
def list_prescriptions(patient_id: int | None = None, u: User = Depends(require_role("administrator", "doctor", "specialist_doctor", "pharmacist", "nurse")), s: Session = Depends(db)):
    set_tenant(s, u.hospital_id)
    st = select(Prescription).where(Prescription.hospital_id == u.hospital_id)
    if patient_id is not None:
        st = st.where(Prescription.patient_id == patient_id)
    if u.role in ("doctor", "specialist_doctor"):
        st = st.where(Prescription.doctor_id == u.id)
    rows = s.scalars(st.order_by(Prescription.created_at.desc()).limit(100))
    return [{"id": p.id, "patient_id": p.patient_id, "doctor_id": p.doctor_id, "medicines": p.medicines, "instructions": p.instructions, "status": p.status} for p in rows]


@app.post("/prescriptions/{prescription_id}/dispense")
def dispense_prescription(prescription_id: int, u: User = Depends(require_role("pharmacist")), s: Session = Depends(db)):
    set_tenant(s, u.hospital_id)
    prescription = s.scalar(select(Prescription).where(Prescription.id == prescription_id, Prescription.hospital_id == u.hospital_id).with_for_update())
    if not prescription or prescription.status != "issued":
        raise HTTPException(409, "prescription not available for dispensing")
    prescription.status = "dispensed"
    audit(s, u, "prescription.dispense", "prescription", str(prescription.id))
    s.commit()
    return {"ok": True}


@app.post("/lab-orders")
def create_lab_order(body: LabOrderCreate, u: User = Depends(require_role("doctor", "specialist_doctor", "nurse")), s: Session = Depends(db)):
    set_tenant(s, u.hospital_id)
    if not s.scalar(select(Patient).where(Patient.id == body.patient_id, Patient.hospital_id == u.hospital_id)):
        raise HTTPException(404, "patient not found")
    order = LabOrder(hospital_id=u.hospital_id, ordered_by=u.id, **body.model_dump())
    s.add(order)
    s.flush()
    audit(s, u, "lab_order.create", "lab_order", str(order.id))
    s.commit()
    return {"id": order.id}


@app.get("/lab-orders")
def list_lab_orders(u: User = Depends(require_role("administrator", "doctor", "specialist_doctor", "laboratory_technician", "nurse")), s: Session = Depends(db)):
    set_tenant(s, u.hospital_id)
    rows = s.scalars(select(LabOrder).where(LabOrder.hospital_id == u.hospital_id).order_by(LabOrder.created_at.desc()).limit(100))
    return [{"id": o.id, "patient_id": o.patient_id, "test_name": o.test_name, "status": o.status, "result": o.result, "verified_at": o.verified_at.isoformat() if o.verified_at else None} for o in rows]


@app.post("/lab-orders/{order_id}/verify")
def verify_lab_order(order_id: int, body: LabVerification, u: User = Depends(require_role("laboratory_technician", "administrator")), s: Session = Depends(db)):
    set_tenant(s, u.hospital_id)
    order = s.scalar(select(LabOrder).where(LabOrder.id == order_id, LabOrder.hospital_id == u.hospital_id).with_for_update())
    if not order:
        raise HTTPException(404, "lab order not found")
    order.result = body.result
    order.status = body.status
    if body.status == "verified":
        order.verified_by = u.id
        order.verified_at = utcnow()
    audit(s, u, "lab_order.verify", "lab_order", str(order.id), f"status={body.status}")
    s.commit()
    return {"ok": True}


@app.post("/inventory")
def create_inventory(body: InventoryCreate, u: User = Depends(require_role("inventory_manager", "administrator", "pharmacist")), s: Session = Depends(db)):
    set_tenant(s, u.hospital_id)
    item = InventoryItem(hospital_id=u.hospital_id, branch_id=u.branch_id, **body.model_dump())
    s.add(item)
    try:
        s.flush()
        audit(s, u, "inventory.create", "inventory_item", str(item.id))
        s.commit()
    except IntegrityError:
        s.rollback()
        raise HTTPException(409, "SKU already exists")
    return {"id": item.id}


@app.get("/inventory")
def list_inventory(u: User = Depends(require_role("inventory_manager", "administrator", "pharmacist")), s: Session = Depends(db)):
    set_tenant(s, u.hospital_id)
    rows = s.scalars(select(InventoryItem).where(InventoryItem.hospital_id == u.hospital_id).order_by(InventoryItem.name))
    return [{"id": i.id, "name": i.name, "sku": i.sku, "category": i.category, "quantity": i.quantity, "reorder_level": i.reorder_level, "unit_price_paise": i.unit_price_paise} for i in rows]


@app.post("/inventory/movement")
def move_stock(body: StockChange, u: User = Depends(require_role("inventory_manager", "administrator", "pharmacist")), s: Session = Depends(db)):
    set_tenant(s, u.hospital_id)
    item = s.scalar(select(InventoryItem).where(InventoryItem.id == body.item_id, InventoryItem.hospital_id == u.hospital_id).with_for_update())
    if not item:
        raise HTTPException(404, "inventory item not found")
    if item.quantity + body.change < 0:
        raise HTTPException(409, "insufficient stock")
    item.quantity += body.change
    movement = StockMovement(hospital_id=u.hospital_id, item_id=item.id, user_id=u.id, change=body.change, reason=body.reason)
    s.add(movement)
    audit(s, u, "inventory.movement", "inventory_item", str(item.id), f"change={body.change}")
    s.commit()
    return {"quantity": item.quantity}


@app.post("/invoices")
def create_invoice(body: InvoiceCreate, u: User = Depends(require_role("billing_executive", "administrator", "accountant")), s: Session = Depends(db)):
    set_tenant(s, u.hospital_id)
    if not s.scalar(select(Patient).where(Patient.id == body.patient_id, Patient.hospital_id == u.hospital_id)):
        raise HTTPException(404, "patient not found")
    if body.idempotency_key:
        existing = s.scalar(select(Invoice).where(Invoice.hospital_id == u.hospital_id, Invoice.idempotency_key == body.idempotency_key))
        if existing:
            return {"id": existing.id, "invoice_number": existing.invoice_number}
    invoice = Invoice(hospital_id=u.hospital_id, branch_id=u.branch_id, **body.model_dump())
    s.add(invoice)
    try:
        s.flush()
        audit(s, u, "invoice.create", "invoice", str(invoice.id))
        s.commit()
    except IntegrityError:
        s.rollback()
        raise HTTPException(409, "invoice number or idempotency key already used")
    return {"id": invoice.id, "invoice_number": invoice.invoice_number}


@app.get("/invoices")
def list_invoices(u: User = Depends(require_role("billing_executive", "administrator", "accountant")), s: Session = Depends(db)):
    set_tenant(s, u.hospital_id)
    rows = s.scalars(select(Invoice).where(Invoice.hospital_id == u.hospital_id).order_by(Invoice.created_at.desc()).limit(100))
    return [{"id": i.id, "patient_id": i.patient_id, "invoice_number": i.invoice_number, "amount_paise": i.amount_paise, "paid_paise": i.paid_paise, "status": i.status} for i in rows]


@app.post("/tasks")
def create_task(body: TaskCreate, u: User = Depends(require_role("administrator", "hospital_owner", "department_head")), s: Session = Depends(db)):
    set_tenant(s, u.hospital_id)
    task = Task(hospital_id=u.hospital_id, branch_id=u.branch_id, **body.model_dump())
    s.add(task)
    s.flush()
    audit(s, u, "task.create", "task", str(task.id))
    s.commit()
    return {"id": task.id}


@app.get("/tasks")
def list_tasks(u: User = Depends(current_user), s: Session = Depends(db)):
    set_tenant(s, u.hospital_id)
    st = select(Task).where(Task.hospital_id == u.hospital_id)
    if u.role not in ("administrator", "hospital_owner", "branch_administrator", "department_head"):
        st = st.where(Task.assignee_id == u.id)
    rows = s.scalars(st.order_by(Task.created_at.desc()).limit(100))
    return [{"id": t.id, "title": t.title, "description": t.description, "priority": t.priority, "status": t.status, "assignee_id": t.assignee_id, "due_at": t.due_at.isoformat() if t.due_at else None} for t in rows]


@app.post("/tasks/{task_id}")
def update_task(task_id: int, body: TaskUpdate, u: User = Depends(current_user), s: Session = Depends(db)):
    set_tenant(s, u.hospital_id)
    task = s.scalar(select(Task).where(Task.id == task_id, Task.hospital_id == u.hospital_id).with_for_update())
    if not task:
        raise HTTPException(404, "task not found")
    if u.role not in ("administrator", "hospital_owner", "branch_administrator", "department_head") and task.assignee_id != u.id:
        raise HTTPException(403, "not allowed")
    task.status = body.status
    audit(s, u, "task.update", "task", str(task.id), f"status={body.status}")
    s.commit()
    return {"ok": True}


@app.post("/consents")
def create_consent(body: ConsentCreate, u: User = Depends(require_role("patient", "administrator", "receptionist")), s: Session = Depends(db)):
    set_tenant(s, u.hospital_id)
    patient = s.scalar(select(Patient).where(Patient.id == body.patient_id, Patient.hospital_id == u.hospital_id))
    if not patient:
        raise HTTPException(404, "patient not found")
    if not s.get(Hospital, body.destination_hospital_id):
        raise HTTPException(404, "destination hospital not found")
    consent = PatientConsent(hospital_id=u.hospital_id, **body.model_dump())
    s.add(consent)
    s.flush()
    audit(s, u, "consent.create", "consent", str(consent.id))
    s.commit()
    return {"id": consent.id}


@app.post("/consents/{consent_id}/revoke")
def revoke_consent(consent_id: int, u: User = Depends(require_role("patient", "administrator")), s: Session = Depends(db)):
    set_tenant(s, u.hospital_id)
    consent = s.scalar(select(PatientConsent).where(PatientConsent.id == consent_id, PatientConsent.hospital_id == u.hospital_id).with_for_update())
    if not consent:
        raise HTTPException(404, "consent not found")
    consent.revoked_at = utcnow()
    audit(s, u, "consent.revoke", "consent", str(consent.id))
    s.commit()
    return {"ok": True}


@app.get("/health")
def health(s: Session = Depends(db)):
    s.execute(text("SELECT 1"))
    return {"status": "ok", "database": "connected"}
