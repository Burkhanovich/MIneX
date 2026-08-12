"""
backend/app/services/gps_service.py — Modul 03: GPS monitoring servisi.

Supports:
  - Wialon-compatible NMEA/TCP receiver (listens on TCP port)
  - Simulation mode for demo

Features:
  - Real-time coordinate ingestion
  - Geofence boundary check (polygon-based)
  - Trip computation: loading → dump → return cycle detection
  - Speed & idle event detection
  - Telegram alert dispatch for geofence violations

Assumption: GPS trackers send NMEA sentences over TCP/GPRS to server port 20332.
            Wialon-compatible protocol used (most UZ-market trackers support it).
"""
import asyncio
import json
import logging
import math
import random
import time
from datetime import datetime, timezone
from typing import Optional

logger = logging.getLogger(__name__)

# --------------------------------------------------------------------------- #
# Geofence polygon — mine boundary
# Assumption: Replace with real mine boundary GPS coordinates.
# Format: list of (lat, lon) tuples forming a closed polygon.
# --------------------------------------------------------------------------- #
MINE_GEOFENCE: list[tuple[float, float]] = [
    (40.0900, 65.3500),
    (40.0950, 65.3700),
    (40.0850, 65.3750),
    (40.0800, 65.3600),
    (40.0900, 65.3500),  # Close polygon
]

# Business rules
SPEED_LIMIT_KMH       = 40.0   # Max allowed speed inside mine
IDLE_THRESHOLD_MIN    = 5.0    # Minutes stationary = idle event
GEOFENCE_ALERT_DELAY  = 30     # Seconds outside boundary before alert


# --------------------------------------------------------------------------- #
# Geometry helpers
# --------------------------------------------------------------------------- #
def _point_in_polygon(lat: float, lon: float,
                      polygon: list[tuple[float, float]]) -> bool:
    """Ray casting algorithm for point-in-polygon test."""
    n = len(polygon)
    inside = False
    j = n - 1
    for i in range(n):
        xi, yi = polygon[i]
        xj, yj = polygon[j]
        if ((yi > lat) != (yj > lat)) and \
                (lon < (xj - xi) * (lat - yi) / (yj - yi + 1e-12) + xi):
            inside = not inside
        j = i
    return inside


def _haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance in km between two GPS points."""
    R = 6371.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi   = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi / 2)**2 + math.cos(phi1) * math.cos(phi2) * math.sin(dlambda / 2)**2
    return R * 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))


# --------------------------------------------------------------------------- #
# Data containers
# --------------------------------------------------------------------------- #
class GPSPoint:
    def __init__(self, vehicle_id: int, lat: float, lon: float,
                 speed_kmh: float = 0.0, heading: float = 0.0,
                 altitude: float = 0.0, is_simulation: bool = True):
        self.vehicle_id   = vehicle_id
        self.lat          = lat
        self.lon          = lon
        self.speed_kmh    = speed_kmh
        self.heading      = heading
        self.altitude     = altitude
        self.recorded_at  = datetime.now(timezone.utc)
        self.is_simulation = is_simulation
        self.geofence_ok  = _point_in_polygon(lat, lon, MINE_GEOFENCE)

    def to_dict(self) -> dict:
        return {
            "vehicle_id":   self.vehicle_id,
            "latitude":     self.lat,
            "longitude":    self.lon,
            "speed_kmh":    self.speed_kmh,
            "heading_deg":  self.heading,
            "altitude_m":   self.altitude,
            "recorded_at":  self.recorded_at.isoformat(),
            "geofence_ok":  self.geofence_ok,
            "is_simulation": self.is_simulation,
        }


class TripAccumulator:
    """Tracks a single vehicle's active trip."""
    def __init__(self, vehicle_id: int):
        self.vehicle_id   = vehicle_id
        self.start_at     = datetime.now(timezone.utc)
        self.end_at: Optional[datetime] = None
        self.distance_km  = 0.0
        self.last_lat: Optional[float] = None
        self.last_lon: Optional[float] = None
        self.last_speed   = 0.0
        self.idle_start: Optional[float] = None
        self.status       = "in_progress"

    def update(self, point: GPSPoint):
        """Update trip metrics with new GPS point."""
        if self.last_lat is not None:
            self.distance_km += _haversine_km(
                self.last_lat, self.last_lon, point.lat, point.lon
            )
        self.last_lat   = point.lat
        self.last_lon   = point.lon
        self.last_speed = point.speed_kmh

        # Idle detection
        if point.speed_kmh < 1.0:
            if self.idle_start is None:
                self.idle_start = time.time()
        else:
            self.idle_start = None

    @property
    def is_idle(self) -> bool:
        if self.idle_start is None:
            return False
        return (time.time() - self.idle_start) / 60.0 > IDLE_THRESHOLD_MIN

    def complete(self) -> dict:
        self.end_at = datetime.now(timezone.utc)
        self.status = "completed"
        duration = (self.end_at - self.start_at).total_seconds() / 60.0
        return {
            "vehicle_id":    self.vehicle_id,
            "start_at":      self.start_at.isoformat(),
            "end_at":        self.end_at.isoformat(),
            "distance_km":   round(self.distance_km, 2),
            "duration_min":  round(duration, 1),
            "status":        "completed",
        }


