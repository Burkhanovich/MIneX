import urllib.request, json

BASE = "http://localhost:8000/api/v1"

login_req = urllib.request.Request(
    f"{BASE}/auth/login",
    data=json.dumps({"username": "admin", "password": "admin123"}).encode(),
    headers={"Content-Type": "application/json"},
)
token = json.loads(urllib.request.urlopen(login_req).read())["access_token"]

req = urllib.request.Request(f"{BASE}/gps/positions", headers={"Authorization": f"Bearer {token}"})
data = json.loads(urllib.request.urlopen(req).read())

print("Truck Status & Dispatch Verification")
print("=" * 50)
for v in data["positions"]:
    vid  = v["vehicle_id"]
    st   = v["status"]
    prog = round(v["path_progress"], 3)
    spd  = v["speed_kmh"]
    # Derive expected color from status
    color = {"empty": "BLUE", "full": "GREEN", "loading": "AMBER"}.get(st, "?")
    print(f"T{vid:02d}: {st:<8} | prog={prog:.3f} | spd={spd:5.1f} | color={color}")

print()
# Verify no truck is IDLE (bo'sh turib qolmagan)
idle = [v for v in data["positions"] if v["status"] == "idle"]
moving = [v for v in data["positions"] if v["speed_kmh"] > 0]
print(f"Idle trucks (should be 0): {len(idle)}")
print(f"Moving trucks: {len(moving)} / {len(data['positions'])}")
