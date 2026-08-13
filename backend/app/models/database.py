"""
app/models/database.py — SQLAlchemy ORM models for Dispatcher AI.

All timestamps stored as UTC. Tables:
  - users          : Operators, managers, admins
  - vehicles       : Truck fleet registry
  - excavators     : Excavator registry with bucket volume per unit
  - weighbridge_tickets : Immutable weighing records (audit trail)
  - ai_events      : Bucket count events from edge AI
  - gps_positions  : Raw GPS coordinates stream
  - gps_trips      : Computed trips (start→end)
  - reconciliation_records : AI vs. Weighbridge comparison
  - employee_shifts: Attendance and shift records
  - audit_log      : Who changed what, when (append-only)
"""
from datetime import datetime, timezone
from sqlalchemy import (
    Column, Integer, String, Float, Boolean, DateTime,
    ForeignKey, Text, Enum, UniqueConstraint, Index
)
from sqlalchemy.orm import declarative_base, relationship
import enum

Base = declarative_base()


def utcnow():
    return datetime.now(timezone.utc)


# --------------------------------------------------------------------------- #
# Enumerations
# --------------------------------------------------------------------------- #
class TicketStatus(str, enum.Enum):
    OK = "ok"           # AI vs Weighbridge within threshold
    CHECK = "check"     # Discrepancy > threshold — needs review
    MANUAL = "manual"  # Manually resolved by operator


class VehicleStatus(str, enum.Enum):
    ACTIVE = "active"
    IDLE = "idle"
    BREAKDOWN = "breakdown"
    GEOFENCE_ALERT = "geofence_alert"


class ShiftType(str, enum.Enum):
    A = "A"
    B = "B"
    OFF = "OFF"


class AttendanceStatus(str, enum.Enum):
    PRESENT = "present"
    LATE = "late"
    ABSENT = "absent"
    BREAK = "break"


# --------------------------------------------------------------------------- #
# Tables
# --------------------------------------------------------------------------- #
class User(Base):
    __tablename__ = "users"
    id          = Column(Integer, primary_key=True)
    username    = Column(String(64), unique=True, nullable=False)
    full_name   = Column(String(128))
    role        = Column(String(32), default="operator")  # operator|manager|admin
    password_hash = Column(String(256), nullable=False)
    is_active   = Column(Boolean, default=True)
    created_at  = Column(DateTime(timezone=True), default=utcnow)
    last_login  = Column(DateTime(timezone=True), nullable=True)


class Vehicle(Base):
    __tablename__ = "vehicles"
    id           = Column(Integer, primary_key=True)
    plate        = Column(String(32), unique=True, nullable=False)  # License plate
    model        = Column(String(64))
    tare_weight  = Column(Float, nullable=False)  # kg — factory tare
    max_payload  = Column(Float)                  # kg
    is_active    = Column(Boolean, default=True)
    gps_device_id = Column(String(64), nullable=True)  # Tracker IMEI
    status       = Column(String(32), default=VehicleStatus.IDLE)


class Excavator(Base):
    __tablename__ = "excavators"
    id              = Column(Integer, primary_key=True)
    name            = Column(String(64), nullable=False)  # e.g. EX-01
    model           = Column(String(64))
    bucket_volume_m3 = Column(Float, default=2.3)  # Assumption: calibrated value
    camera_rtsp_url  = Column(String(256), nullable=True)
    edge_device_id   = Column(String(64), nullable=True)
    is_active        = Column(Boolean, default=True)
    location_desc    = Column(String(128))  # e.g. "Block-A, Pit-3"


class WeighbridgeTicket(Base):
    """
    Immutable weighing record. Once created, fields are never updated.
    Status field is the only mutable field (for reconciliation result).
    Audit trail: all changes logged in audit_log.
    """
    __tablename__ = "weighbridge_tickets"
    id            = Column(Integer, primary_key=True)
    ticket_no     = Column(String(32), unique=True, nullable=False)  # Human-readable ID
    vehicle_id    = Column(Integer, ForeignKey("vehicles.id"), nullable=False)
    operator_id   = Column(Integer, ForeignKey("users.id"), nullable=False)
    weighbridge_id = Column(Integer, default=1)   # Which scale (1 or 2)

    tare_kg       = Column(Float, nullable=False)   # Vehicle empty weight
    brutto_kg     = Column(Float, nullable=False)   # Vehicle + load
    netto_kg      = Column(Float, nullable=False)   # Load only = brutto - tare

    weighed_at    = Column(DateTime(timezone=True), default=utcnow)
    is_simulation = Column(Boolean, default=True)   # ALWAYS mark synthetic data!
    status        = Column(String(16), default=TicketStatus.OK)
    notes         = Column(Text, nullable=True)

    vehicle  = relationship("Vehicle")
    operator = relationship("User")

    __table_args__ = (
        Index("idx_ticket_vehicle_time", "vehicle_id", "weighed_at"),
        Index("idx_ticket_status", "status"),
    )


