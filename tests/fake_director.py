"""Stands in for the studio skill's director.py in the tests: no simulator. FAKE_END says how the take ends."""
import json
import os
import sys
import time

plan = json.load(open(sys.argv[1], encoding="utf-8"))
shot, end = plan["shots"][0], os.environ.get("FAKE_END", "finished")
at = lambda *p: os.path.join(plan["project"], *p)
if end == "no simulator":
    sys.exit("SimConnect_Open failed: is MSFS running?")
take = json.load(open(at("takes", shot["take"] + ".json"), encoding="utf-8"))
os.makedirs(at("raw"), exist_ok=True)
os.makedirs(at("logs"), exist_ok=True)
out = open(at("logs", plan["name"] + ".shots.jsonl"), "a", encoding="utf-8")
print("    1.0", shot["name"], "waiting for", json.dumps(take["when"]), flush=True)
try:
    while end == "wait":
        time.sleep(0.02)
    out.write(json.dumps({"name": shot["name"], "take": take["id"], "aircraft": "Test Skyhawk", "t0": 2.0, "t1": 12.0, "reason": end}) + "\n")
except KeyboardInterrupt:
    print("    2.0 interrupted: take stopped", flush=True)
finally:
    out.close()
    with open(at("raw", plan["name"] + ".mp4"), "wb") as f:
        f.write(b"video")
