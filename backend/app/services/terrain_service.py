import math

# Muruntov rough center
CENTER_LAT = 41.4967
CENTER_LON = 64.5778

# Dimensions (approx max radius in degrees)
# 3.5km / 111 = 0.0315 deg lat
# 2.7km / 83 = 0.0325 deg lon
MAX_R_LAT = 0.015
MAX_R_LON = 0.016

DEPTH = 600
STEPS = 12
STEP_HEIGHT = DEPTH / STEPS

# Haul-road arc geometry — each bench has a 240° arc going up, 180° coming down.
ARC_PER_BENCH = 4 * math.pi / 3   # 240°, always counterclockwise (going up)
RETURN_ARC    = math.pi           # 180° per bench on the return road (going down)


def bench_shrink(step: int) -> float:
    """How much a bench's radius has shrunk relative to the surface (1.0 = surface)."""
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


def clamp_to_pit(lat: float, lon: float):
    """Ensure coordinates stay within the mine bounding box."""
    lat = max(CENTER_LAT - MAX_R_LAT * 1.05, min(CENTER_LAT + MAX_R_LAT * 1.05, lat))
    lon = max(CENTER_LON - MAX_R_LON * 1.05, min(CENTER_LON + MAX_R_LON * 1.05, lon))
    return lat, lon


def compute_going_path(exc_lat, exc_lon, exc_alt, dump_lat, dump_lon):
    """Spiral haul road from excavator (deep) up to a surface dump point.
    Fixed 240° arc per bench — robust, no modulo hacks."""
    exc_step = get_step_from_alt(exc_alt)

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
        alt = -(step * STEP_HEIGHT)
        r_l, r_o = bench_radii(step)

        for i in range(1, 11):
            a = current_angle + ARC_PER_BENCH * (i / 10)
            lat = CENTER_LAT + r_l * math.cos(a)
            lon = CENTER_LON + r_o * math.sin(a)
            lat, lon = clamp_to_pit(lat, lon)
            waypoints.append({"lat": round(lat, 6), "lon": round(lon, 6),
                               "alt": round(alt, 1)})

        ramp_angle = current_angle + ARC_PER_BENCH

        if step > 0:
            next_alt = -((step - 1) * STEP_HEIGHT)
            for k in range(1, 4):
                frac = k / 3
                r_l2, r_o2 = bench_radii(step - frac)
                lat = CENTER_LAT + r_l2 * math.cos(ramp_angle)
                lon = CENTER_LON + r_o2 * math.sin(ramp_angle)
                lat, lon = clamp_to_pit(lat, lon)
                alt_k = alt + (next_alt - alt) * frac
                waypoints.append({"lat": round(lat, 6), "lon": round(lon, 6),
                                   "alt": round(alt_k, 1)})

        current_angle = ramp_angle

    rim_lat, rim_lon = bench_point(0, current_angle)
    rim_lat, rim_lon = clamp_to_pit(rim_lat, rim_lon)
    for i in range(1, 5):
        t = i / 4
        lat = rim_lat + (dump_lat - rim_lat) * t
        lon = rim_lon + (dump_lon - rim_lon) * t
        waypoints.append({"lat": round(lat, 6), "lon": round(lon, 6), "alt": 0.0})

    return waypoints


def compute_returning_path(dump_lat, dump_lon, exc_lat, exc_lon, exc_alt):
    """Return road: opposite (clockwise) side of the pit, spirals back down."""
    exc_step = get_step_from_alt(exc_alt)

    d_lat = dump_lat - CENTER_LAT
    d_lon = dump_lon - CENTER_LON
    base = math.atan2(d_lon / max(MAX_R_LON, 1e-9),
                       d_lat / max(MAX_R_LAT, 1e-9))
    start_angle = base + math.pi  # opposite side — independent haul road

    waypoints = [{"lat": round(dump_lat, 6), "lon": round(dump_lon, 6), "alt": 0.0}]

    rim_lat, rim_lon = bench_point(0, start_angle)
    rim_lat, rim_lon = clamp_to_pit(rim_lat, rim_lon)
    for i in range(1, 4):
        t = i / 3
        lat = dump_lat + (rim_lat - dump_lat) * t
        lon = dump_lon + (rim_lon - dump_lon) * t
        waypoints.append({"lat": round(lat, 6), "lon": round(lon, 6), "alt": 0.0})

    current_angle = start_angle

    for step in range(0, exc_step + 1):
        alt = -(step * STEP_HEIGHT)
        r_l, r_o = bench_radii(step)

        for i in range(1, 7):
            a = current_angle - RETURN_ARC * (i / 6)
            lat = CENTER_LAT + r_l * math.cos(a)
            lon = CENTER_LON + r_o * math.sin(a)
            lat, lon = clamp_to_pit(lat, lon)
            waypoints.append({"lat": round(lat, 6), "lon": round(lon, 6),
                               "alt": round(alt, 1)})

        ramp_angle = current_angle - RETURN_ARC

        if step < exc_step:
            next_alt = -((step + 1) * STEP_HEIGHT)
            for k in range(1, 3):
                frac = k / 2
                r_l2, r_o2 = bench_radii(step + frac)
                lat = CENTER_LAT + r_l2 * math.cos(ramp_angle)
                lon = CENTER_LON + r_o2 * math.sin(ramp_angle)
                lat, lon = clamp_to_pit(lat, lon)
                alt_k = alt + (next_alt - alt) * frac
                waypoints.append({"lat": round(lat, 6), "lon": round(lon, 6),
                                   "alt": round(alt_k, 1)})

        current_angle = ramp_angle

    waypoints.append({"lat": round(exc_lat, 6), "lon": round(exc_lon, 6),
                       "alt": round(exc_alt, 1)})
    return waypoints


