import http.server
import json
import math
import random
import threading
import time
from datetime import datetime, timezone, timedelta

# ─── Geo constants ────────────────────────────────────────────────────────────
CENTER_LAT  = 41.4967
CENTER_LON  = 64.5778
MAX_R_LAT   = 0.015   # ~1.66 km
MAX_R_LON   = 0.016   # ~1.33 km
DEPTH       = 600     # metres
STEPS       = 12
STEP_HEIGHT = DEPTH / STEPS   # 50 m / bench

# ─── Bench helpers ────────────────────────────────────────────────────────────

def bench_shrink(step: int) -> float:
    return 1.0 - step / (STEPS + 2)

def bench_radii(step: int):
    s = bench_shrink(step)
    return MAX_R_LAT * s, MAX_R_LON * s

def bench_point(step: int, angle: float):
    r_lat, r_lon = bench_radii(step)
    return (
        CENTER_LAT + r_lat * math.cos(angle),
        CENTER_LON + r_lon * math.sin(angle),
    )

def get_step_from_alt(alt_m: float) -> int:
    return max(0, min(STEPS - 1, int(abs(alt_m) / STEP_HEIGHT)))

def get_altitude(lat: float, lon: float) -> float:
    d_lat = lat - CENTER_LAT
    d_lon = lon - CENTER_LON
    dist  = math.sqrt((d_lat / MAX_R_LAT) ** 2 + (d_lon / MAX_R_LON) ** 2)
    if dist >= 1.0:
        return 0.0
    step = int((1.0 - dist) * (STEPS + 2))
    return -(max(0, min(STEPS - 1, step)) * STEP_HEIGHT)

def clamp_to_pit(lat: float, lon: float):
    """Ensure coordinates stay within the mine bounding box."""
    lat = max(CENTER_LAT - MAX_R_LAT * 1.05, min(CENTER_LAT + MAX_R_LAT * 1.05, lat))
    lon = max(CENTER_LON - MAX_R_LON * 1.05, min(CENTER_LON + MAX_R_LON * 1.05, lon))
    return lat, lon

# ─── Spiral road path generators ──────────────────────────────────────────────
# Each bench has a 240° arc section of the haul road, then a ramp to the next bench.
# Going up: counterclockwise.  Returning: clockwise on the opposite face.

ARC_PER_BENCH = 4 * math.pi / 3   # 240°  (fixed, always counterclockwise)
RETURN_ARC    = math.pi            # 180° per bench on the return road

def compute_going_path(exc_lat, exc_lon, exc_alt, dump_lat, dump_lon):
    """Spiral road from excavator (deep) to dump point (surface).
    Fixed 240° arc per bench — robust, no modulo hacks."""
    exc_step = get_step_from_alt(exc_alt)

    # Angle from center → excavator on its bench
    r_lat0, r_lon0 = bench_radii(exc_step)
    d_lat = exc_lat - CENTER_LAT
    d_lon = exc_lon - CENTER_LON
    start_angle = math.atan2(
        d_lon / max(r_lon0, 1e-9),
        d_lat / max(r_lat0, 1e-9)
    )

    waypoints = [{"lat": round(exc_lat, 6), "lon": round(exc_lon, 6),
                  "alt": round(exc_alt, 1)}]
    current_angle = start_angle

    for step in range(exc_step, -1, -1):
        alt    = -(step * STEP_HEIGHT)
        r_l, r_o = bench_radii(step)

        # Arc: 10 waypoints evenly spaced over 240°
        for i in range(1, 11):
            a   = current_angle + ARC_PER_BENCH * (i / 10)
            lat = CENTER_LAT + r_l * math.cos(a)
            lon = CENTER_LON + r_o * math.sin(a)
            lat, lon = clamp_to_pit(lat, lon)
            waypoints.append({"lat": round(lat, 6), "lon": round(lon, 6),
                               "alt": round(alt, 1)})

        ramp_angle = current_angle + ARC_PER_BENCH

        # Ramp to next bench (3 transition points)
        if step > 0:
            next_alt = -((step - 1) * STEP_HEIGHT)
            for k in range(1, 4):
                frac       = k / 3
                # Interpolate radius between this bench and next
                r_l2, r_o2 = bench_radii(step - frac)
                lat = CENTER_LAT + r_l2 * math.cos(ramp_angle)
                lon = CENTER_LON + r_o2 * math.sin(ramp_angle)
                lat, lon = clamp_to_pit(lat, lon)
                alt_k = alt + (next_alt - alt) * frac
                waypoints.append({"lat": round(lat, 6), "lon": round(lon, 6),
                                   "alt": round(alt_k, 1)})

        current_angle = ramp_angle

    # Surface rim → dump point (4 waypoints)
    rim_lat, rim_lon = bench_point(0, current_angle)
    rim_lat, rim_lon = clamp_to_pit(rim_lat, rim_lon)
    for i in range(1, 5):
        t   = i / 4
        lat = rim_lat + (dump_lat - rim_lat) * t
        lon = rim_lon + (dump_lon - rim_lon) * t
        waypoints.append({"lat": round(lat, 6), "lon": round(lon, 6), "alt": 0.0})

    return waypoints


