"""
backend/app/api/vehicles.py — Vehicle management endpoints.
"""
from fastapi import APIRouter, Depends
from ..core.security import require_permission

router = APIRouter()

FLEET = [
    {"id": i+1, "plate": f"10-A-00{i+1}",
     "model": "KAMAZ 6520", "tare_kg": 12000 + i*300,
     "max_payload_kg": 20000, "status": "active", "is_simulation": True}
    for i in range(6)
]


@router.get("/")
async def list_vehicles(user: dict = Depends(require_permission("read:tickets"))):
    return {"vehicles": FLEET, "simulation_mode": True}