def _segment_length_m(a: dict, b: dict) -> float:
    """Real-world distance between two waypoints, in metres (flat-earth approx)."""
    dlat = (b["lat"] - a["lat"]) * 111_000
    dlon = (b["lon"] - a["lon"]) * 83_000
    dalt = b["alt"] - a["alt"]
    return math.sqrt(dlat * dlat + dlon * dlon + dalt * dalt)


def cumulative_distances(waypoints: list) -> list:
    """Cumulative real-world distance (m) at each waypoint; cumulative[0] == 0."""
    cum = [0.0]
    for i in range(1, len(waypoints)):
        cum.append(cum[-1] + _segment_length_m(waypoints[i - 1], waypoints[i]))
    return cum


def path_length_km(waypoints: list, cumulative: list | None = None) -> float:
    """Total real-world length of a waypoint path, in km."""
    cum = cumulative if cumulative is not None else cumulative_distances(waypoints)
    return (cum[-1] if cum else 0.0) / 1000.0


def interpolate_waypoints(waypoints, t: float, cumulative: list | None = None):
    """
    Position at fraction `t` (0..1) of the path, by REAL DISTANCE travelled —
    not by waypoint index. Waypoints are not evenly spaced in real distance
    (tight arcs deep in the pit vs. long straight rim-to-dump runs), so
    index-based interpolation made vehicles crawl on some legs and jump
    hundreds of metres per tick on others despite a constant progress rate.
    """
    n = len(waypoints)
    if n == 0:
        return {"lat": CENTER_LAT, "lon": CENTER_LON, "alt": 0.0}
    t = max(0.0, min(1.0, t))
    if n == 1:
        return waypoints[0]

    cum = cumulative if cumulative is not None else cumulative_distances(waypoints)
    total = cum[-1]
    if t <= 0.0 or total <= 0:
        return waypoints[0]
    if t >= 1.0:
        return waypoints[-1]

    target = t * total
    lo, hi = 0, n - 1
    while lo < hi - 1:
        mid = (lo + hi) // 2
        if cum[mid] <= target:
            lo = mid
        else:
            hi = mid

    a, b = waypoints[lo], waypoints[hi]
    seg_len = cum[hi] - cum[lo]
    frac = (target - cum[lo]) / seg_len if seg_len > 0 else 0.0
    return {
        "lat": a["lat"] + (b["lat"] - a["lat"]) * frac,
        "lon": a["lon"] + (b["lon"] - a["lon"]) * frac,
        "alt": a["alt"] + (b["alt"] - a["alt"]) * frac,
    }

def generate_terrain_polygons():
    """
    Generates synthetic concentric polygons simulating an open-pit mine (terraces).
    Returns a list of polygons compatible with deck.gl PolygonLayer.
    """
    polygons = []
    
    # We generate from top (surface) to bottom.
    # To avoid overlapping issues where a higher solid polygon hides a lower one,
    # we can generate them as "rings" (a polygon with a hole), OR
    # just sort them properly and let deck.gl handle Z-buffer (SolidPolygonLayer does this automatically).
    # Z-buffer will correctly show the "hole" if the inner polygons have lower elevation.
    
    for step in range(STEPS):
        # Elevation goes from 0 down to -600
        elevation = -(step * STEP_HEIGHT)
        
        # Radius shrinks as we go deeper
        shrink_factor = 1.0 - (step / (STEPS + 2))  # don't shrink to 0 at the bottom
        r_lat = MAX_R_LAT * shrink_factor
        r_lon = MAX_R_LON * shrink_factor
        
        # Generate the boundary points for the polygon (ellipse)
        path = []
        num_points = 64
        for i in range(num_points):
            angle = 2 * math.pi * i / num_points
            lat = CENTER_LAT + r_lat * math.cos(angle)
            lon = CENTER_LON + r_lon * math.sin(angle)
            # Add some noise to make it look like a real mine, not a perfect ellipse
            noise_lon = math.sin(angle * 5) * 0.0005
            noise_lat = math.cos(angle * 4) * 0.0005
            path.append([lon + noise_lon, lat + noise_lat])
            
        polygons.append({
            "step": step,
            "elevation": elevation,
            "polygon": path,
            "color": [
                int(200 - (step * 10)),  # R
                int(160 - (step * 8)),   # G
                int(120 - (step * 6))    # B
            ]
        })
        
    return polygons

def get_vehicle_altitude(lat, lon):
    """
    Given a lat/lon, find the approximate elevation based on the terrain.
    This simulates vehicles driving on the terraced benches.
    """
    # Simple distance heuristic from center to determine which step it is on
    d_lat = lat - CENTER_LAT
    d_lon = lon - CENTER_LON
    
    # Normalize distance to max radius
    dist_sq = (d_lat / MAX_R_LAT)**2 + (d_lon / MAX_R_LON)**2
    dist = math.sqrt(dist_sq)
    
    if dist >= 1.0:
        return 0  # Surface
        
    # dist = 0 is center (bottom), dist = 1 is surface
    # shrink_factor was 1.0 at step 0, and (2/(STEPS+2)) at the bottom.
    step = int((1.0 - dist) * (STEPS + 2))
    step = max(0, min(STEPS - 1, step))
    
    return -(step * STEP_HEIGHT)
