"""Ideas inside the planner: Claude proposes changes to the scenario as data, the app tries each one and shows its effect.

One small request each: no tools, no session, no project files, so it costs little and can change nothing by itself.
"""
import ast
import copy
import json
import os
import re
import threading
import time

from . import claude, plan, skill, store, takes
from .store import Refused

STORY, SHOTS, ROUTE = ("story", "premise", "hook", "shorts", "axes"), ("shots", "story", "shorts", "sounds"), ("legs", "shots", "story", "sounds")
SCENE = ("date", "time", "weather", "axes", "title", "aircraft", "start")
KINDS = {  # kind: (what it may change, how many proposals, what is asked)
    "story": (STORY, 3, "Propose three different stories for this flight, each with question, answer, premise, hook, all five beats and two Shorts. Keep the shots the "
                        "scenario has, and spread them over the beats."),
    "sharpen": (STORY, 1, "Sharpen this story: keep its idea, make the question more gripping, the answer the last image answers, each beat's `viewer` concrete, and "
                          "two Shorts with their own question and answer."),
    "scene": (SCENE, 3, "Propose three different looks for this flight: date, time of day and weather that serve its story and can be flown safely."),
    "route": (ROUTE, 3, "Propose three different flights (`legs`) for this place and story, from take-off to landing, low beside something big, but clear of the terrain and "
                        "within the aircraft's climb rate. Keep waypoint names that shots use as cues, or change those shots' cues with them."),
    "shots": (SHOTS, 1, "Plan all the shots for this flight and story: at least 14 different takes, 5 of them `epic-*`, at most a third from the cockpit, each with a cue the "
                        "flight gives, in filming order, no two at the same time (a shot needs its length plus 6 s), the scale changing at every shot. Assign every shot to a beat."),
    "shot": (SHOTS, 3, "Propose three different ideas for this one shot, `{target}`: another take, moment or cockpit view that tells its part of the story better. "
                       "Change nothing else, except its name where it is used."),
    "fix": (None, 2, "Fix the problems listed, with the smallest changes that keep the story. Two ways to do it, the second only if it is really different."),
    "critic": (None, 4, "Be a demanding viewer and film editor. Find what would make people leave this video, the worst first: at most four weaknesses. Each proposal is one "
                        "weakness: its title names it, `text` says what the viewer feels and what the change does, and its changes repair it."),
}
CHANGE = {"type": "object", "additionalProperties": False, "required": ["op", "path", "json"], "properties": {
    "op": {"enum": ["set", "insert", "remove"]}, "path": {"type": "string"}, "json": {"type": "string"}}}
PROPOSALS = {"type": "object", "additionalProperties": False, "required": ["proposals"], "properties": {"proposals": {"type": "array", "items": {
    "type": "object", "additionalProperties": False, "required": ["title", "text", "changes"],
    "properties": {"title": {"type": "string"}, "text": {"type": "string"}, "changes": {"type": "array", "items": CHANGE}}}}}}
CONCEPT = {k: {"type": "string"} for k in ("title", "pitch", "question", "answer", "place", "airport", "aircraft", "light", "different")}
CONCEPTS = {"type": "object", "additionalProperties": False, "required": ["concepts"], "properties": {"concepts": {"type": "array", "items": {
    "type": "object", "additionalProperties": False, "required": list(CONCEPT), "properties": CONCEPT}}}}
MOVE = {"title": {"type": "string"}, "description": {"type": "string"}, "text": {"type": "string"}, "large": {"type": "boolean"}, "json": {"type": "string"}}
MOVES = {"type": "object", "additionalProperties": False, "required": ["moves"], "properties": {"moves": {"type": "array", "items": {
    "type": "object", "additionalProperties": False, "required": list(MOVE), "properties": MOVE}}}}
