"""
backend/app/api/weighbridge.py — Weighbridge ticket endpoints.

Tickets are persisted to the `weighbridge_tickets` table (see
app/models/database.py) — previously this endpoint only ever returned an
in-memory dict or a randomly generated list, nothing was written to the DB.
"""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ..core.config import settings
from ..core.db import get_db
from ..core.security import require_permission
from ..models.database import Vehicle, WeighbridgeTicket
from ..services.weighbridge_service import WeighbridgeService

router = APIRouter()

_service = WeighbridgeService(mode=settings.WEIGHBRIDGE_MODE)


class TicketCreate(BaseModel):
    vehicle_id:    int
    weighbridge_id: int = 1


def _ticket_to_dict(ticket: WeighbridgeTicket, plate: str) -> dict:
    return {
        "ticket_no":     ticket.ticket_no,
        "vehicle_id":    ticket.vehicle_id,
        "plate":         plate,
        "tare_kg":       ticket.tare_kg,
        "brutto_kg":     ticket.brutto_kg,
        "netto_kg":      ticket.netto_kg,
        "weighed_at":    ticket.weighed_at.isoformat(),
        "status":        ticket.status,
        "is_simulation": ticket.is_simulation,
    }


@router.post("/ticket")
async def create_ticket(
    body: TicketCreate,
    db: Session = Depends(get_db),
    user: dict = Depends(require_permission("write:tickets")),
):
    """Create a new weighbridge ticket (immutable, persisted audit record)."""
    vehicle = db.query(Vehicle).filter(Vehicle.id == body.vehicle_id).first()
    if not vehicle:
        raise HTTPException(status_code=404, detail="Mashina topilmadi")

    reading = _service.create_ticket(
        vehicle_id=body.vehicle_id,
        operator_id=user.get("user_id", 1),
        vehicle_plate=vehicle.plate,
        tare_kg=vehicle.tare_weight,
        weighbridge_id=body.weighbridge_id,
    )

    ticket = WeighbridgeTicket(
        ticket_no=reading["ticket_no"],
        vehicle_id=reading["vehicle_id"],
        operator_id=reading["operator_id"],
        weighbridge_id=reading["weighbridge_id"],
        tare_kg=reading["tare_kg"],
        brutto_kg=reading["brutto_kg"],
        netto_kg=reading["netto_kg"],
        is_simulation=reading["is_simulation"],
        status=reading["status"],
        notes=reading["notes"],
    )
    db.add(ticket)
    db.commit()
    db.refresh(ticket)

    return {"ticket": _ticket_to_dict(ticket, vehicle.plate), "simulation_mode": settings.SIMULATION_MODE}


@router.get("/tickets")
async def list_tickets(
    limit: int = 50,
    db: Session = Depends(get_db),
    user: dict = Depends(require_permission("read:tickets")),
):
    """Return the most recently persisted tickets."""
    rows = (
        db.query(WeighbridgeTicket)
        .order_by(WeighbridgeTicket.weighed_at.desc())
        .limit(min(limit, 100))
        .all()
    )
    tickets = [_ticket_to_dict(t, t.vehicle.plate if t.vehicle else "") for t in rows]
    return {"tickets": tickets, "simulation_mode": settings.SIMULATION_MODE}
