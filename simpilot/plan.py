"""Works out a scenario before it is flown, for the app: when each leg, cue and shot happens, how high
the aircraft really gets, and what would go wrong. No simulator needed. It adds to `scenario.py check`,
which stays the judge of whether a scenario can be flown.

Distances and rates come from the aircraft profile. Wind, turns and traffic are left out, so times are
estimates.
"""
import difflib
import math
import os
import re
import sys

from . import skill, takes as moves

sys.path.insert(0, os.path.join(skill.find(), "scripts"))  # the skill's own code: one source of truth
import pilot as P
import scenario as SC
from sim import FT, KT, SimError, along, bearing_dist, runway_ends, track_error, wrap180

STEP = 700  # metres between terrain samples
CLEAN_M = 90  # the pilot raises the flaps at this height above the runway
LATE = 2.0  # the director skips a shot whose moment is this many seconds gone
NEEDED = {"taxi": ("airport", "to"), "takeoff": ("airport", "runway"), "route": ("points",),
          "circuit": ("airport", "runway"), "hold": ("sec",), "orbit": ("lat", "lon", "radius_m"),
          "land": ("airport", "runway")}
KEYS = ("slug", "premise", "title", "aircraft", "place", "axes", "start", "legs", "shots", "hook", "shorts", "story")


def number(x):
    return isinstance(x, (int, float)) and not isinstance(x, bool) and math.isfinite(x)


def problem(code, at, message, t=None):
    return {"code": code, "at": at, "message": message, "t": t}


def leg_problems(legs):
    out = []
    for i, leg in enumerate(legs):
        do, at = leg.get("do"), f"legs[{i}]"
        if do not in NEEDED:
            out.append(problem("unknown-leg", at, f"Leg {i + 1} is of an unknown kind, {do!r}."))
            continue
        gaps = [k for k in NEEDED[do] if leg.get(k) in (None, "", [])]
        if leg.get("to") == "parking" and leg.get("index") is None:
            gaps.append("index")
        words = {"index": "stand number", "to": "destination", "points": "waypoints", "sec": "duration",
                 "lat": "latitude", "lon": "longitude", "radius_m": "radius"}
        if gaps:
            out.append(problem("incomplete-leg", at, f"Leg {i + 1} needs its {' and '.join(words.get(k, k) for k in gaps)}."))
        elif do == "route":
            for n, p in enumerate(leg["points"]):
                if not (number(p.get("lat")) and number(p.get("lon"))):
                    out.append(problem("incomplete-leg", f"{at}.points[{n}]", f"Waypoint {p.get('name', n)} has no position."))
        elif do in ("orbit", "hold") and not all(number(leg[k]) and (k in ("lat", "lon") or leg[k] > 0) for k in NEEDED[do]):
            out.append(problem("incomplete-leg", at, f"Leg {i + 1} has a value that is not a usable number."))
    return out


