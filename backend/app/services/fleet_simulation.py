"""
backend/app/services/fleet_simulation.py — 3D karta uchun jonli flot simulyatsiyasi.

Bu modul avval standalone `mock_server.py` skriptida yashagan edi (alohida portda,
asosiy FastAPI backenddan butunlay mustaqil). Endi u shu backendning bir qismi —
shu bilan ikkita mustaqil "backend" o'rtasidagi port to'qnashuvi va ikki marta
yozilgan simulyatsiya mantig'i muammosi bartaraf etiladi.

Har bir mashina IDLE_EMPTY -> EN_ROUTE_TO_EXCAVATOR -> LOADING -> EN_ROUTE_TO_DUMP
-> UNLOADING -> IDLE_EMPTY davlat mashinasi (FSM) orqali harakat qiladi. Ekskavator
va dump-point tanlash fleet_dispatcher.py'dagi FleetDispatcher modeliga topshiriladi
(yoqilg'i xarajati * safar vaqti + navbat kutish jarimasi ni minimallashtiruvchi
graf-asosli greedy yechim — eng yaqin/navbatsiz tugun shu formulaning natijasi).

MUHIM: ekskavatorning kovsh soni va dump-pointning qabul qilgan hajmi faqat tegishli
voqea (yuklash/tushirish tugashi) sodir bo'lganda oshadi — har HTTP so'rovda qayta
tasodiylashtirilmaydi (oldingi mock_server.py'dagi kamchilik shu yerda tuzatildi).
"""
from __future__ import annotations

import asyncio
import logging
import random
import time
from datetime import datetime, timezone
from typing import Optional

from . import terrain_service
from .fleet_dispatcher import FleetDispatcher, TruckState

logger = logging.getLogger(__name__)

NUM_VEHICLES = 10

# Assumption: ~20-30t truckload at ~2.3 m3/bucket needs roughly 8-14 buckets.
BUCKETS_PER_TRUCKLOAD = (8, 14)
TRUCK_PAYLOAD_M3 = (20.0, 30.0)

# Demo-paced speeds, not literal km/h: real mine haul trucks run ~25/15 km/h
# (same 5:3 empty:loaded ratio as backend/app/services/fleet_dispatcher.py), but
# the generated spiral haul road can be 15-40km long — at real speed a single leg
# would take over an hour, unwatchable in a live demo. Compressed 8x so a
# ~40km leg takes ~12 minutes — half the previous 16x pace, since vehicles
# were moving too fast to track visually on the map.
SPEED_EMPTY_KMH = 200.0
SPEED_LOADED_KMH = 120.0
MIN_LEG_DURATION_SEC = 20.0   # floor for unusually short excavator<->dump paths

LOADING_DURATION_SEC = 5.0
UNLOADING_DURATION_RANGE = (3.0, 4.0)

EXCAVATOR_FIXED = [
    {"id": 1, "name": "EX-01", "lat": terrain_service.CENTER_LAT + 0.005, "lon": terrain_service.CENTER_LON - 0.005},
    {"id": 2, "name": "EX-02", "lat": terrain_service.CENTER_LAT - 0.004, "lon": terrain_service.CENTER_LON + 0.007},
    {"id": 3, "name": "EX-03", "lat": terrain_service.CENTER_LAT + 0.002, "lon": terrain_service.CENTER_LON + 0.005},
    {"id": 4, "name": "EX-04", "lat": terrain_service.CENTER_LAT - 0.005, "lon": terrain_service.CENTER_LON - 0.004},
    {"id": 5, "name": "EX-05", "lat": terrain_service.CENTER_LAT + 0.003, "lon": terrain_service.CENTER_LON + 0.001},
    {"id": 6, "name": "EX-06", "lat": terrain_service.CENTER_LAT - 0.002, "lon": terrain_service.CENTER_LON - 0.006},
]