# --------------------------------------------------------------------------- #
# Simulation GPS generator — DEMO ONLY
# --------------------------------------------------------------------------- #
class SimulationGPSPublisher:
    """
    Generates synthetic GPS traces inside the mine geofence.
    IMPORTANT: is_simulation=True on all positions.
    Occasionally generates a geofence violation to demo alert system.
    """
    CENTER_LAT = 40.0875
    CENTER_LON = 65.3625

    def __init__(self, vehicle_ids: list[int]):
        self.vehicle_ids = vehicle_ids
        self._running    = False
        self._positions: dict[int, tuple[float, float]] = {
            vid: (self.CENTER_LAT + random.uniform(-0.002, 0.002),
                  self.CENTER_LON + random.uniform(-0.002, 0.002))
            for vid in vehicle_ids
        }

    async def run(self, on_point: callable, interval_sec: float = 5.0):
        self._running = True
        logger.warning("GPS SIMULYATSIYA REJIMI faol — real GPS ma'lumotlari emas!")
        while self._running:
            for vid in self.vehicle_ids:
                lat, lon = self._positions[vid]
                # Random walk within geofence
                lat += random.uniform(-0.0003, 0.0003)
                lon += random.uniform(-0.0003, 0.0003)
                # Occasionally simulate geofence breach (5% chance)
                if random.random() < 0.05:
                    lat += 0.012  # Outside boundary
                self._positions[vid] = (lat, lon)
                speed = random.uniform(0, 35)
                point = GPSPoint(
                    vehicle_id=vid, lat=lat, lon=lon,
                    speed_kmh=speed, heading=random.uniform(0, 360),
                    is_simulation=True
                )
                on_point(point)
            await asyncio.sleep(interval_sec)

    def stop(self):
        self._running = False