def compute_returning_path(dump_lat, dump_lon, exc_lat, exc_lon, exc_alt):
    """Return road: opposite (clockwise) side of the pit, spirals DOWN."""
    exc_step = get_step_from_alt(exc_alt)

    # Return road starts at 180° from the going road base angle
    # (opposite face of the pit — independent haul road)
    # We pick the angle from center → dump, then offset by π
    d_lat = dump_lat - CENTER_LAT
    d_lon = dump_lon - CENTER_LON
    base  = math.atan2(d_lon / max(MAX_R_LON, 1e-9),
                       d_lat / max(MAX_R_LAT, 1e-9))
    start_angle = base + math.pi  # opposite side

    waypoints = [{"lat": round(dump_lat, 6), "lon": round(dump_lon, 6), "alt": 0.0}]

    # Surface rim entry
    rim_lat, rim_lon = bench_point(0, start_angle)
    rim_lat, rim_lon = clamp_to_pit(rim_lat, rim_lon)
    for i in range(1, 4):
        t   = i / 3
        lat = dump_lat + (rim_lat - dump_lat) * t
        lon = dump_lon + (rim_lon - dump_lon) * t
        waypoints.append({"lat": round(lat, 6), "lon": round(lon, 6), "alt": 0.0})

    current_angle = start_angle

    for step in range(0, exc_step + 1):
        alt    = -(step * STEP_HEIGHT)
        r_l, r_o = bench_radii(step)

        # Short clockwise arc on this bench (180°, clockwise = subtract angle)
        for i in range(1, 7):
            a   = current_angle - RETURN_ARC * (i / 6)
            lat = CENTER_LAT + r_l * math.cos(a)
            lon = CENTER_LON + r_o * math.sin(a)
            lat, lon = clamp_to_pit(lat, lon)
            waypoints.append({"lat": round(lat, 6), "lon": round(lon, 6),
                               "alt": round(alt, 1)})

        ramp_angle = current_angle - RETURN_ARC

        # Ramp down to next bench
        if step < exc_step:
            next_alt = -((step + 1) * STEP_HEIGHT)
            for k in range(1, 3):
                frac       = k / 2
                r_l2, r_o2 = bench_radii(step + frac)
                lat = CENTER_LAT + r_l2 * math.cos(ramp_angle)
                lon = CENTER_LON + r_o2 * math.sin(ramp_angle)
                lat, lon = clamp_to_pit(lat, lon)
                alt_k = alt + (next_alt - alt) * frac
                waypoints.append({"lat": round(lat, 6), "lon": round(lon, 6),
                                   "alt": round(alt_k, 1)})

        current_angle = ramp_angle

    # Final segment to excavator
    waypoints.append({"lat": round(exc_lat, 6), "lon": round(exc_lon, 6),
                       "alt": round(exc_alt, 1)})
    return waypoints


def interpolate_waypoints(waypoints, t: float):
    n = len(waypoints)
    if n == 0:
        return {"lat": CENTER_LAT, "lon": CENTER_LON, "alt": 0.0}
    t = max(0.0, min(1.0, t))
    if n == 1 or t == 0.0:
        return waypoints[0]
    if t == 1.0:
        return waypoints[-1]
    idx_f = t * (n - 1)
    idx   = int(idx_f)
    frac  = idx_f - idx
    if idx >= n - 1:
        return waypoints[-1]
    a, b = waypoints[idx], waypoints[idx + 1]
    return {
        "lat": a["lat"] + (b["lat"] - a["lat"]) * frac,
        "lon": a["lon"] + (b["lon"] - a["lon"]) * frac,
        "alt": a["alt"] + (b["alt"] - a["alt"]) * frac,
    }


