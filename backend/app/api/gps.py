"""
backend/app/api/gps.py — GPS position endpoints.

Live vehicle/excavator/dump-point data is served by the FleetSimulationService
(app/services/fleet_simulation.py), which owns the FSM-based haul-cycle
simulation and its background tick loop. This used to be duplicated in a
separate standalone `mock_server.py` script running on the same port — that
duplication has been removed; this is now the single source of truth.
"""
import random
from fastapi import APIRouter, Depends
from ..core.security import require_permission
from ..services import terrain_service
from ..services.fleet_simulation import fleet_simulation

router = APIRouter()


@router.get("/positions")
async def get_positions(user: dict = Depends(require_permission("read:gps"))):
    """Current positions of all vehicles (live FSM simulation)."""
    positions = await fleet_simulation.get_positions()
    return {"positions": positions, "simulation_mode": True}


@router.get("/excavators")
async def get_excavators(user: dict = Depends(require_permission("read:gps"))):
    """Current excavator state: bucket count, queue/working status."""
    return {"excavators": fleet_simulation.get_excavators(), "simulation_mode": True}


@router.get("/dump_points")
async def get_dump_points(user: dict = Depends(require_permission("read:gps"))):
    """Dump points and their accumulated received volume."""
    return {"dump_points": fleet_simulation.get_dump_points(), "simulation_mode": True}


@router.get("/terrain")
async def get_terrain(user: dict = Depends(require_permission("read:gps"))):
    """Static open-pit terrace geometry for the 3D map."""
    return {
        "center": [terrain_service.CENTER_LON, terrain_service.CENTER_LAT],
        "terrain": terrain_service.generate_terrain_polygons(),
        "simulation_mode": True,
    }


@router.get("/trips")
async def get_trips(limit: int = 20, user: dict = Depends(require_permission("read:gps"))):
    """Recent completed trips."""
    trips = []
    for i in range(min(limit, 15)):
        vid = random.randint(1, 6)
        dist = round(random.uniform(2, 12), 2)
        dur = round(dist / random.uniform(15, 30) * 60, 1)
        trips.append({
            "trip_id": i + 1,
            "vehicle_id": vid,
            "plate": f"10-A-00{vid}",
            "distance_km": dist,
            "duration_min": dur,
            "status": "completed",
            "is_simulation": True,
        })
    return {"trips": trips, "simulation_mode": True}
