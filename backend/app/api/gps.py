"""
backend/app/api/gps.py — GPS position endpoints.
"""
import random
from datetime import datetime, timezone
from fastapi import APIRouter, Depends
from ..core.config import settings
from ..core.security import require_permission

router = APIRouter()

VEHICLES = [
    {"id": i+1, "plate": f"10-A-00{i+1}"} for i in range(6)
]
CENTER = (40.0875, 65.3625)


@router.get("/positions")
async def get_positions(user: dict = Depends(require_permission("read:gps"))):
    """Current positions of all vehicles."""
    positions = []
    statuses = ["active", "active", "loading", "idle", "returning", "active"]
    for v in VEHICLES:
        lat = CENTER[0] + random.uniform(-0.003, 0.003)
        lon = CENTER[1] + random.uniform(-0.003, 0.003)
        geofence_ok = random.random() > 0.05  # 5% chance of geofence breach in sim
        positions.append({
            "vehicle_id":  v["id"],
            "plate":       v["plate"],
            "latitude":    round(lat, 6),
            "longitude":   round(lon, 6),
            "speed_kmh":   round(random.uniform(0, 35), 1),
            "status":      statuses[v["id"]-1],
            "geofence_ok": geofence_ok,
            "recorded_at": datetime.now(timezone.utc).isoformat(),
            "is_simulation": True,
        })
    return {"positions": positions, "simulation_mode": True}


@router.get("/trips")
async def get_trips(limit: int = 20, user: dict = Depends(require_permission("read:gps"))):
    """Recent completed trips."""
    trips = []
    for i in range(min(limit, 15)):
        vid = random.randint(1, 6)
        dist = round(random.uniform(2, 12), 2)
        dur  = round(dist / random.uniform(15, 30) * 60, 1)
        trips.append({
            "trip_id":    i + 1,
            "vehicle_id": vid,
            "plate":      f"10-A-00{vid}",
            "distance_km": dist,
            "duration_min": dur,
            "status":     "completed",
            "is_simulation": True,
        })
    return {"trips": trips, "simulation_mode": True}