# ─── Static fixtures ──────────────────────────────────────────────────────────

EXCAVATOR_FIXED = [
    {"id": 1, "name": "EX-01", "lat": CENTER_LAT + 0.005,  "lon": CENTER_LON - 0.005},
    {"id": 2, "name": "EX-02", "lat": CENTER_LAT - 0.004,  "lon": CENTER_LON + 0.007},
    {"id": 3, "name": "EX-03", "lat": CENTER_LAT + 0.002,  "lon": CENTER_LON + 0.005},
    {"id": 4, "name": "EX-04", "lat": CENTER_LAT - 0.005,  "lon": CENTER_LON - 0.004},
    {"id": 5, "name": "EX-05", "lat": CENTER_LAT + 0.003,  "lon": CENTER_LON + 0.001},
    {"id": 6, "name": "EX-06", "lat": CENTER_LAT - 0.002,  "lon": CENTER_LON - 0.006},
]

DUMP_FIXED = [
    {"id": 1, "name": "DP-Shimol", "lat": CENTER_LAT + 0.017, "lon": CENTER_LON + 0.001},
    {"id": 2, "name": "DP-Janub",  "lat": CENTER_LAT - 0.017, "lon": CENTER_LON + 0.002},
    {"id": 3, "name": "DP-Sharq",  "lat": CENTER_LAT + 0.002, "lon": CENTER_LON + 0.019},
    {"id": 4, "name": "DP-G'arb",  "lat": CENTER_LAT - 0.001, "lon": CENTER_LON - 0.019},
]


# ─── Global Queues ────────────────────────────────────────────────────────────
EXC_QUEUES = {ex["id"]: 0 for ex in EXCAVATOR_FIXED}
DUMP_QUEUES = {dp["id"]: 0 for dp in DUMP_FIXED}


def geo_dist(lat1, lon1, lat2, lon2) -> float:
    """Fast Euclidean distance in degrees — enough for same-mine proximity ranking."""
    dlat = (lat2 - lat1) / MAX_R_LAT   # normalise to unit circle
    dlon = (lon2 - lon1) / MAX_R_LON
    return math.sqrt(dlat * dlat + dlon * dlon)


def nearest_excavator(from_lat, from_lon):
    """
    Pick the excavator that minimises a weighted score:
      score = queue_count * 10  +  distance
    This means:
      - Any idle (queue=0) excavator always wins over a busy (queue≥1) one
        regardless of distance, unless all excavators are busy — then pick nearest.
    """
    def score(ex):
        dist = geo_dist(from_lat, from_lon, ex["lat"], ex["lon"])
        return EXC_QUEUES[ex["id"]] * 10.0 + dist
    return min(EXCAVATOR_FIXED, key=score)


def nearest_dump(from_lat, from_lon):
    """Pick the nearest dump point. Queue is checked but not blocking."""
    def score(dp):
        dist = geo_dist(from_lat, from_lon, dp["lat"], dp["lon"])
        # Prefer less-congested dumps, but distance dominates
        return DUMP_QUEUES[dp["id"]] * 0.5 + dist
    return min(DUMP_FIXED, key=score)


LAST_DUMP_INDEX = 0

def next_sequential_dump():
    """Select dump points in a strict round-robin sequence to distribute traffic evenly."""
    global LAST_DUMP_INDEX
    dp = DUMP_FIXED[LAST_DUMP_INDEX]
    LAST_DUMP_INDEX = (LAST_DUMP_INDEX + 1) % len(DUMP_FIXED)
    return dp


# ─── Vehicle state machine ────────────────────────────────────────────────────

