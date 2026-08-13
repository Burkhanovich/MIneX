"""
backend/app/core/seed.py — idempotent demo-data seeding for local/dev DB.

WeighbridgeTicket rows have foreign keys to `users` and `vehicles`; without
seed rows, the very first real ticket insert would fail with a foreign-key
violation. This mirrors the same demo fixtures already used by
app/api/auth.py (users) and the old in-memory VEHICLE_DB in
app/api/weighbridge.py (vehicles), now backed by real rows.
"""
from sqlalchemy.orm import Session

from .security import hash_password
from ..models.database import User, Vehicle

_DEMO_USERS = [
    {"id": 1, "username": "operator1", "full_name": "Operator Aliyev", "role": "operator", "password": "operator123"},
    {"id": 2, "username": "manager1", "full_name": "Menejer Karimov", "role": "manager", "password": "manager123"},
    {"id": 3, "username": "admin", "full_name": "Administrator", "role": "admin", "password": "admin123"},
]

_DEMO_VEHICLES = [
    {"id": 1, "plate": "10-A-001", "tare_weight": 12500.0},
    {"id": 2, "plate": "10-A-002", "tare_weight": 13200.0},
    {"id": 3, "plate": "10-A-003", "tare_weight": 11800.0},
    {"id": 4, "plate": "10-A-004", "tare_weight": 12900.0},
    {"id": 5, "plate": "10-A-005", "tare_weight": 13100.0},
    {"id": 6, "plate": "10-A-006", "tare_weight": 12300.0},
]


def seed_demo_data(db: Session) -> None:
    if db.query(User).count() == 0:
        for u in _DEMO_USERS:
            db.add(User(
                id=u["id"], username=u["username"], full_name=u["full_name"],
                role=u["role"], password_hash=hash_password(u["password"]),
            ))

    if db.query(Vehicle).count() == 0:
        for v in _DEMO_VEHICLES:
            db.add(Vehicle(
                id=v["id"], plate=v["plate"], model="KAMAZ 6520",
                tare_weight=v["tare_weight"], max_payload=20000.0,
            ))

    db.commit()