FORMAT = """A take is a camera move of the Shot Director add-on, in metres in the aircraft's frame from its reference point: x right, y up, z ahead. The frame follows the aircraft and its heading but
stays level. Angles are degrees: 0 ahead of the nose, 90 the right wing, 180 behind, and a full turn may go past 360. A take is one shot, or up to 64 played one after the other: that is a sequence.
Kinds of shot, each with `durationSec` (0.5 to 600):
- {"kind":"orbit","durationSec":20,"radius":40,"height":6,"fromDeg":200,"toDeg":340}: an arc round the aircraft.
- {"kind":"path","durationSec":14,"keys":[[x,y,z],...]}: a smooth line through 2 to 64 keys, evenly timed. "fromGround":true takes heights from the ground under the aircraft (only on the ground).
  "near":"engine1" (to engine4) keeps the keys and the look target in place about that engine.
- {"kind":"fixed","durationSec":10,"anchor":{"aheadSec":6,"side":-25,"up":2,"aboveGround":true}}: a camera left in the world while the aircraft passes; "ahead" in metres may stand for "aheadSec".
- {"kind":"view","durationSec":4,"view":{"type":"fixed","index":0,"role":"tail"}}: one of the aircraft's own views; roles: """ + ", ".join(takes.ROLES) + """.
All but view may have "ease" ("inOut" by default, "linear", "in", "out") and "look": {"kind":"target","point":[x,y,z],"leadSec":0} or {"kind":"direction","pitch":0,"heading":0}. No other key exists.
Make it good to watch: one clear idea, a camera that never stops dead or passes through the aircraft (stay outside its wings, body and propeller), a pace the eye can follow, never below the ground.
Two shots in a row meet at the same place for one flowing move, or cut to a really different angle. Up to 120 m out reads well; beyond that the aircraft is a speck, on purpose only.
Answer with `moves`. Each has a `title` (at most 5 words, not one that exists), a `description` of what the viewer sees, for the add-on's library (one sentence, at most 200 characters), a `text` of one or two plain
sentences for the user about why it works, `large` (true when the landscape is as much the subject as the aircraft), and `json`: the JSON text of {"when":{...},"shots":[...]}. `when` says where it makes sense:
"onGround" true or false, "minGroundSpeedKt", "maxGroundSpeedKt", or nothing. Add "holds":true only for still cameras that last as long as the player likes."""
HOW = """Answer with proposals. Each has a short `title`, a `text` of one or two plain sentences for a pilot who films (no code, no file terms), and `changes` to scenario.json:
`op` "set" replaces or adds a value, "insert" puts one into a list before that index ("-" is the end), "remove" takes one out. `path` is a JSON pointer such as
/legs/1/points/0/alt_ft. `json` is the new value written as JSON (empty for remove). Changes are applied in order, so indexes move after an insert or a remove: to rework a list,
set the whole list once. Change only: {roots}. The app checks every proposal against the terrain, the aircraft and the skill's rules, and shows the result."""


def head(name):
    with open(os.path.join(skill.find(), "scripts", name + ".py"), encoding="utf-8") as f:
        return ast.get_docstring(ast.parse(f.read())) or ""


def rules():
    with open(os.path.join(skill.find(), "references", "scenarios.md"), encoding="utf-8") as f:
        return f.read()


def apply(scenario, changes, roots=None):
    """The scenario with the changes made. Raises ValueError for one that can't be."""
    out = copy.deepcopy(scenario)
    for c in changes:
        parts = [p.replace("~1", "/").replace("~0", "~") for p in str(c["path"]).split("/")[1:]]
        if not parts or parts[0] in ("project", "pilot", "slug") or (roots and parts[0] not in roots):
            raise ValueError(f"it changes {c['path']}, which it was not asked to")
        value, at = json.loads(c["json"]) if c["op"] != "remove" else None, out
        for n, p in enumerate(parts[:-1]):
            if isinstance(at, list):
                at = at[index(p, len(at) - 1)]
            elif isinstance(at, dict):
                at = at.setdefault(p, [] if re.fullmatch(r"\d+|-", parts[n + 1]) else {})
            else:
                raise ValueError(f"{c['path']} is not there")
        last = parts[-1]
        if isinstance(at, list):
            if c["op"] == "insert" or last == "-":
                at.insert(len(at) if last == "-" else index(last, len(at)), value)
            elif c["op"] == "set":
                i = index(last, len(at))
                at[i:i + 1] = [value]
            else:
                del at[index(last, len(at) - 1)]
        elif isinstance(at, dict):
            if c["op"] == "remove":
                at.pop(last, None)
            else:
                at[last] = value
        else:
            raise ValueError(f"{c['path']} is not there")
    return out