class Track:
    """The flight along time: samples of the path, and the moment of each cue."""

    def __init__(self, profile, runway):
        self.p, self.runway = profile, runway
        self.t, self.pos, self.alt, self.heading = 0.0, None, None, None
        self.samples, self.cues, self.legs, self.waypoints, self.bad, self.notes = [], [], [], [], [], []

    # Small moves -------------------------------------------------------------------------------------
    def speed(self, kt):
        """Metres per second: true airspeed grows about 2 % per 1,000 ft."""
        return max(kt, 20) * KT * (1 + 0.02 * (self.alt or 0) / FT / 1000)

    def cue(self, name, t=None):
        self.cues.append({"cue": name, "t": round(self.t if t is None else t, 1), "leg": len(self.legs)})

    def put(self, name, at, field=None, ground=False):
        self.samples.append({"t": self.t, "lat": self.pos[0], "lon": self.pos[1], "alt_m": self.alt, "name": name,
                             "at": at, "field_m": field, "on_ground": ground})

    def level(self, goal, sec):
        lim = self.p["limits"]
        self.alt += P.clamp(goal - self.alt, -lim["descent_ms"] * sec, lim["climb_ms"] * sec)

    def line(self, to, goal, kt, name, at, slope=True):
        """Straight to a point. The pilot follows a slope it can hold; else it goes at its best rate at
        once, so an impossible climb arrives low."""
        a, a_alt, t0, lim = self.pos, self.alt, self.t, self.p["limits"]
        course, length = bearing_dist(*a, *to)
        v = self.speed(kt)
        steady = slope and abs(goal - a_alt) / max(length, 1) * max(v, 20) < lim["climb_ms"] * 0.8
        n = max(1, math.ceil(length / STEP))
        for i in range(1, n + 1):
            if steady:
                self.alt = a_alt + (goal - a_alt) * i / n
            else:
                self.level(goal, length / n / v)
            self.pos, self.t = along(*a, course, length * i / n), t0 + length * i / n / v
            self.put(name, at)
        self.pos, self.heading = to, course
        if goal - self.alt > 15:
            need, best = (goal - a_alt) / max(length / v, 1) / FT * 60, lim["climb_ms"] / FT * 60
            self.bad.append(problem("climb", at, f"The climb to {name} needs {need:,.0f} ft/min and the aircraft makes {best:,.0f}. "
                                    f"It would get there at {self.alt / FT:,.0f} ft instead of {goal / FT:,.0f} ft.", self.t))

    def lost(self, what, at):
        self.notes.append(problem("terrain-unchecked", at, f"Not checked: {what}. Get the airport from the simulator to check it."))

    # Legs --------------------------------------------------------------------------------------------
    def start(self, start):
        if start.get("at") == "air" and all(number(start.get(k)) for k in ("lat", "lon", "alt_ft")):
            self.pos, self.alt = (start["lat"], start["lon"]), start["alt_ft"] * FT
            self.heading = start.get("heading", 0)
            self.put("start", "start")
        elif start.get("at") == "final":
            e = self.runway(start)
            if e:
                k = self.p["land"]
                m = start.get("metres", 6000)
                self.pos, self.heading = along(e["lat"], e["lon"], e["heading"], -m), e["heading"]
                self.alt = e["alt_ft"] * FT + self.p["cg_height_m"] + (m + k["aim_m"]) * math.tan(math.radians(k["glide_deg"]))
                self.put("start", "start", e["alt_ft"] * FT)
        elif start.get("at") == "runway":
            e = self.runway(start)
            if e:
                self.ground(e, "start", start.get("metres", 40))

    def ground(self, e, at, x):
        self.pos, self.alt = along(e["lat"], e["lon"], e["heading"], x), e["alt_ft"] * FT
        self.put("runway", at, self.alt, True)

    def fly(self, leg, i):
        t0 = self.t
        self.cue(f"{leg['do']}-start")
        getattr(self, "do_" + leg["do"])(leg, f"legs[{i}]")
        self.cue(f"{leg['do']}-end")
        self.legs.append({"i": i, "do": leg["do"], "t0": round(t0, 1), "t1": round(self.t, 1)})

    def do_taxi(self, leg, at):
        metres, here = None, self.pos
        a = self.airports.get(leg["airport"]) or {}
        if a.get("TAXI_PARKING"):
            try:
                if here is None and self.begin.get("at") == "parking" and not self.legs:
                    s = a["TAXI_PARKING"][self.begin["index"]]
                    here = (s["LAT"], s["LON"])
                if leg["to"] == "parking":
                    s = a["TAXI_PARKING"][leg["index"]]
                    goal = (s["LAT"], s["LON"])
                else:
                    e = self.runway({"airport": leg["airport"], "runway": leg["to"]})
                    goal = (e["lat"], e["lon"])
                way = [here, *P.taxi_route(a, here, goal)]
                metres = sum(bearing_dist(*p, *q)[1] for p, q in zip(way, way[1:]))
                self.pos = goal
            except (SimError, IndexError, KeyError, TypeError):
                pass
        kt = max(leg.get("kt", self.p["taxi"]["kt"]), 3)
        self.t += (metres if metres is not None else 900) / (kt * KT) + 10
        self.cue("parked" if leg["to"] == "parking" else "lineup")
        if self.pos and self.alt is not None:
            self.put("taxi", at, self.alt, True)

    def do_takeoff(self, leg, at):
        e, k = self.runway(leg), self.p["speeds"]
        if e:
            self.pos, self.alt, self.heading = along(e["lat"], e["lon"], e["heading"], 40), e["alt_ft"] * FT, e["heading"]
            self.put("runway", at, self.alt, True)
        self.t += 2.5
        self.cue("roll")
        self.t += k["rotate"] * KT / 1.6
        self.cue("rotate")
        self.t += 3
        self.cue("airborne")
        up, climb, t0 = leg.get("to_ft", 500) * FT, self.p["limits"]["climb_ms"], self.t
        if up > CLEAN_M:
            self.cue("flaps-up", t0 + CLEAN_M / climb)
        if not e:
            self.t += up / climb
            self.pos = None
            self.lost(f"the climb-out from {leg['airport']} {leg['runway']}", at)
            return
        field, run = e["alt_ft"] * FT, self.p["needs_m"]["takeoff"]
        self.pos = along(e["lat"], e["lon"], e["heading"], run)
        self.put("runway", at, field, True)
        v = self.speed(k["climb"])
        n = max(1, math.ceil(up / climb * v / 300))
        for i in range(1, n + 1):
            self.t, self.alt = t0 + up / climb * i / n, field + up * i / n
            self.pos = along(e["lat"], e["lon"], e["heading"], run + up / climb * v * i / n)
            self.put("climb-out", at, field)

    def do_route(self, leg, at, points=None):
        for n, p in enumerate(points or leg["points"]):
            name, to = str(p.get("name", n)), (p["lat"], p["lon"])
            here = at if points else f"{at}.points[{n}]"
            if self.pos is None:
                self.t += 120
                self.lost(f"the way to {name}", here)
                self.pos, self.alt = to, p.get("alt_ft", (self.alt or 0) / FT) * FT
                self.put(name, here)
            else:
                goal = p["alt_ft"] * FT if number(p.get("alt_ft")) else self.alt
                self.line(to, goal, p.get("kt", self.p["speeds"]["cruise"]), name, here)
            self.cue(f"wp-{name}")
            self.waypoints.append({"at": here, "name": name, "t": round(self.t, 1), "lat": to[0], "lon": to[1],
                                   "alt_ft": p.get("alt_ft", self.alt / FT), "real_ft": round(self.alt / FT), "edit": not points})

    def do_circuit(self, leg, at):
        e = self.runway(leg)
        if not e or self.pos is None:
            self.t += 240
            for n in ("crosswind", "downwind", "base"):
                self.cue(f"wp-{n}")
            self.pos = None
            self.lost(f"the circuit at {leg['airport']}", at)
            return
        stand_in = P.Pilot(self.p, [], lambda icao: self.airports[icao])
        turn = P.Circuit(stand_in, leg)  # the pilot's own corners
        turn.begin({"lat": self.pos[0], "lon": self.pos[1], "alt": self.alt})
        self.do_route(leg, at, turn.points)

    def do_hold(self, leg, at):
        heading = leg.get("heading", self.heading)
        if self.pos is None or heading is None:
            self.t += leg["sec"]
            self.pos = None
            self.lost("the straight and level leg", at)
            return
        kt, t0 = leg.get("kt", self.p["speeds"]["cruise"]), self.t
        goal = leg["alt_ft"] * FT if number(leg.get("alt_ft")) else self.alt
        self.line(along(*self.pos, heading, self.speed(kt) * leg["sec"]), goal, kt, "the straight leg", at, slope=False)
        self.t, self.heading = t0 + leg["sec"], heading

    def do_orbit(self, leg, at):
        c, r, kt = (leg["lat"], leg["lon"]), leg["radius_m"], leg.get("kt", self.p["speeds"]["cruise"])
        begin = 0.0
        if self.pos is None:
            self.lost("the way to the orbit", at)
            self.t += 120
            self.alt = leg.get("alt_ft", (self.alt or 0) / FT) * FT
            self.pos = along(*c, 0, r)
        else:
            goal = leg["alt_ft"] * FT if number(leg.get("alt_ft")) else self.alt
            begin = bearing_dist(*c, *self.pos)[0]
            self.line(along(*c, begin, r), goal, kt, "the orbit", at, slope=False)
        self.cue("orbit-joined")
        goal = leg["alt_ft"] * FT if number(leg.get("alt_ft")) else self.alt
        way, sweep, t0 = -1 if leg.get("dir", "left") == "left" else 1, 360 * leg.get("turns", 1), self.t
        length = math.radians(sweep) * r
        n = min(2000, max(8, math.ceil(length / STEP)))
        for i in range(1, n + 1):
            self.level(goal, length / n / self.speed(kt))
            self.t, self.pos = t0 + length * i / n / self.speed(kt), along(*c, begin + way * sweep * i / n, r)
            self.put("the orbit", at)
        self.heading = (begin + way * (sweep + 90)) % 360

    def do_land(self, leg, at):
        e, k, v = self.runway(leg), self.p["land"], self.p["speeds"]
        if not e:
            self.lost(f"the approach to {leg['airport']} {leg['runway']}", at)
            for name, sec in (("final", 60), ("final-500ft", 80), ("final-200ft", 25), ("threshold", 12), ("flare", 6), ("touchdown", 4)):
                self.t += sec
                self.cue(name)
        else:
            thr, field = (e["lat"], e["lon"]), e["alt_ft"] * FT
            slope = math.tan(math.radians(leg.get("glide_deg", k["glide_deg"])))
            aim, final = leg.get("aim_m", min(k["aim_m"], e["length_m"] * 0.2)), leg.get("final_m", k["final_m"])
            zero = field + self.p["cg_height_m"]
            top, fix = zero + final * slope, along(*thr, e["heading"], -(final + 900))
            if self.pos is None:
                self.lost(f"the way to the final of {leg['airport']} {leg['runway']}", at)
                self.t += 120
                self.pos, self.alt, self.heading = fix, top, e["heading"]
            x, right = track_error(thr, e["heading"], self.pos)
            dist = aim - x
            if not (dist > final * 0.6 and abs(right) < dist * 0.55 and abs(wrap180(e["heading"] - self.heading)) < 100):
                self.line(fix, top, v["pattern"], "the final", at, slope=False)
                x, right = -(final + 900), 0.0
            self.cue("final")
            begin, high, t0, seen = min(x, -1), max(top, self.alt), self.t, set()
            gs = self.speed(v["approach"])
            n = max(4, math.ceil(-begin / 150))
            for i in range(1, n + 1):
                x = begin * (1 - i / n)
                self.level(min(zero + (aim - x) * slope, high), -begin / n / gs)
                self.t, self.pos = t0 + -begin * i / n / gs, along(*thr, e["heading"], x, right * (1 - i / n))
                self.put("the final", at, field)
                for name, h in (("final-500ft", 152), ("final-200ft", 61)):
                    if name not in seen and self.alt - zero < h and aim - x < final * 0.75:
                        seen.add(name)
                        self.cue(name)
            self.cue("threshold")
            self.t += max(aim - k["flare_m"] / slope, 0) / gs
            self.cue("flare")
            self.t += 5
            self.cue("touchdown")
            self.ground(e, at, aim)
        stop = leg.get("stop", True)
        self.t += max(v["approach"] - (0 if stop else self.p["taxi"]["kt"]), 5) * KT / 2.0
        self.cue("stopped" if stop else "rolled-out")
        if e:
            self.ground(e, at, min(e["length_m"], aim + 500))