DUMP_FIXED = [
    {"id": 1, "name": "DP-Shimol", "lat": terrain_service.CENTER_LAT + 0.017, "lon": terrain_service.CENTER_LON + 0.001},
    {"id": 2, "name": "DP-Janub", "lat": terrain_service.CENTER_LAT - 0.017, "lon": terrain_service.CENTER_LON + 0.002},
    {"id": 3, "name": "DP-Sharq", "lat": terrain_service.CENTER_LAT + 0.002, "lon": terrain_service.CENTER_LON + 0.019},
    {"id": 4, "name": "DP-G'arb", "lat": terrain_service.CENTER_LAT - 0.001, "lon": terrain_service.CENTER_LON - 0.019},
]


class ExcavatorState:
    """Live state of one excavator. bucket_count only grows on a completed loading event."""

    def __init__(self, fixture: dict):
        self.id = fixture["id"]
        self.name = fixture["name"]
        self.lat = fixture["lat"]
        self.lon = fixture["lon"]
        self.queue = 0
        self.bucket_count = 0

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "latitude": self.lat,
            "longitude": self.lon,
            "altitude_m": terrain_service.get_vehicle_altitude(self.lat, self.lon),
            "bucket_count": self.bucket_count,
            "status": "working" if self.queue > 0 else "idle",
            "is_simulation": True,
        }


class DumpState:
    """Live state of one dump point. total_received_m3 only grows on a completed unload."""

    def __init__(self, fixture: dict, starting_total_m3: float):
        self.id = fixture["id"]
        self.name = fixture["name"]
        self.lat = fixture["lat"]
        self.lon = fixture["lon"]
        self.queue = 0
        self.total_received_m3 = starting_total_m3

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "latitude": self.lat,
            "longitude": self.lon,
            "altitude_m": 0,
            "total_received_m3": round(self.total_received_m3, 1),
            "is_simulation": True,
        }