def index(text, top):
    if not re.fullmatch(r"\d+", text) or int(text) > top:
        raise ValueError(f"place {text} is not in the list")
    return int(text)


class Ideas:
    def __init__(self, app):
        self.app, self.claude, self.lock = app, app.claude, threading.RLock()
        self.judged = {}  # by log: the camera moves Shot Director's own code refuses

    @property
    def folder(self):
        return os.path.join(self.claude.folder, "ideas")

    def running(self):
        return any(self.busy(r) for r in self.index())

    def index(self):
        try:
            with open(os.path.join(self.folder, "index.json"), encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return []

    def keep(self, rows):
        os.makedirs(self.folder, exist_ok=True)
        store.write_file(os.path.join(self.folder, "index.json"), json.dumps(rows, ensure_ascii=False).encode("utf-8"))

    def log(self, row):
        return os.path.join(self.folder, row["log"])

    def busy(self, row):
        return not row.get("stopped") and not claude.read_log(self.log(row))["result"] and claude.alive(row["pid"])

    def last(self, run):
        """The request to show for a run ("" for the front page), unless it was put away."""
        row = next((r for r in reversed(self.index()) if r["run"] == run), None)
        return row if row and not row.get("closed") else None

    def ask(self, run, kind, say="", scenario=None, target=None):
        say = str(say or "").strip()[:4000]
        with self.lock:
            now = self.last(run)
            if now and self.busy(now):
                raise Refused(409, "Claude is still thinking about the last request.")
            if kind == "concepts" and not run:
                text, schema = self.concepts(say), CONCEPTS
            elif kind == "take" and run:
                text, schema = self.moves(run, say, scenario, target), MOVES
            elif kind in KINDS and run:
                text, schema = self.context(run, kind, say, scenario, target), PROPOSALS
            else:
                raise Refused(422, "The app doesn't know this kind of idea.")
            os.makedirs(self.folder, exist_ok=True)
            rows, prefs = self.index(), self.claude.prefs()
            row = {"run": run, "kind": kind, "say": say, "at": time.time(), "log": f"{int(time.time() * 1000)}.jsonl"}
            if kind == "take":
                row["target"] = target
            args = [*self.claude.program(), "-p", "--output-format", "stream-json", "--verbose", "--no-session-persistence", "--tools", "", "--strict-mcp-config",
                    "--setting-sources", "", "--disable-slash-commands", "--system-prompt", "You plan flights to film in Microsoft Flight Simulator. You answer with data only.",
                    "--json-schema", json.dumps(schema, separators=(",", ":"))]
            if prefs["quick"]:
                args += ["--model", prefs["quick"]]
            if prefs["quick_cap"]:
                args += ["--max-budget-usd", str(prefs["quick_cap"])]
            row["pid"] = claude.start(args, text, self.log(row), self.folder)
            self.keep(rows + [row])

    def put(self, run, **what):
        with self.lock:
            rows = self.index()
            row = next((r for r in reversed(rows) if r["run"] == run), None)
            if row:
                if what.get("stopped") and self.busy(row):
                    claude.kill_tree(row["pid"])
                row.update(what)
                self.keep(rows)

    def kept(self, run):
        """The log files of the ideas asked for in a run."""
        return [self.log(r) for r in self.index() if r["run"] == run and os.path.isfile(self.log(r))]

    def forget(self, run):
        """The run's ideas, and what they cost. Returns (files, bytes, paths that stayed)."""
        with self.lock:
            rows = self.index()
            if any(r["run"] == run and self.busy(r) for r in rows):
                raise Refused(409, "Claude is still thinking about an idea for this flight. Stop it first.")
            files = size = 0
            stayed, left = [], []
            for r in rows:
                if r["run"] != run:
                    left.append(r)
                    continue
                path = self.log(r)
                for p in (path, path + ".err"):
                    if os.path.isfile(p):
                        n = os.path.getsize(p)
                        claude._logs.pop(p, None)
                        if store.remove_file(p):
                            files, size = files + 1, size + n
                        else:
                            stayed.append(os.path.basename(p))
            self.keep(left)
            return files, size, stayed

    # What Claude is told ----------------------------------------------------------------------------------
    def concepts(self, say):
        history = [{k: r.get(k) for k in ("slug", "place", "aircraft", "axes")} for r in self.app.runs.history()[-30:]]
        folder = os.path.join(skill.find(), "aircraft")
        craft = [n[:-5] for n in sorted(os.listdir(folder)) if n.endswith(".json")]
        return "\n\n".join([
            rules(), f"Aircraft profiles that can be flown: {', '.join(craft)}.", f"Already filmed, so be different: {json.dumps(history, ensure_ascii=False)}",
            f"The user's wish: {say or 'none, surprise them'}",
            "Propose three concepts for a new flight, really different from each other: other terrain, light and kind of story. Real places and airports only. `title` has at "
            "most 5 words. `pitch` is two sentences that make one want to watch it. `question` and `answer` are the story's. `aircraft` is a profile id. `light` says the season, "
            "hour and weather. `different` says in a few words what is new compared with what was filmed."])

    def context(self, run, kind, say, sc, target):
        roots, count, ask = KINDS[kind]
        r = self.app.assess(run, sc)
        shot = next((s for i, s in enumerate(sc["shots"]) if i == target), None) if kind == "shot" else None
        if kind == "shot" and not shot:
            raise Refused(422, "Choose the shot first.")
        near = lambda w: next((s["ground_ft"] for s in r["samples"] if s["t"] >= w["t"]), None)
        facts = {
            "seconds": r["seconds"], "cues_and_when_they_come": {c["cue"]: round(c["t"]) for c in r["cues"]},
            "waypoints": [{"name": w["name"], "alt_ft": w["alt_ft"], "ground_ft": near(w)} for w in r["waypoints"]],
            "shots_played_at": {s.get("name"): None if p["t0"] is None else round(p["t0"]) for s, p in zip(sc["shots"], r["shots"])},
            "problems": [f"{p['at']}: {p['message']}" for p in r["problems"]]}
        parts = [rules()]
        if roots is None or "legs" in roots or kind == "scene":
            parts += [head("pilot"), head("stage")]
            try:
                with open(os.path.join(skill.find(), "aircraft", f"{sc.get('aircraft')}.json"), encoding="utf-8") as f:
                    parts.append("The aircraft: " + json.dumps(json.load(f), separators=(",", ":"))[:3000])
            except (OSError, ValueError):
                pass
        if roots is None or "shots" in roots:
            takes = [f"{k} ({t['sec']} s{', ground' if t['when'].get('onGround') else ', air' if 'onGround' in t['when'] else ''}): {t['description'] or t['title']}"[:160]
                     for k, t in self.app.takes(run).items()]
            parts.append("Takes that exist, use no others:\n" + "\n".join(takes) + '\nA shot is {"name","take","cue","delaySec","stable":true}, or from the pilot\'s seat '
                         '{"name","sec","cue","head":{"aircraft","looks":[{"at","look":"panel|left|right|up|throttle","sec"}]}}. Beats, Shorts and the `use` of `sounds` name shots by `name`: when one goes or changes its name, change those too.')
        parts += ["scenario.json now:\n" + json.dumps({k: v for k, v in sc.items() if k not in ("project", "pilot", "slug")}, ensure_ascii=False, separators=(",", ":")),
                  "What the app computed:\n" + json.dumps(facts, ensure_ascii=False, separators=(",", ":")),
                  ask.replace("{target}", str(shot.get("name")) if shot else ""), HOW.replace("{roots}", ", ".join(roots) if roots else "anything except project, pilot and slug"),
                  f"At most {count} proposal{'s' if count > 1 else ''}."] + ([f"The user's wish: {say}"] if say else [])
        return "\n\n".join(parts)

    def moves(self, run, say, sc, target):
        """For new camera moves: `target` is {"base": the take to vary or "", "shot": its place in the list or None, "again": true to go on from the last answer}."""
        if not isinstance(target, dict):
            raise Refused(422, "Say what the new camera move starts from.")
        known, base = self.app.takes(run), target.get("base") or ""
        if base and base not in known:
            raise Refused(422, "The camera move to start from is not there any more.")
        if not base and not say and not target.get("again"):
            raise Refused(422, "Say what the camera should do.")
        dense = lambda t: json.dumps({k: t[k] for k in ("title", "description", "when", "fit", "holds", "shots") if k in t}, ensure_ascii=False, separators=(",", ":"))
        parts = [FORMAT]
        if base:
            t = known[base]["take"]
            parts += [f"The take to make variants of:\n{dense(t)}",
                      f"Keep what makes it work, and its aircraft size (wingspan {t['fit']['wingspanM']} m, length {t['fit']['lengthM']} m, nose {t['fit']['noseM']} m ahead of the reference point): it is scaled to the aircraft flown."]
        else:
            parts += ["Takes that work, as examples:\n" + "\n".join(dense(known[k]["take"]) for k in ("epic-swoop", "side-arc", "air-showcase") if k in known),
                      "Draw yours on a Cessna 172: wingspan 11 m, length 8.3 m, nose 2.4 m ahead of the reference point. It is scaled to the aircraft flown."]
        parts.append("Titles that exist: " + ", ".join(e["title"] for e in known.values()) + ".")
        n = target.get("shot")
        shot = sc["shots"][n] if isinstance(n, int) and not isinstance(n, bool) and 0 <= n < len(sc.get("shots") or []) else None
        if shot:
            story = sc.get("story") or {}
            beat = next((b for b in story.get("beats") or [] if shot.get("name") in (b.get("shots") or [])), {})
            parts.append("The shot it is for: " + json.dumps({"name": shot.get("name"), "starts_when": shot.get("cue"), "place": (sc.get("place") or {}).get("name"), "light": (sc.get("axes") or {}).get("light"),
                                                              "question": story.get("question"), "beat": beat.get("beat"), "viewer": beat.get("viewer")}, ensure_ascii=False))
        last = self.last(run)
        if target.get("again") and last and last["kind"] == "take":
            parts.append("What you proposed before, which the user wants different:\n" + "\n".join(dense(p["take"]) for p in self.proposed(run, last)[0]))
        parts += [f"The user's wish: {say}"] if say else []
        parts.append("Propose three " + ("variants, each different from the take and from each other in a way one sees at once." if base else "camera moves that answer the wish in really different ways."))
        return "\n\n".join(parts)

    def proposed(self, run, row):
        """The camera moves of an answer that can be played, and how many can't."""
        r, known = claude.read_log(self.log(row))["result"], self.app.takes(run)
        data, out, failed = (r or {}).get("structured_output"), [], 0
        base = known.get((row.get("target") or {}).get("base") or "")
        for n, m in enumerate((data.get("moves") or [])[:4] if isinstance(data, dict) else []):
            try:
                take, kept = takes.build(m, base and base["take"], known)
            except (ValueError, KeyError, TypeError, AttributeError):
                failed += 1
                continue
            out.append({"n": n, "take": take, "kept": kept, "sec": round(takes.length(take), 1), "text": str(m.get("text") or "")[:1500]})
        judged = self.judged.get(row["log"])
        if judged is None and out:  # Shot Director's own check, once for each answer
            judged = self.judged[row["log"]] = {p["n"] for p, w in zip(out, self.app.moves.wrong([p["take"] for p in out])) if w}
        bad = judged or set()
        return [p for p in out if p["n"] not in bad], failed + len(bad)

    def keep_take(self, run, log, n):
        """Keeps a proposed camera move for every flight, read again from Claude's answer. Returns its id."""
        with self.lock:
            row = next((r for r in self.index() if r["run"] == run and r["log"] == log and r["kind"] == "take"), None)
            got = next((p for p in self.proposed(run, row)[0] if p["n"] == n), None) if row else None
            if not got:
                raise Refused(404, "This proposal is not there any more. Ask again.")
            if not got["kept"]:
                self.app.moves.keep(got["take"])
            return got["take"]["id"]

    # What it answered -------------------------------------------------------------------------------------
    def view(self, run, scenario=None):
        row = self.last(run)
        if not row:
            return {"kind": None}
        log = claude.read_log(self.log(row))
        r, used = log["result"], claude.usage(log)[0]
        out = {"id": row["log"], "kind": row["kind"], "say": row["say"], "busy": self.busy(row), "error": None, "used": used, "proposals": [], "concepts": [], "moves": [], "target": row.get("target"), "failed": 0}
        data = (r or {}).get("structured_output")
        if row.get("stopped"):
            out["error"] = "Stopped."
        elif r and r.get("subtype") == "error_max_budget_usd":
            out["error"] = "It reached the cost limit for one idea. Raise it under Settings."
        elif r and (r.get("is_error") or not isinstance(data, dict)):
            out["error"] = str(r.get("result") or "Claude gave no usable answer. Ask again.")[:600]
        elif not r and not out["busy"]:
            out["error"] = claude.last_words(self.log(row))
        elif r and row["kind"] == "concepts":
            out["concepts"] = [c for c in data.get("concepts") or [] if isinstance(c, dict)][:4]
        elif r and row["kind"] == "take":
            out["moves"], out["failed"] = self.proposed(run, row)
        elif r and scenario is not None:
            now = {(p["at"], p["code"]) for p in self.app.assess(run, scenario)["problems"]}
            for p in (data.get("proposals") or [])[:4]:
                try:
                    sc = apply(scenario, p["changes"], KINDS[row["kind"]][0])
                    result = self.app.assess(run, sc)
                except (Refused, ValueError, KeyError, TypeError):
                    out["failed"] += 1  # it can't be made here: said, not shown
                    continue
                then = {(x["at"], x["code"]) for x in result["problems"]}
                out["proposals"].append({"title": str(p.get("title") or "")[:200], "text": str(p.get("text") or "")[:1500], "scenario": sc, "result": result,
                                         "parts": list(dict.fromkeys(c["path"].split("/")[1] for c in p["changes"])),
                                         "left": len(result["problems"]), "solved": len(now - then),
                                         "new": [x["message"] for x in result["problems"] if (x["at"], x["code"]) not in now][:6]})
        return out

    def spent(self):
        return [{**claude.usage(claude.read_log(self.log(r)))[0], "step": r["kind"], "at": r["at"], "run": r["run"]} for r in self.index()]


def report(app):
    """Everything that was asked from this app, what it used, and how full the plan's limits are."""
    rows, limits = app.ideas.spent(), {}
    logs = [(r["at"], app.ideas.log(r)) for r in app.ideas.index()]
    for run in os.listdir(app.claude.folder) if os.path.isdir(app.claude.folder) else []:
        if run.endswith(".json"):
            try:
                rows += app.claude.spent(run[:-5])
                logs += [(t["at"], os.path.join(app.claude.folder, t["log"])) for t in app.claude.load(run[:-5])["turns"]]
            except Refused:
                continue
    for at, path in sorted(logs):
        for k, info in claude.read_log(path)["limits"].items():
            limits[k] = {"kind": k, "status": info.get("status"), "resets": info.get("resetsAt"), "used": info.get("utilization"),
                         "extra": bool(info.get("isUsingOverage") or info.get("overageInUse")), "at": at}
            # Newer Claude Code reports every window of the plan in each event, with how full it is.
            windows = info.get("unifiedWindows") if isinstance(info.get("unifiedWindows"), dict) else {}
            for w, v in windows.items():
                if isinstance(v, dict):
                    limits[w] = {**limits.get(w, {"extra": False}), "kind": w, "status": v.get("status"), "resets": v.get("resetsAt"),
                                 "used": v.get("utilization"), "at": at}
    rows.sort(key=lambda r: -r["at"])
    usual = {}
    for r in rows:
        if r["cost"] is not None:
            usual.setdefault(r["step"], []).append(r["cost"])
    return {"rows": rows[:2000], "limits": list(limits.values()), "prefs": app.claude.prefs(), "models": claude.MODELS,
            "usual": {k: sorted(v[:7])[len(v[:7]) // 2] for k, v in usual.items()}}  # the middle one of the last seven