def guess_airport(icao, scenario, ground_m):
    """A stand-in for an airport the simulator was never asked about: the runway of the first leg that
    names one, centred on the scenario's place. Good enough to draw the flight, not to judge it."""
    place, start = scenario.get("place") or {}, scenario.get("start") or {}
    if icao != place.get("icao", start.get("airport")) or not (number(place.get("lat")) and number(place.get("lon"))):
        return None
    names = [start.get("runway")] if start.get("airport") == icao else []
    names += [leg.get("runway") or leg.get("to") for leg in scenario.get("legs", []) if leg.get("airport") == icao]
    idents = [m for m in (re.match(r"0*(\d{1,2})[LRC]?$", str(n or "").upper()) for n in names) if m and 1 <= int(m.group(1)) <= 36]
    if not idents:
        return None
    first = int(idents[0].group(1))
    side = {"": 0, "L": 1, "R": 2, "C": 3}
    runways, done = [], set()
    for m in idents:
        n = int(m.group(1))
        letter = m.group(0)[-1] if m.group(0)[-1] in "LRC" else ""
        other = {"L": "R", "R": "L"}.get(letter, letter)
        back = (n + 17) % 36 + 1
        if (n, letter) in done:
            continue
        done |= {(n, letter), (back, other)}
        runways.append({"LATITUDE": place["lat"], "LONGITUDE": place["lon"], "ALTITUDE": ground_m or 0.0, "HEADING": n * 10.0,
                        "LENGTH": 1500.0, "WIDTH": 30.0, "SLOPE": 0.0, "SURFACE": 4, "PRIMARY_NUMBER": n,
                        "PRIMARY_DESIGNATOR": side[letter], "SECONDARY_NUMBER": back, "SECONDARY_DESIGNATOR": side[other]})
    return {"icao": icao, "guess": True, "first": first, "RUNWAY": runways, "TAXI_PARKING": [], "TAXI_POINT": [], "TAXI_PATH": []}


