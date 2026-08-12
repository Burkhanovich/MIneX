"""
backend/app/api/weighbridge.py — Weighbridge ticket endpoints.
"""
import random
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from ..core.config import settings
from ..core.security import get_current_user, require_permission
from ..services.weighbridge_service import WeighbridgeService

router = APIRouter()

_service = WeighbridgeService(mode=settings.WEIGHBRIDGE_MODE)

VEHICLE_DB = {
    1: {"plate": "10-A-001", "tare_kg": 12500},
    2: {"plate": "10-A-002", "tare_kg": 13200},
    3: {"plate": "10-A-003", "tare_kg": 11800},
    4: {"plate": "10-A-004", "tare_kg": 12900},
    5: {"plate": "10-A-005", "tare_kg": 13100},
    6: {"plate": "10-A-006", "tare_kg": 12300},
}


class TicketCreate(BaseModel):
    vehicle_id:    int
    weighbridge_id: int = 1


@router.post("/ticket")
async def create_ticket(
    body: TicketCreate,
    user: dict = Depends(require_permission("write:tickets")),
):
    """Create a new weighbridge ticket (immutable audit record)."""
    vehicle = VEHICLE_DB.get(body.vehicle_id)
    if not vehicle:
        raise HTTPException(status_code=404, detail="Mashina topilmadi")
    ticket = _service.create_ticket(
        vehicle_id=body.vehicle_id,
        operator_id=user.get("user_id", 1),
        vehicle_plate=vehicle["plate"],
        tare_kg=vehicle["tare_kg"],
        weighbridge_id=body.weighbridge_id,
    )
    return {"ticket": ticket, "simulation_mode": settings.SIMULATION_MODE}


@router.get("/tickets")
async def list_tickets(
    limit: int = 50,
    user: dict = Depends(require_permission("read:tickets")),
):
    """Return recent tickets (simulation: synthetic list)."""
    tickets = []
    statuses = ["ok", "ok", "ok", "check"]
    for i in range(min(limit, 20)):
        vid = random.randint(1, 6)
        v   = VEHICLE_DB[vid]
        tare = v["tare_kg"]
        brutto = tare + random.uniform(18000, 28000)
        tickets.append({
            "ticket_no":   f"WB01-{26081200+i:012d}",
            "vehicle_id":  vid,
            "plate":       v["plate"],
            "tare_kg":     tare,
            "brutto_kg":   round(brutto, 1),
            "netto_kg":    round(brutto - tare, 1),
            "weighed_at":  datetime.now(timezone.utc).isoformat(),
            "status":      random.choice(statuses),
            "is_simulation": True,
        })
    return {"tickets": tickets, "simulation_mode": True,
            "warning": "SINTETIK MA'LUMOT"}