class VehicleState:
    def __init__(self, vid: int):
        self.vid = vid
        self.plate = f"10-A-{vid:03d}"
        
        # Explicit Finite State Machine
        self.state = "IDLE_EMPTY"
        self.status = "empty"  # Pure function of state
        
        self.exc = None
        self.dump = None
        self.path = []
        self.path_progress = 0.0
        self.path_duration = 0.0
        
        self.state_timer = 0.0
        self.target_duration = 0.0
        self.stall_duration = 0.0
        
        # Start at a surface dump point (round-robin initial distribution)
        dp = DUMP_FIXED[vid % len(DUMP_FIXED)]
        self.lat, self.lon, self.alt = dp["lat"], dp["lon"], 0.0
        
    def _assign_excavator(self, exc_id):
        if self.exc: EXC_QUEUES[self.exc["id"]] -= 1
        self.exc = next(e for e in EXCAVATOR_FIXED if e["id"] == exc_id)
        EXC_QUEUES[exc_id] += 1

    def _assign_dump(self, dump_id):
        if self.dump: DUMP_QUEUES[self.dump["id"]] -= 1
        self.dump = next(d for d in DUMP_FIXED if d["id"] == dump_id)
        DUMP_QUEUES[dump_id] += 1

    def tick(self, dt=2.0):
        self.state_timer += dt
        
        # ── SAFEGUARD: Prevent infinite stalling ──
        if self.stall_duration > 0 and self.state_timer > self.stall_duration:
            print(f"[WARN] Truck {self.plate} stalled in {self.state}. Forcing reset to IDLE_EMPTY.")
            if self.exc: EXC_QUEUES[self.exc["id"]] -= 1
            if self.dump: DUMP_QUEUES[self.dump["id"]] -= 1
            self.exc, self.dump, self.state = None, None, "IDLE_EMPTY"

        # ── STATE MACHINE TRANSITIONS ──
        # STATUS–COLOR CONTRACT (enforced only in FSM, never elsewhere):
        #   IDLE_EMPTY           → status="empty"   → Blue  (#60a5fa)
        #   EN_ROUTE_TO_EXCAVATOR→ status="empty"   → Blue  (#60a5fa)
        #   LOADING              → status="loading" → Amber (#f59e0b)
        #   EN_ROUTE_TO_DUMP     → status="full"    → Green (#34d399)
        #   UNLOADING            → status="loading" → Amber (#f59e0b)

        if self.state == "IDLE_EMPTY":
            self.status = "empty"
            # ── Dispatch: nearest excavator (idle-first, then proximity) ──
            best_exc = nearest_excavator(self.lat, self.lon)
            self._assign_excavator(best_exc["id"])

            exc_alt = get_altitude(self.exc["lat"], self.exc["lon"])
            self.path = compute_returning_path(
                self.lat, self.lon,
                self.exc["lat"], self.exc["lon"], exc_alt
            )
            self.state        = "EN_ROUTE_TO_EXCAVATOR"
            self.path_progress = 0.0
            # 360 seconds constant travel time (6 minutes downhill)
            self.path_duration = 360.0
            self.state_timer   = 0.0
            self.target_duration = self.path_duration
            self.stall_duration  = self.path_duration * 4.0

        elif self.state == "EN_ROUTE_TO_EXCAVATOR":
            self.status = "empty"   # BLUE throughout journey to excavator
            self.path_progress += dt / self.path_duration
            if self.path_progress >= 1.0:
                self.path_progress = 1.0
                self._update_pos()  # snap to exact excavator position
                self.state        = "LOADING"
                self.status       = "loading"  # AMBER — arrived at excavator
                self.state_timer  = 0.0
                # Loading: strictly 5.0 seconds as requested
                self.target_duration = 5.0
                self.stall_duration  = self.target_duration * 4.0
            else:
                self._update_pos()

        elif self.state == "LOADING":
            self.status = "loading"  # AMBER — at excavator, loading
            if self.state_timer >= self.target_duration:
                # Release excavator queue slot
                if self.exc: EXC_QUEUES[self.exc["id"]] -= 1
                self.exc = None

                # ── Dispatch: sequential dump point ──
                best_dump = next_sequential_dump()
                self._assign_dump(best_dump["id"])

                self.path = compute_going_path(
                    self.lat, self.lon, self.alt,
                    self.dump["lat"], self.dump["lon"]
                )
                self.state        = "EN_ROUTE_TO_DUMP"
                self.status       = "full"   # GREEN — loaded, heading to dump
                self.path_progress = 0.0
                # 360 seconds constant travel time (6 minutes uphill)
                self.path_duration = 360.0
                self.state_timer   = 0.0
                self.target_duration = self.path_duration
                self.stall_duration  = self.path_duration * 4.0

        elif self.state == "EN_ROUTE_TO_DUMP":
            self.status = "full"    # GREEN throughout journey to dump
            self.path_progress += dt / self.path_duration
            if self.path_progress >= 1.0:
                self.path_progress = 1.0
                self._update_pos()  # snap to exact dump position
                self.state        = "UNLOADING"
                self.status       = "loading"  # AMBER — arrived at dump
                self.state_timer  = 0.0
                # Unloading: 3–4 seconds
                self.target_duration = random.uniform(3.0, 4.0)
                self.stall_duration  = self.target_duration * 4.0
            else:
                self._update_pos()

        elif self.state == "UNLOADING":
            self.status = "loading"  # AMBER — at dump, unloading
            if self.state_timer >= self.target_duration:
                # Release dump queue slot, go empty immediately — no idle wait
                if self.dump: DUMP_QUEUES[self.dump["id"]] -= 1
                self.dump        = None
                self.state       = "IDLE_EMPTY"
                self.stall_duration = 0.0

    def _update_pos(self):
        wp = interpolate_waypoints(self.path, self.path_progress)
        self.lat, self.lon, self.alt = wp["lat"], wp["lon"], wp["alt"]

    def position(self):
        return round(self.lat, 6), round(self.lon, 6), round(self.alt, 1)

    def speed(self) -> float:
        if self.state in ("LOADING", "UNLOADING", "IDLE_EMPTY") or self.path_duration <= 0:
            return 0.0
        # Constant realistic speed for display: 25.0 km/h downhill, 15.0 km/h uphill
        if self.state == "EN_ROUTE_TO_EXCAVATOR":
            return 25.0
        elif self.state == "EN_ROUTE_TO_DUMP":
            return 15.0
        return 20.0