def fly_track(scenario, profile, airports):
    def runway(leg):
        want = str(leg.get("runway", "")).upper().lstrip("0")
        a = airports.get(leg.get("airport"))
        return next((e for e in runway_ends(a) if e["id"].lstrip("0") == want), None) if a and want else None

    track = Track(profile, runway)
    track.airports, track.begin = airports, scenario.get("start") or {}
    track.start(track.begin)
    for i, leg in enumerate(scenario["legs"]):
        track.fly(leg, i)
    track.cue("plan-end")
    return track


def terrain_problems(samples, heights, profile):
    """Too close to the ground, once per place. Beside a runway, half the height above the field is
    enough, and the last 30 m are not judged: take-off and final are low on purpose.

    `t` is the worst moment, and `spans` every stretch that is too low, as [from, to] in seconds. A stretch
    reaches halfway to the samples beside it that are high enough: where exactly it ends is not known."""
    floor, worst = profile["limits"]["min_agl_m"] + 40, {}  # the height data is coarse, as in scenario.py
    spans, last = {}, None  # last: the number and the place of the sample before, when it was too low
    for i, (s, ground) in enumerate(zip(samples, heights)):
        need = floor
        if ground is None or s["on_ground"]:
            continue
        if s["field_m"] is not None:
            above = s["alt_m"] - s["field_m"]
            if above < 30:
                continue
            need = min(floor, above / 2)
        clear, key = s["alt_m"] - ground, (s["at"], s["name"])
        if clear >= need:
            continue
        if clear - need < worst.get(key, (0,))[0]:
            worst[key] = (clear - need, clear, need, s["t"])
        before, after = samples[max(i - 1, 0)]["t"], samples[min(i + 1, len(samples) - 1)]["t"]
        end = round((s["t"] + after) / 2, 1)
        if last == (i - 1, key):
            spans[key][-1][1] = end
        else:
            spans.setdefault(key, []).append([round((before + s["t"]) / 2, 1), end])
        last = (i, key)
    return [{**problem("terrain", at, f"Near {name}, the path is {f'{-clear:.0f} m below the ground' if clear < 0 else f'only {clear:.0f} m above the ground'}. "
                    f"It needs {need:.0f} m.", t), "spans": spans[at, name]} for (at, name), (_, clear, need, t) in worst.items()]


