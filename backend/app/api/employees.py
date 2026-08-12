"""
backend/app/api/employees.py — Employee attendance endpoints.
"""
import random
from datetime import datetime, timezone
from fastapi import APIRouter, Depends
from ..core.security import require_permission

router = APIRouter()

EMPLOYEES = [
    {"id": i+1, "full_name": f"Xodim {i+1}", "role": "operator",
     "shift": "A" if i < 5 else "B"}
    for i in range(10)
]


@router.get("/attendance")
async def attendance(user: dict = Depends(require_permission("read:employees"))):
    statuses = ["present", "present", "present", "late", "absent"]
    data = []
    for emp in EMPLOYEES:
        data.append({
            **emp,
            "check_in": datetime.now(timezone.utc).isoformat(),
            "status": random.choice(statuses),
            "activity_pct": round(random.uniform(60, 100), 1),
            "is_simulation": True,
        })
    return {"employees": data, "simulation_mode": True}