class AIEvent(Base):
    """
    Bucket count event from edge AI (Jetson). One row per completed bucket cycle.
    """
    __tablename__ = "ai_events"
    id              = Column(Integer, primary_key=True)
    excavator_id    = Column(Integer, ForeignKey("excavators.id"), nullable=False)
    event_type      = Column(String(32))  # bucket_complete | idle_start | idle_end
    bucket_count    = Column(Integer, default=0)
    estimated_volume_m3 = Column(Float, default=0.0)  # bucket_count * avg_volume
    confidence      = Column(Float, default=0.0)       # Model confidence 0-1
    recorded_at     = Column(DateTime(timezone=True), default=utcnow)
    is_simulation   = Column(Boolean, default=True)
    raw_payload     = Column(Text, nullable=True)  # Original JSON from edge

    excavator = relationship("Excavator")


class GPSPosition(Base):
    """
    Raw GPS stream — high frequency, partitioned by day in production.
    """
    __tablename__ = "gps_positions"
    id          = Column(Integer, primary_key=True)
    vehicle_id  = Column(Integer, ForeignKey("vehicles.id"), nullable=False)
    latitude    = Column(Float, nullable=False)
    longitude   = Column(Float, nullable=False)
    speed_kmh   = Column(Float, default=0.0)
    heading_deg = Column(Float, default=0.0)
    altitude_m  = Column(Float, default=0.0)
    recorded_at = Column(DateTime(timezone=True), default=utcnow)
    is_simulation = Column(Boolean, default=True)
    geofence_ok = Column(Boolean, default=True)  # False if outside mine boundary

    vehicle = relationship("Vehicle")
    __table_args__ = (Index("idx_gps_vehicle_time", "vehicle_id", "recorded_at"),)


class GPSTrip(Base):
    """Computed trip: loading point → dump point → return."""
    __tablename__ = "gps_trips"
    id           = Column(Integer, primary_key=True)
    vehicle_id   = Column(Integer, ForeignKey("vehicles.id"), nullable=False)
    start_at     = Column(DateTime(timezone=True))
    end_at       = Column(DateTime(timezone=True), nullable=True)
    distance_km  = Column(Float, default=0.0)
    duration_min = Column(Float, default=0.0)
    status       = Column(String(32), default="in_progress")  # in_progress | completed
    ticket_id    = Column(Integer, ForeignKey("weighbridge_tickets.id"), nullable=True)
    is_simulation = Column(Boolean, default=True)


class ReconciliationRecord(Base):
    """
    Daily/shift AI vs Weighbridge reconciliation result.
    Core control loop output — this is the system's main trust signal.
    """
    __tablename__ = "reconciliation_records"
    id              = Column(Integer, primary_key=True)
    period_date     = Column(DateTime(timezone=True), nullable=False)  # Day or shift start
    period_type     = Column(String(16), default="daily")  # daily | shift
    excavator_id    = Column(Integer, ForeignKey("excavators.id"), nullable=True)

    ai_volume_m3    = Column(Float, default=0.0)   # From AI bucket counting
    scale_weight_kg = Column(Float, default=0.0)   # From weighbridge tickets (netto sum)
    scale_volume_m3 = Column(Float, default=0.0)   # scale_weight_kg / bulk_density

    discrepancy_pct = Column(Float, default=0.0)   # |ai - scale| / scale * 100
    threshold_pct   = Column(Float, default=5.0)
    status          = Column(String(16), default="ok")  # ok | check | resolved
    resolved_by     = Column(Integer, ForeignKey("users.id"), nullable=True)
    resolved_at     = Column(DateTime(timezone=True), nullable=True)
    notes           = Column(Text, nullable=True)
    is_simulation   = Column(Boolean, default=True)

    created_at = Column(DateTime(timezone=True), default=utcnow)


class EmployeeShift(Base):
    __tablename__ = "employee_shifts"
    id           = Column(Integer, primary_key=True)
    user_id      = Column(Integer, ForeignKey("users.id"), nullable=False)
    shift_date   = Column(DateTime(timezone=True), nullable=False)
    shift_type   = Column(String(8), default=ShiftType.A)
    check_in_at  = Column(DateTime(timezone=True), nullable=True)
    check_out_at = Column(DateTime(timezone=True), nullable=True)
    status       = Column(String(16), default=AttendanceStatus.ABSENT)
    notes        = Column(Text, nullable=True)

    user = relationship("User")
    __table_args__ = (UniqueConstraint("user_id", "shift_date", name="uq_shift_user_date"),)


class AuditLog(Base):
    """
    Append-only audit trail. Never update or delete rows.
    Records every state-changing action in the system.
    """
    __tablename__ = "audit_log"
    id          = Column(Integer, primary_key=True)
    user_id     = Column(Integer, ForeignKey("users.id"), nullable=True)
    action      = Column(String(128), nullable=False)   # e.g. "ticket.create"
    table_name  = Column(String(64))
    record_id   = Column(Integer, nullable=True)
    old_value   = Column(Text, nullable=True)  # JSON
    new_value   = Column(Text, nullable=True)  # JSON
    ip_address  = Column(String(64), nullable=True)
    created_at  = Column(DateTime(timezone=True), default=utcnow)