def shot_times(scenario, track, takes, profile):
    """Plays the shot list as director.py does: in order, one camera, each shot waiting for its cue."""
    out, bad, free, total = [], [], float(scenario.get("leadSec", 3)), track.t
    first = {}
    for c in track.cues:
        first.setdefault(c["cue"], c["t"])
    moments = sorted((s["t"], s["on_ground"]) for s in track.samples)
    gap = float(scenario.get("gapSec", 3))
    for i, s in enumerate(scenario["shots"]):
        at, cue, name = f"shots[{i}]", s.get("cue"), s.get("name") or f"shot {i + 1}"
        take = takes.get(s.get("take"))
        hold = float(s["holdSec"]) if number(s.get("holdSec")) else None
        sec = s.get("sec") if "head" in s else moves.length(take["take"], hold) if take else None
        sec = float(sec) if number(sec) else 12.0
        delay = float(s["delaySec"]) if number(s.get("delaySec")) else 0.0
        row = {"want": None, "t0": None, "t1": None, "sec": sec, "why": None}
        out.append(row)
        if s.get("take") and take is None:
            bad.append(problem("unknown-take", at, f"{name} uses the camera move {s['take']!r}, which was not found."))
        elif take and "head" not in s and moves.command_size(take["take"], **{k: s[k] for k in ("holdSec", "maxDistanceM") if k in s}) >= moves.AREA:
            bad.append(problem("take-too-large", at, f"{name} uses {take['title']}, which is too long to be sent to Shot Director: filming would not start. Choose another camera move."))
        elif not s.get("take") and "head" not in s:
            bad.append(problem("no-camera", at, f"{name} has no camera move yet."))
        if "head" in s and not profile.get("seat"):
            bad.append(problem("no-seat", at, f"{name} films from the pilot's seat, but this aircraft's seat position is not known yet."))
        if cue is not None and cue not in first:
            if cue == "go-around" or cue == "stopping" or str(cue).startswith("abort-"):
                row["why"] = "maybe"
                continue
            near = difflib.get_close_matches(str(cue), list(first), 1, 0.5)
            bad.append(problem("unknown-cue", at, f"{name} waits for {cue!r}, which this flight never sends."
                               + (f" Did you mean {near[0]!r}?" if near else "")))
            row["why"] = "never"
            free = max(free, total)  # it holds up everything after it
            continue
        if cue is None:
            begin = row["want"] = free
        else:
            past = [c["t"] for c in track.cues if c["cue"] == cue and c["t"] <= free]
            begin = (past[-1] if past else first[cue]) + delay
            row["want"] = begin
            if not past and first[cue] - free > s.get("maxWaitSec", 600):
                bad.append(problem("gives-up", at, f"{name} would wait {(first[cue] - free) / 60:.0f} min for its moment and give up. "
                                   "Raise its longest wait.", first[cue]))
                row["why"] = "gives-up"
                free += s.get("maxWaitSec", 600)
                continue
            if begin < free - LATE:
                other = next((scenario["shots"][j].get("name") or f"shot {j + 1}" for j in range(i - 1, -1, -1) if out[j]["t0"] is not None), None)
                bad.append(problem("too-late", at, f"{name} would be skipped: its moment is {free - begin:.0f} s before the camera is free"
                                   + (f" after {other}." if other else "."), begin))
                row["why"] = "too-late"
                continue
            begin = max(begin, free)
        row["t0"], row["t1"] = round(begin, 1), round(begin + sec, 1)
        when = (take or {}).get("when") or {}
        if "onGround" in when and moments:
            # Lift-off and touchdown lie between samples: allow a few seconds.
            near = {g for t, g in moments if abs(t - begin) <= 6} or {([g for t, g in moments if t <= begin] or [moments[0][1]])[-1]}
            if when["onGround"] not in near and not s.get("waitWhen"):
                bad.append(problem("wrong-moment", at, f"{name} would be skipped: {s['take']} only works "
                                   f"{'on the ground' if when['onGround'] else 'in the air'}.", begin))
        if begin > total + 1:
            bad.append(problem("after-end", at, f"{name} starts after the flight has ended.", total))
        free = begin + sec + gap
    return out, bad