class VehicleState:
    """Single-truck finite state machine driving the haul cycle."""

    def __init__(self, vid: int, excavators: dict[int, ExcavatorState],
                 dumps: dict[int, DumpState], dispatcher: FleetDispatcher):
        self.vid = vid
        self.plate = f"10-A-{vid:03d}"
        self._excavators = excavators
        self._dumps = dumps
        self._dispatcher = dispatcher

        self.state = "IDLE_EMPTY"
        self.status = "empty"
        self.exc: Optional[ExcavatorState] = None
        self.dump: Optional[DumpState] = None
        self.path: list[dict] = []
        self.path_cum: list[float] = []
        self.path_progress = 0.0
        self.path_duration = 0.0
        self.state_timer = 0.0
        self.target_duration = 0.0
        self.stall_duration = 0.0

        start_dump = list(dumps.values())[vid % len(dumps)]
        self.lat, self.lon, self.alt = start_dump.lat, start_dump.lon, 0.0

    def _pick_excavator(self) -> ExcavatorState:
        """Delegate to FleetDispatcher's min-Z graph model (fuel*time + queue-wait)."""
        node = self._dispatcher.dispatch(TruckState(str(self.vid), self.lat, self.lon, is_loaded=False))
        if node is None:
            return next(iter(self._excavators.values()))
        return self._excavators[int(node.node_id.split("_", 1)[1])]

    def _pick_dump(self) -> DumpState:
        """Delegate to FleetDispatcher's min-Z graph model (fuel*time + queue-wait)."""
        node = self._dispatcher.dispatch(TruckState(str(self.vid), self.lat, self.lon, is_loaded=True))
        if node is None:
            return next(iter(self._dumps.values()))
        return self._dumps[int(node.node_id.split("_", 1)[1])]

    def _release_excavator(self):
        if self.exc:
            self.exc.queue -= 1
            self._dispatcher.decrement_queue(f"exc_{self.exc.id}")
            self.exc = None

    def _release_dump(self):
        if self.dump:
            self.dump.queue -= 1
            self._dispatcher.decrement_queue(f"dump_{self.dump.id}")
            self.dump = None

    def _assign_excavator(self, ex: ExcavatorState):
        self._release_excavator()
        self.exc = ex
        ex.queue += 1
        self._dispatcher.increment_queue(f"exc_{ex.id}")

    def _assign_dump(self, dp: DumpState):
        self._release_dump()
        self.dump = dp
        dp.queue += 1
        self._dispatcher.increment_queue(f"dump_{dp.id}")

    def _set_leg_duration(self, target_speed_kmh: float):
        """
        Derive path_duration from the REAL length of self.path at the given
        target speed, instead of a flat duration regardless of distance.
        Also caches cumulative distances for arc-length-based interpolation
        (see _update_pos) so progress advances at a constant real speed
        instead of a constant waypoint-index rate.
        """
        self.path_cum = terrain_service.cumulative_distances(self.path)
        length_km = terrain_service.path_length_km(self.path, self.path_cum)
        self.path_duration = max(MIN_LEG_DURATION_SEC, length_km / target_speed_kmh * 3600.0)

    def tick(self, dt: float = 2.0):
        self.state_timer += dt

        # Safeguard: prevent infinite stalling.
        if self.stall_duration > 0 and self.state_timer > self.stall_duration:
            logger.warning("Truck %s stalled in %s. Forcing reset to IDLE_EMPTY.", self.plate, self.state)
            self._release_excavator()
            self._release_dump()
            self.state = "IDLE_EMPTY"

        if self.state == "IDLE_EMPTY":
            self.status = "empty"
            best_exc = self._pick_excavator()
            self._assign_excavator(best_exc)

            exc_alt = terrain_service.get_vehicle_altitude(self.exc.lat, self.exc.lon)
            self.path = terrain_service.compute_returning_path(
                self.lat, self.lon, self.exc.lat, self.exc.lon, exc_alt
            )
            self.state = "EN_ROUTE_TO_EXCAVATOR"
            self.path_progress = 0.0
            self._set_leg_duration(SPEED_EMPTY_KMH)
            self.state_timer = 0.0
            self.target_duration = self.path_duration
            self.stall_duration = self.path_duration * 4.0

        elif self.state == "EN_ROUTE_TO_EXCAVATOR":
            self.status = "empty"
            self.path_progress += dt / self.path_duration
            if self.path_progress >= 1.0:
                self.path_progress = 1.0
                self._update_pos()
                self.state = "LOADING"
                self.status = "loading"
                self.state_timer = 0.0
                self.target_duration = LOADING_DURATION_SEC
                self.stall_duration = self.target_duration * 4.0
            else:
                self._update_pos()

        elif self.state == "LOADING":
            self.status = "loading"
            if self.state_timer >= self.target_duration:
                if self.exc:
                    self.exc.bucket_count += random.randint(*BUCKETS_PER_TRUCKLOAD)
                self._release_excavator()

                best_dump = self._pick_dump()
                self._assign_dump(best_dump)

                self.path = terrain_service.compute_going_path(
                    self.lat, self.lon, self.alt, self.dump.lat, self.dump.lon
                )
                self.state = "EN_ROUTE_TO_DUMP"
                self.status = "full"
                self.path_progress = 0.0
                self._set_leg_duration(SPEED_LOADED_KMH)
                self.state_timer = 0.0
                self.target_duration = self.path_duration
                self.stall_duration = self.path_duration * 4.0

        elif self.state == "EN_ROUTE_TO_DUMP":
            self.status = "full"
            self.path_progress += dt / self.path_duration
            if self.path_progress >= 1.0:
                self.path_progress = 1.0
                self._update_pos()
                self.state = "UNLOADING"
                self.status = "loading"
                self.state_timer = 0.0
                self.target_duration = random.uniform(*UNLOADING_DURATION_RANGE)
                self.stall_duration = self.target_duration * 4.0
            else:
                self._update_pos()

        elif self.state == "UNLOADING":
            self.status = "loading"
            if self.state_timer >= self.target_duration:
                if self.dump:
                    self.dump.total_received_m3 += random.uniform(*TRUCK_PAYLOAD_M3)
                self._release_dump()
                self.state = "IDLE_EMPTY"
                self.stall_duration = 0.0

    def _update_pos(self):
        wp = terrain_service.interpolate_waypoints(self.path, self.path_progress, self.path_cum)
        self.lat, self.lon, self.alt = wp["lat"], wp["lon"], wp["alt"]

    def speed(self) -> float:
        """
        Actual achieved speed (real path length / path_duration), not a
        hardcoded label — stays truthful even when MIN_LEG_DURATION_SEC
        floors the duration for an unusually short excavator<->dump path.
        """
        if self.state not in ("EN_ROUTE_TO_EXCAVATOR", "EN_ROUTE_TO_DUMP") or self.path_duration <= 0:
            return 0.0
        length_km = (self.path_cum[-1] / 1000.0) if self.path_cum else 0.0
        return round(length_km / (self.path_duration / 3600.0), 1)

    def to_dict(self) -> dict:
        return {
            "vehicle_id": self.vid,
            "plate": self.plate,
            "latitude": round(self.lat, 6),
            "longitude": round(self.lon, 6),
            "altitude_m": round(self.alt, 1),
            "speed_kmh": self.speed(),
            "status": self.status,
            "path": self.path,
            "path_progress": self.path_progress,
            "geofence_ok": True,
            "recorded_at": datetime.now(timezone.utc).isoformat(),
            "is_simulation": True,
        }