# 10 vehicles distributed dynamically
VEHICLES = [VehicleState(i+1) for i in range(10)]

# Initialize and stagger vehicles so they don't cluster
for i, v in enumerate(VEHICLES):
    v.tick(dt=0.0) # force initial assignment
    v.path_progress = i / len(VEHICLES)
    v.state_timer = v.path_progress * v.path_duration
    v._update_pos()   # sync lat/lon to staggered progress

# ─── Thread-safe simulation loop ──────────────────────────────────────────────
# Runs independently of HTTP polling. dt = real elapsed wall-clock seconds.
# This guarantees speed is constant regardless of how often the browser polls.

SIM_LOCK = threading.Lock()

def run_simulation():
    last = time.monotonic()
    while True:
        time.sleep(1.0)
        now = time.monotonic()
        dt  = now - last
        last = now
        with SIM_LOCK:
            for v in VEHICLES:
                v.tick(dt=dt)

_sim_thread = threading.Thread(target=run_simulation, daemon=True)
_sim_thread.start()

# Pre-cache route waypoints (static – computed once at startup)
ROUTES = []
for i, v in enumerate(VEHICLES):
    exc = EXCAVATOR_FIXED[i % len(EXCAVATOR_FIXED)]
    dump = DUMP_FIXED[i % len(DUMP_FIXED)]
    exc_alt = get_altitude(exc["lat"], exc["lon"])
    ROUTES.append({
        "vehicle_id":   v.vid,
        "plate":        v.plate,
        "going":        compute_going_path(exc["lat"], exc["lon"], exc_alt, dump["lat"], dump["lon"]),
        "returning":    compute_returning_path(dump["lat"], dump["lon"], exc["lat"], exc["lon"], exc_alt),
        "excavator_id": exc["id"],
        "dump_id":      dump["id"],
    })


# ─── Terrain generator ────────────────────────────────────────────────────────

def generate_terrain_polygons():
    polys = []
    for step in range(STEPS):
        elev    = -(step * STEP_HEIGHT)
        r_l, r_o = bench_radii(step)
        path    = []
        for i in range(64):
            angle = 2 * math.pi * i / 64
            lat   = CENTER_LAT + r_l * math.cos(angle) + math.sin(angle * 5) * 0.0005
            lon   = CENTER_LON + r_o * math.sin(angle) + math.cos(angle * 4) * 0.0005
            path.append([round(lon, 6), round(lat, 6)])
        polys.append({
            "step":      step,
            "elevation": elev,
            "polygon":   path,
            "color": [
                max(0, int(195 - step * 13)),
                max(0, int(155 - step * 10)),
                max(0, int(105 - step *  7)),
            ],
        })
    return polys


# ─── HTTP handler ──────────────────────────────────────────────────────────────