def script_checks(scenario, past):
    """The rules of scenario.py that need no simulator and no network, in its own words."""
    names = {s.get("name"): i for i, s in enumerate(scenario["shots"])}
    beats = {b.get("beat"): i for i, b in enumerate((scenario.get("story") or {}).get("beats") or [])}
    out = []
    for text in SC.story_problems(scenario):
        words = re.findall(r"'([^']+)'", text)
        at = "story"
        if text.startswith("shot ") and words and words[0] in names:
            at = f"shots[{names[words[0]]}]"
        elif text.startswith("beat ") and words and words[0] in beats:
            at = f"story.beats[{beats[words[0]]}]"
        out.append(problem("story", at, text))
    out += [problem("shots", "shots", t) for t in SC.shot_problems(scenario)]
    if hasattr(SC, "sound_problems"):  # a skill from before it asked for sounds has none
        ids = {s["id"]: i for i, s in enumerate(scenario.get("sounds") or []) if isinstance(s.get("id"), str)}
        for text in SC.sound_problems(scenario):
            words = re.findall(r"^sound '([^']+)'", text)
            out.append(problem("sounds", f"sounds[{ids[words[0]]}]" if words and words[0] in ids else "sounds", text[0].upper() + text[1:] + "."))
    for a in SC.AXES:
        if not (scenario.get("axes") or {}).get(a):
            out.append(problem("axes", f"axes.{a}", f"Say what the {a} is, so that the next scenario can differ."))
    if len(scenario.get("shorts") or []) < 2:
        out.append(problem("shorts", "shorts", "Plan at least two Shorts."))
    for k in ("premise", "hook", "title", "aircraft"):
        if not scenario.get(k):
            word = {"title": "aircraft title", "aircraft": "aircraft profile"}.get(k, k)
            out.append(problem("missing", k, f"The {word} is empty."))
    place = scenario.get("place") or {}
    if not (number(place.get("lat")) and number(place.get("lon"))):
        out.append(problem("missing", "place", "Choose the place."))
    else:
        try:
            out += [problem("repeats", "axes", t) for t in SC.too_close({**scenario, "axes": scenario.get("axes") or {}}, past)]
        except (KeyError, TypeError):
            pass  # an old line of the history without a place or axes
    seen = set()
    for i, s in enumerate(scenario["shots"]):
        if not s.get("name") or s["name"] in seen:
            out.append(problem("shot-name", f"shots[{i}]", f"Shot {i + 1} needs a name of its own."))
        seen.add(s.get("name"))
    return out