class FleetSimulationService:
    """Owns the shared excavator/dump/vehicle state and the background tick loop."""

    def __init__(self, num_vehicles: int = NUM_VEHICLES):
        self.excavators: dict[int, ExcavatorState] = {
            f["id"]: ExcavatorState(f) for f in EXCAVATOR_FIXED
        }
        self.dumps: dict[int, DumpState] = {
            f["id"]: DumpState(f, starting_total_m3=round(random.uniform(8000, 15000), 1))
            for f in DUMP_FIXED
        }

        # All excavator/dump dispatch decisions are driven by this graph-based
        # min-Z model (see fleet_dispatcher.py) — greedy solver over fuel cost,
        # travel time, and queue-wait penalty, not ad-hoc proximity scoring.
        self.dispatcher = FleetDispatcher()
        self.dispatcher.build_graph(
            excavators=[{"id": ex.id, "lat": ex.lat, "lon": ex.lon} for ex in self.excavators.values()],
            dump_points=[{"id": dp.id, "lat": dp.lat, "lon": dp.lon} for dp in self.dumps.values()],
        )

        self.vehicles = [
            VehicleState(i + 1, self.excavators, self.dumps, self.dispatcher)
            for i in range(num_vehicles)
        ]
        # Stagger vehicles along their initial leg so they don't cluster at start.
        for i, v in enumerate(self.vehicles):
            v.tick(dt=0.0)
            v.path_progress = i / len(self.vehicles)
            v.state_timer = v.path_progress * v.path_duration
            v._update_pos()

        self._lock = asyncio.Lock()
        self._task: Optional[asyncio.Task] = None

    async def start(self):
        if self._task is None:
            self._task = asyncio.create_task(self._run())
            logger.info("Flot simulyatsiyasi ishga tushdi — %d mashina", len(self.vehicles))

    async def stop(self):
        if self._task is not None:
            self._task.cancel()
            self._task = None

    # Clamp per-tick dt so a real-world stall (process suspended, GC pause,
    # host machine sleep) can't collapse into one giant tick: an unclamped dt
    # instantly blows past every truck's stall_duration in a single tick,
    # mass-resetting the whole fleet back to IDLE_EMPTY at once instead of
    # just resuming normally from where it left off.
    MAX_TICK_DT_SEC = 3.0

    async def _run(self):
        last = time.monotonic()
        try:
            while True:
                await asyncio.sleep(1.0)
                now = time.monotonic()
                dt = min(now - last, self.MAX_TICK_DT_SEC)
                last = now
                async with self._lock:
                    for v in self.vehicles:
                        v.tick(dt=dt)
        except asyncio.CancelledError:
            pass

    async def get_positions(self) -> list[dict]:
        async with self._lock:
            return [v.to_dict() for v in self.vehicles]

    def get_excavators(self) -> list[dict]:
        return [ex.to_dict() for ex in self.excavators.values()]

    def get_dump_points(self) -> list[dict]:
        return [dp.to_dict() for dp in self.dumps.values()]


# Module-level singleton — started/stopped from the FastAPI lifespan.
fleet_simulation = FleetSimulationService()