class MockHandler(http.server.BaseHTTPRequestHandler):
    def log_message(self, fmt, *args): pass

    def send_json(self, data):
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-type",  "application/json; charset=utf-8")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        self.send_response(200)
        for h, v in [
            ("Access-Control-Allow-Origin",  "*"),
            ("Access-Control-Allow-Methods", "GET, OPTIONS"),
            ("Access-Control-Allow-Headers", "Content-type"),
        ]:
            self.send_header(h, v)
        self.end_headers()

    def do_GET(self):
        path = self.path.split("?")[0]

        if path == "/api/v1/dashboard/kpi":
            now = datetime.now(timezone.utc)
            self.send_json({
                "simulation_mode":    True,
                "as_of":              now.isoformat(),
                "today_volume_m3":    round(random.uniform(1200, 1800), 1),
                "today_trips":        random.randint(60, 120),
                "active_vehicles":    sum(1 for v in VEHICLES if v.status in ("full", "empty")),
                "shift":              "A" if now.hour < 12 else "B",
                "discrepancy_pct":    round(random.uniform(1.0, 6.5), 1),
                "discrepancy_status": "check" if random.random() > 0.6 else "ok",
            })

        elif path == "/api/v1/dashboard/chart/weekly-volume":
            base = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
            days = []
            for i in range(6, -1, -1):
                day     = base - timedelta(days=i)
                ai_vol  = round(random.uniform(1000, 1800), 1)
                sc_vol  = round(ai_vol * random.uniform(0.93, 1.07), 1)
                days.append({
                    "date":            day.strftime("%Y-%m-%d"),
                    "ai_volume_m3":    ai_vol,
                    "scale_volume_m3": sc_vol,
                    "discrepancy_pct": round(abs(ai_vol - sc_vol) / sc_vol * 100, 1),
                    "is_simulation":   True,
                })
            self.send_json({"data": days, "simulation_mode": True})

        elif path == "/api/v1/gps/terrain":
            self.send_json({
                "center":          [CENTER_LON, CENTER_LAT],
                "terrain":         generate_terrain_polygons(),
                "simulation_mode": True,
            })

        elif path == "/api/v1/gps/routes":
            self.send_json({"routes": ROUTES, "simulation_mode": True})

        elif path == "/api/v1/gps/positions":
            positions = []
            with SIM_LOCK:
                snapshot = [
                    {
                        "vehicle_id":    v.vid,
                        "plate":         v.plate,
                        "latitude":      round(v.lat, 6),
                        "longitude":     round(v.lon, 6),
                        "altitude_m":    round(v.alt, 1),
                        "speed_kmh":     v.speed(),
                        "status":        v.status,
                        "path":          v.path,
                        "path_progress": v.path_progress,
                        "geofence_ok":   True,
                        "is_simulation": True,
                    }
                    for v in VEHICLES
                ]
            self.send_json({"positions": snapshot, "simulation_mode": True})

        elif path == "/api/v1/gps/excavators":
            excavators = []
            for ex in EXCAVATOR_FIXED:
                alt = get_altitude(ex["lat"], ex["lon"])
                is_working = EXC_QUEUES[ex["id"]] > 0
                excavators.append({
                    "id":            ex["id"],
                    "name":          ex["name"],
                    "latitude":      ex["lat"],
                    "longitude":     ex["lon"],
                    "altitude_m":    alt,
                    "bucket_count":  random.randint(80, 500),
                    "status":        "working" if is_working else "idle",
                    "is_simulation": True,
                })
            self.send_json({"excavators": excavators, "simulation_mode": True})

        elif path == "/api/v1/gps/dump_points":
            self.send_json({
                "dump_points": [
                    {
                        "id":                dp["id"],
                        "name":              dp["name"],
                        "latitude":          dp["lat"],
                        "longitude":         dp["lon"],
                        "altitude_m":        0,
                        "total_received_m3": round(random.uniform(8000, 30000), 1),
                        "is_simulation":     True,
                    }
                    for dp in DUMP_FIXED
                ],
                "simulation_mode": True,
            })

        else:
            self.send_response(404)
            self.end_headers()


if __name__ == "__main__":
    httpd = http.server.HTTPServer(("", 8000), MockHandler)
    print("Mock backend ishga tushdi: http://localhost:8000")
    httpd.serve_forever()
