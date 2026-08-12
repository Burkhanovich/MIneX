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
