import json
import math
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.dont_write_bytecode = True
from simpilot import plan, store
from sim import offset

LOWI = (47.2602, 11.3440)


def airport(length=2000.0):
    """Innsbruck as the simulator would describe it, simplified."""
    return {"icao": "LOWI", "LATITUDE": LOWI[0], "LONGITUDE": LOWI[1], "ALTITUDE": 581.0,
            "RUNWAY": [{"LATITUDE": LOWI[0], "LONGITUDE": LOWI[1], "ALTITUDE": 581.0, "HEADING": 82.0, "LENGTH": length, "WIDTH": 45.0,
                        "SLOPE": 0.0, "SURFACE": 4, "PRIMARY_NUMBER": 8, "PRIMARY_DESIGNATOR": 0, "SECONDARY_NUMBER": 26, "SECONDARY_DESIGNATOR": 0}],
            "TAXI_POINT": [], "TAXI_PARKING": [], "TAXI_PATH": []}


def hill(lat, lon):
    """A valley floor at 600 m with a 1,200 m saddle in the north-west."""
    d = math.hypot((lat - 47.33) * 111, (lon - 11.19) * 75)
    return 575 + 625 * math.exp(-(d / 5) ** 2)


def hills(points):
    return [round(hill(a, b), 1) for a, b in points]


TAKES = ["epic-lead-in", "epic-pull-back", "epic-wide-orbit", "side-arc", "epic-silhouette", "epic-fly-through", "epic-top-down",
         "tail-chase", "epic-swoop", "high-orbit", "epic-flypast", "air-flyby", "epic-corkscrew", "low-hang"]


def scenario():
    """A complete scenario, as the app writes it."""
    s = store.blank()
    s.update(slug="out-through-seefeld", project="out/media/x", pilot="out/media/x/pilot", premise="A Skyhawk looks for the low way out of the Inn valley.",
             title="Cessna Skyhawk G1000 Asobo", hook="The aircraft, tiny against the ridge", place={"name": "Innsbruck", "lat": LOWI[0], "lon": LOWI[1]},
             axes={"terrain": "alps", "light": "golden hour", "weather": "few clouds", "story": "an escape", "season": "autumn"},
             date="2026-09-20", start={"at": "runway", "airport": "LOWI", "runway": "26"},
             weather={"clouds": [{"bottom_m": 2500, "top_m": 3200, "cover": 0.2, "density": 0.8}], "wind": {"from": 250, "kt": 5}, "temp_c": 15, "haze": 1.0},
             shorts=[{"question": "Can it clear the saddle?", "answer": "Yes, with room", "shots": ["s6"]}, {"question": "How low is final?", "answer": "This low", "shots": ["s14"]}])
    s["legs"] = [{"do": "takeoff", "airport": "LOWI", "runway": "26"},
                 {"do": "route", "points": [{"lat": 47.262, "lon": 11.20, "alt_ft": 3700, "kt": 100, "name": "Zirl"},
                                            {"lat": 47.33, "lon": 11.17, "alt_ft": 5000, "kt": 100, "name": "Seefeld"},
                                            {"lat": 47.32, "lon": 11.10, "alt_ft": 5200, "kt": 100, "name": "Moesern"},
                                            {"lat": 47.295, "lon": 11.02, "alt_ft": 4400, "kt": 100, "name": "Telfs"}]},
                 {"do": "land", "airport": "LOWI", "runway": "08"}]
    cues = [("flaps-up", 2), ("flaps-up", 22), ("flaps-up", 44), ("wp-Zirl", 2), ("wp-Zirl", 22), ("wp-Zirl", 50), ("wp-Zirl", 72), ("wp-Zirl", 95),
            ("wp-Seefeld", 25), ("wp-Moesern", 2), ("wp-Moesern", 28), ("wp-Moesern", 50), ("wp-Telfs", 2), ("wp-Telfs", 24)]
    s["shots"] = [{"name": f"s{i + 1}", "take": t, "cue": c, "delaySec": d, "stable": True} for i, (t, (c, d)) in enumerate(zip(TAKES, cues))]
    for n, b in enumerate(s["story"]["beats"]):
        b["viewer"] = "something"
        b["shots"] = [f"s{i + 1}" for i in range(14) if i * 5 // 14 == n]
    s["story"].update(question="Is there a way out without climbing over the mountains?", answer="Yes: the Seefeld saddle.")
    return s


def takes():
    from simpilot import server, skill
    base = {k: {"title": k, "description": "", "sec": sec, "source": "Shot Director", "when": {"onGround": w == "ground"} if w else {}}
            for k, (sec, w) in server.PRESETS.items()}
    return {**base, **plan.load_takes([("built in", os.path.join(skill.find(), "takes"))])}


def assess(s, known=True, heights=hills, past=()):
    return plan.assess(s, takes(), lambda icao: airport() if known and icao == "LOWI" else None, heights, past)


def codes(r):
    return [p["code"] for p in r["problems"]]