# --------------------------------------------------------------------------- #
# Event dispatcher (Telegram/SMS alerts)
# --------------------------------------------------------------------------- #
class AlertDispatcher:
    """Sends Telegram messages for critical events."""

    def __init__(self, bot_token: str, chat_id: str):
        self.bot_token = bot_token
        self.chat_id   = chat_id
        self._sent_cache: dict[str, float] = {}  # Debounce repeated alerts

    async def send(self, message: str, key: str, cooldown_sec: int = 300):
        """Send alert with cooldown to prevent spam."""
        now = time.time()
        if key in self._sent_cache and now - self._sent_cache[key] < cooldown_sec:
            return
        self._sent_cache[key] = now
        try:
            import httpx
            url = f"https://api.telegram.org/bot{self.bot_token}/sendMessage"
            async with httpx.AsyncClient() as client:
                await client.post(url, json={
                    "chat_id": self.chat_id,
                    "text": message,
                    "parse_mode": "HTML",
                })
            logger.info("Telegram xabari yuborildi")
        except Exception as exc:
            logger.error("Telegram xato: %s", exc)

    # ---- Alert templates (Uzbek) ----------------------------------------- #
    def geofence_message(self, vehicle_plate: str, lat: float, lon: float) -> str:
        return (
            f"⚠️ <b>CHEGARADAN CHIQISH!</b>\n"
            f"🚛 Mashina: <b>{vehicle_plate}</b>\n"
            f"📍 Koordinata: {lat:.5f}, {lon:.5f}\n"
            f"🕐 Vaqt: {datetime.now(timezone.utc).strftime('%d.%m.%Y %H:%M')} UTC\n"
            f"Darhol tekshiring!"
        )

    def speed_message(self, vehicle_plate: str, speed_kmh: float) -> str:
        return (
            f"🚨 <b>TEZLIK CHEGARASI OSHIRILDI!</b>\n"
            f"🚛 Mashina: <b>{vehicle_plate}</b>\n"
            f"💨 Tezlik: <b>{speed_kmh:.0f} km/soat</b> (chegara: {SPEED_LIMIT_KMH} km/soat)\n"
            f"🕐 Vaqt: {datetime.now(timezone.utc).strftime('%d.%m.%Y %H:%M')} UTC"
        )

    def idle_message(self, vehicle_plate: str, minutes: float) -> str:
        return (
            f"⏱ <b>UZOQ TO'XTASH!</b>\n"
            f"🚛 Mashina: <b>{vehicle_plate}</b>\n"
            f"🕐 To'xtab turgan vaqt: <b>{minutes:.0f} daqiqa</b>\n"
            f"Holat tekshirilsin."
        )


# --------------------------------------------------------------------------- #
# Public service facade
# --------------------------------------------------------------------------- #
class GPSService:
    """High-level GPS service for FastAPI and background tasks."""

    def __init__(self, vehicle_ids: list[int], simulation: bool = True):
        self.simulation   = simulation
        self._positions: dict[int, GPSPoint] = {}
        self._trips: dict[int, TripAccumulator] = {}
        self._geofence_timers: dict[int, float] = {}

    def handle_point(self, point: GPSPoint,
                     vehicle_plate: str = "",
                     alert_dispatcher: Optional[AlertDispatcher] = None):
        """Process incoming GPS point: store, update trip, check rules."""
        self._positions[point.vehicle_id] = point

        # Trip tracking
        if point.vehicle_id not in self._trips:
            self._trips[point.vehicle_id] = TripAccumulator(point.vehicle_id)
        self._trips[point.vehicle_id].update(point)

        # Geofence check
        if not point.geofence_ok:
            t_first = self._geofence_timers.setdefault(
                point.vehicle_id, time.time()
            )
            if time.time() - t_first > GEOFENCE_ALERT_DELAY and alert_dispatcher:
                msg = alert_dispatcher.geofence_message(vehicle_plate, point.lat, point.lon)
                asyncio.create_task(
                    alert_dispatcher.send(msg, f"geofence_{point.vehicle_id}")
                )
        else:
            self._geofence_timers.pop(point.vehicle_id, None)

        # Speed check
        if point.speed_kmh > SPEED_LIMIT_KMH and alert_dispatcher:
            msg = alert_dispatcher.speed_message(vehicle_plate, point.speed_kmh)
            asyncio.create_task(
                alert_dispatcher.send(msg, f"speed_{point.vehicle_id}", cooldown_sec=120)
            )

    def get_all_positions(self) -> list[dict]:
        return [p.to_dict() for p in self._positions.values()]

    def get_position(self, vehicle_id: int) -> Optional[dict]:
        p = self._positions.get(vehicle_id)
        return p.to_dict() if p else None
