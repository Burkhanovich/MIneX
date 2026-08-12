import urllib.request, json

url = "http://localhost:8000/api/v1/gps/positions"
data = json.loads(urllib.request.urlopen(url).read())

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