def shape_error(sc):
    """Why this can't be edited at all; None when it can."""
    if not isinstance(sc, dict):
        return "it is not a JSON object"
    for k, kind in (("legs", list), ("shots", list), ("start", dict), ("place", dict), ("axes", dict), ("story", dict), ("shorts", list), ("sounds", list)):
        if k in sc and not isinstance(sc[k], kind):
            return f"{k!r} should be {'a list' if kind is list else 'an object'}"
    for k in ("legs", "shots", "sounds"):
        if not all(isinstance(x, dict) for x in sc.get(k, [])):
            return f"{k!r} should hold objects only"
    beats = (sc.get("story") or {}).get("beats") or []
    if not isinstance(beats, list) or not all(isinstance(b, dict) and isinstance(b.get("shots", []), list) for b in beats):
        return "'story.beats' should be a list of beats with their shots"
    if any(leg.get("do") == "route" and not (isinstance(leg.get("points", []), list) and all(isinstance(p, dict) for p in leg.get("points", [])))
           for leg in sc.get("legs", [])):
        return "a route's 'points' should be a list of waypoints"
    return None


def assess(scenario, takes, airports, heights, past=()):
    """Everything the timeline shows. `airports(icao)` → data or None; `heights(points)` → metres or
    None each. Never raises on an unfinished scenario: what is missing becomes a problem."""
    sc = {**scenario, "legs": scenario.get("legs") or [], "shots": scenario.get("shots") or []}
    problems, notes = script_checks(sc, list(past)), []
    empty = {"seconds": 0, "samples": [], "legs": [], "cues": [], "waypoints": [], "shots": [], "runways": [], "pending": False}
    try:
        profile = P.load_profile(str(sc.get("aircraft") or ""))
    except (OSError, ValueError):
        if sc.get("aircraft"):
            problems.append(problem("no-profile", "aircraft", f"There is no aircraft profile {sc['aircraft']!r}."))
        return {**empty, "problems": problems, "notes": notes}
    if not profile.get("tested"):
        notes.append(problem("untested", "aircraft", f"The {profile['name']} profile has not been flown live yet. Rehearse each phase before filming."))
    broken = leg_problems(sc["legs"])
    if broken or not sc["legs"]:
        problems += broken or [problem("no-legs", "legs", "Add the first leg of the flight.")]
        return {**empty, "problems": problems, "notes": notes}

    known, place, floating = {}, sc.get("place") or {}, False
    wanted = {x.get("airport") for x in [sc.get("start") or {}, *sc["legs"]]} - {None, ""}
    for icao in sorted(wanted):
        a = airports(icao)
        if a is None:
            ground = heights([(place["lat"], place["lon"])])[0] if number(place.get("lat")) and number(place.get("lon")) else None
            a = guess_airport(icao, sc, ground)
            floating = floating or bool(a and ground is None)  # at sea level until its height comes: every climb looks too steep
            notes.append(problem("airport-guess" if a else "airport-unknown", "legs",
                                 f"{icao}: " + ("its runway is estimated from the place and its number" if a else "its runways are not known yet")
                                 + ". Get it from the simulator for the real one."))
        if a:
            known[icao] = a
    for at, leg in [("start", sc.get("start") or {})] + [(f"legs[{i}]", g) for i, g in enumerate(sc["legs"])]:
        a = known.get(leg.get("airport"))
        rwy = leg.get("runway") or (leg.get("to") if leg.get("to") != "parking" else None)
        if not a or a.get("guess") or not rwy:
            continue
        ends = {e["id"].lstrip("0"): e for e in runway_ends(a)}
        e = ends.get(str(rwy).upper().lstrip("0"))
        need = profile["needs_m"].get({"takeoff": "takeoff", "land": "land"}.get(leg.get("do")), 0)
        if not e:
            problems.append(problem("no-runway", at, f"{leg['airport']} has no runway {rwy}. It has {', '.join(sorted(ends))}."))
        elif e["length_m"] < need:
            problems.append(problem("runway-short", at, f"{leg['airport']} {rwy} is {e['length_m']:.0f} m long. The aircraft needs {need} m."))
        elif e["water"]:
            problems.append(problem("water-runway", at, f"{leg['airport']} {rwy} is water."))
    try:
        track = fly_track(sc, profile, known)
    except (KeyError, TypeError, ValueError, ZeroDivisionError, OverflowError) as e:
        problems.append(problem("legs", "legs", f"The flight can't be worked out: a leg has a wrong value ({type(e).__name__}: {e})."))
        return {**empty, "problems": problems, "notes": notes}
    ground = heights([(s["lat"], s["lon"]) for s in track.samples])
    shots, bad = shot_times(sc, track, takes, profile)
    guessed = {f"legs[{i}]" for i, leg in enumerate(sc["legs"]) if (known.get(leg.get("airport")) or {}).get("guess")}
    terrain = terrain_problems(track.samples, ground, profile)
    problems += [x for x in terrain if x["at"] not in guessed] + [x for x in track.bad if not (floating and x["code"] == "climb")] + bad
    notes += track.notes + [{**x, "message": x["message"] + " The runway is only estimated."} for x in terrain if x["at"] in guessed]
    missing = sum(g is None for g in ground) + floating
    samples = [{"t": round(s["t"], 1), "lat": round(s["lat"], 5), "lon": round(s["lon"], 5), "alt_ft": round(s["alt_m"] / FT),
                "ground_ft": None if g is None else round(g / FT), "at": s["at"]} for s, g in zip(track.samples, ground)]
    lines = [{"airport": k, "id": e["id"], "a": [e["lat"], e["lon"]], "b": list(along(e["lat"], e["lon"], e["heading"], e["length_m"])),
              "guess": bool(a.get("guess"))} for k, a in known.items() for e in runway_ends(a)[::2]]
    return {"seconds": round(track.t, 1), "samples": samples, "legs": track.legs, "cues": track.cues, "waypoints": track.waypoints,
            "shots": shots, "runways": lines, "pending": missing > 0, "problems": problems, "notes": notes}
