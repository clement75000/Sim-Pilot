"""The local server: run files, live planning and the pages. Standard library only.

It listens on this computer only. Every request needs the cookie that the start address sets, and the
right Host; every change also needs the page's own Origin. Other web pages can't reach it.

When the user turns it on (Settings, Other devices), a second listener serves the local network. There a device
gets the pairing page until it gives the code the computer shows; then it holds its own key (see lan.py). The same
Host and Origin checks apply, and turning it on or off, showing codes and removing devices work on the computer only.
"""
import glob
import hmac
import http.server
import json
import mimetypes
import os
import re
import secrets
import subprocess
import sys
import threading
import time
import urllib.parse

from . import claude, ideas, kitfile, lan, pack, plan, publish, skill, sounds, store, takes, tryout
from .store import Refused

WEB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web")
TYPES = {".mjs": "text/javascript", ".css": "text/css", ".html": "text/html", ".woff2": "font/woff2", ".txt": "text/plain", ".svg": "image/svg+xml"}
# What a run's folder may show: nothing that a browser would run as a page.
MEDIA = {".mp4": "video/mp4", ".webm": "video/webm", ".mov": "video/quicktime", ".wav": "audio/wav", ".mp3": "audio/mpeg", ".m4a": "audio/mp4", ".flac": "audio/flac",
         ".aac": "audio/aac", ".ogg": "audio/ogg", ".opus": "audio/ogg",
         ".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp", ".md": "text/plain", ".txt": "text/plain", ".srt": "text/plain"}
TILES = "https://a.tile.opentopomap.org https://b.tile.opentopomap.org https://c.tile.opentopomap.org https://tile.openstreetmap.org"
CSP = (f"default-src 'none'; script-src 'self'; style-src 'self'; font-src 'self'; connect-src 'self'; img-src 'self' data: {TILES}; media-src 'self'; "
       "base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
MAX_BODY = 4_000_000


def read_object(path):
    """The JSON object in a file, empty when there is none to read."""
    try:
        with open(path, encoding="utf-8") as f:
            got = json.load(f)
    except (OSError, ValueError):
        return {}
    return got if isinstance(got, dict) else {}


def shot_names(got):
    shots = got.get("shots")
    return [s["name"] for s in shots if isinstance(s, dict) and isinstance(s.get("name"), str)] if isinstance(shots, list) else []


def recorded(path):
    """How each shot of one recording ended, from its log. A log used again for a new recording starts again
    at a shot it already has: only the last one counts."""
    shots = {}
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            lines = f.read().splitlines()
    except OSError:
        return shots
    for line in lines:
        try:
            r = json.loads(line)
        except ValueError:
            continue  # being written
        if not isinstance(r, dict) or not isinstance(r.get("name"), str):
            continue
        if r["name"] in shots:
            shots = {}
        shots[r["name"]] = {k: r.get(k) for k in ("reason", "t0", "t1", "steady")}
    return shots


# What works before the flights have a folder: choosing it, and the settings.
NO_FOLDER = {("GET", "/api/ping"), ("GET", "/api/runs"), ("PUT", "/api/folder"), ("GET", "/api/usage"), ("PUT", "/api/usage"),
             ("GET", "/api/lan"), ("PUT", "/api/lan"), ("POST", "/api/lan")}


class App:
    def __init__(self, repo, data=None, fetch=store.open_meteo, port=0, command=None, find=lan.addresses, library=None):
        folder = data or store.data_folder()
        self.lan, self.lan_http, self.lan_port, self.lan_error = lan.Lan(folder, find), None, None, None
        self.runs, self.heights, self.airports = store.Runs(repo), store.Heights(folder, fetch), store.Airports(folder)
        self.relief, self.zones = store.Relief(folder), store.Zones(folder)
        self.moves = library or takes.Library(folder)
        self.claude = claude.Claude(self.runs, folder, command, self.moves.checkout)
        self.publishing = publish.Publishing(folder)
        self.ideas = ideas.Ideas(self)
        self.tryouts, self.pack = tryout.Tryouts(self), pack.Pack(self)
        self.token = secrets.token_urlsafe(24)
        self.jobs = threading.Lock()  # one conversation with the simulator at a time
        self._inventory = None
        self._cues, self._cue_lock = (None, 0, []), threading.Lock()  # the pilot's cues, as far as read
        app = self

        class Bound(Handler):
            pass

        Bound.app = app
        self.http = Server(("127.0.0.1", port), Bound)
        self.port = self.http.server_address[1]
        self.hosts = {f"127.0.0.1:{self.port}", f"localhost:{self.port}"}
        self.url = f"http://127.0.0.1:{self.port}/?key={self.token}"
        if self.lan.state["on"]:
            self.start_lan()

    def use_repo(self, text):
        """Keeps the flights in another folder from now on. The ones already made stay where they are."""
        with self.claude.lock, self.tryouts.lock, self.ideas.lock:  # nothing starts meanwhile
            if self.claude.running() or self.ideas.running():
                raise Refused(409, "Claude is working. Change the folder when it is done.")
            if self.tryouts.running() or self.claude.flown():
                raise Refused(409, "The simulator is being used for a flight. Change the folder when it is done.")
            repo = store.typed_repo(text)
            store.remember_repo(self.claude.data, repo)
            self.runs.use(repo)

    # Other devices -------------------------------------------------------------------------------------
    def start_lan(self):
        if self.lan_http:
            return
        app = self

        class Remote(Handler):
            remote = True

        Remote.app = app
        wanted = self.lan.state["port"]
        try:
            srv = Server(("0.0.0.0", wanted), Remote)
        except OSError:
            try:
                # Taken: any free port, for this start only. The usual one is tried again next time, so
                # one clash (another Sim Pilot still closing) doesn't move the devices' address for good.
                srv = Server(("0.0.0.0", 0), Remote)
            except OSError as e:
                self.lan_error = f"The network can't be opened: {e}"
                return
        self.lan_http, self.lan_port, self.lan_error = srv, srv.server_address[1], None
        threading.Thread(target=srv.serve_forever, daemon=True).start()

    def stop_lan(self):
        srv, self.lan_http = self.lan_http, None
        if srv:
            srv.shutdown()
            srv.server_close()

    def set_lan(self, on):
        self.lan.state["on"] = bool(on)
        self.lan.save()
        if on:
            self.start_lan()
            if self.lan_http and not self.lan.shown_code():
                self.lan.new_code()
        else:
            self.stop_lan()
            self.lan.code = None

    def lan_view(self):
        return self.lan.view(self.lan_port, bool(self.lan_http), self.lan_error)

    def close(self):
        self.stop_lan()
        self.http.shutdown()
        self.http.server_close()

    # What the pages ask for ---------------------------------------------------------------------------
    def takes(self, run=None):
        """Every camera move a shot can use: {id: entry} (see takes.py)."""
        return self.moves.of(self.runs.folder(run) if run else None)

    def bring_takes(self, run):
        """Before the skill films: the takes the scenario uses go into the run's folder, where director.py finds them."""
        try:
            sc, _ = self.runs.read(run)
        except Refused:
            return  # Claude may be asked to repair the file
        self.moves.bring(self.runs.folder(run), [s["take"] for s in sc.get("shots") or [] if isinstance(s.get("take"), str)])

    def moves_note(self):
        """For a request that plans shots: what there is to choose from. The skill itself knows only some of them."""
        side = lambda t: {True: "ground", False: "air"}.get(t["when"].get("onGround"), "any")
        return ("Shot Director takes you may use in `shots`, by id (seconds, where): "
                + ", ".join(f"{k} ({t['sec']:g} s, {side(t)}{', sequence' if t['group'] == 'Sequences' else ''})" for k, t in self.takes().items())
                + ". The app copies the ones the scenario uses into the run's `takes` folder before filming.")

    def finish_note(self):
        """For the step that makes the take pack: what it must leave alone."""
        there = self.pack.there()
        return ("Take pack: add only takes that were tested in the simulator, so the recordings' logs show them `finished` and you looked at the footage. Leave the others out, and say which and why."
                + (" Already in a pull request of the pack, so don't add them again: " + ", ".join(f"{k} ({u})" for k, u in there.items()) + "." if there else ""))

    def assess(self, run, sc):
        wrong = plan.shape_error(sc)
        if wrong:
            raise Refused(422, f"This scenario can't be read: {wrong}.")
        past = [r for r in self.runs.history() if r["slug"] != sc.get("slug")]
        return {**plan.assess(sc, self.takes(run), self.airports, self.heights, past), "heights": self.heights.state()}

    def ground(self, box):
        """The ground around a route for the 3D view. The page gives the box its samples are in."""
        try:
            south, west, north, east = (float(box.get(k, "")) for k in ("south", "west", "north", "east"))
        except ValueError:
            raise Refused(422, "The ground needs the south, west, north and east of the route.") from None
        if not (-90 <= south <= north <= 90 and -180 <= west <= 180 and -180 <= east <= 180):
            raise Refused(422, "The route is not on the map.")
        return self.relief(south, west, north, east)

    def library(self, run):
        folder, profiles = os.path.join(skill.find(), "aircraft"), []
        for name in sorted(os.listdir(folder)):
            if name.endswith(".json"):
                with open(os.path.join(folder, name), encoding="utf-8") as f:
                    p = json.load(f)
                profiles.append({"id": name[:-5], "name": p["name"], "titles": p.get("titles", []), "tested": p.get("tested"),
                                 "seat": bool(p.get("seat")), "cruise": p["speeds"]["cruise"]})
        if self._inventory is None:
            self._inventory = sorted({t for t, _, _ in plan.SC.aircraft()})
        return {"takes": self.takes(run), "moves": self.moves.signature(self.runs.folder(run)), "movesError": self.moves.error, "profiles": profiles, "installed": self._inventory, "axes": plan.SC.AXES, "beats": plan.SC.BEATS}

    def check(self, run):
        """The skill's own verdict on the saved file."""
        path = self.runs.file(run)
        env = {**os.environ, "MEDIA_LEDGER": self.runs.ledger, "PYTHONIOENCODING": "utf-8"}
        with self.jobs:
            try:
                r = subprocess.run([sys.executable, "-B", "-I", "-X", "utf8", os.path.join(skill.find(), "scripts", "scenario.py"), "check", path],
                                   cwd=self.runs.repo, env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=240)
            except subprocess.TimeoutExpired:
                raise Refused(504, "The check did not finish in 4 minutes. The simulator may not be answering.") from None
        lines = [x.strip() for x in r.stdout.splitlines() if x.strip()]
        notes = [x[5:].strip() for x in lines if x.startswith("note:")]
        bad = [x[1:].strip() for x in lines if x.startswith("✗")]
        if r.returncode and not bad and os.name != "nt":
            bad = ["The full check runs on Windows only, next to the simulator. The checks above work here."]
        if r.returncode and not bad:
            bad = [(r.stderr.strip().splitlines() or ["the check stopped without a reason"])[-1]]
        return {"ok": r.returncode == 0, "problems": bad, "notes": notes}

    def airport(self, icao):
        icao = str(icao or "").upper()
        if not re.fullmatch(r"[A-Z0-9]{2,8}", icao):
            raise Refused(422, "Write the airport's code, such as LOWI.")
        job = os.path.join(os.path.dirname(os.path.abspath(__file__)), "airport_job.py")
        with self.jobs:
            try:
                r = subprocess.run([sys.executable, "-B", "-I", job, os.path.join(skill.find(), "scripts"), icao],
                                   capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
            except subprocess.TimeoutExpired:
                raise Refused(504, "The simulator did not answer within a minute. Try again.") from None
        if r.returncode:
            raise Refused(502, f"The simulator did not give {icao}: {(r.stderr.strip().splitlines() or ['no reason given'])[-1]}")
        self.airports.keep(icao, json.loads(r.stdout))
        return {"ok": True}

    def files(self, run):
        """What the run has produced, newest first."""
        root, out = self.runs.folder(run), []
        for folder, dirs, names in os.walk(root):
            dirs[:] = [d for d in dirs if not d.startswith(".") and d not in ("node_modules", "__pycache__") and not (d == "tests" and folder == root)]
            if os.path.relpath(folder, root).count(os.sep) >= 4:
                dirs[:] = []
            for n in names:
                kind = MEDIA.get(os.path.splitext(n)[1].lower())
                if kind:
                    full = os.path.join(folder, n)
                    try:
                        info = os.stat(full)
                    except OSError:
                        continue
                    out.append({"path": os.path.relpath(full, root).replace(os.sep, "/"), "kind": kind.split("/")[0], "size": info.st_size, "at": info.st_mtime})
        return sorted(out, key=lambda f: -f["at"])[:400]

    # What a run hands over to post ---------------------------------------------------------------------
    def kit(self, run):
        root = self.runs.folder(run)
        return {**publish.kit(root), "values": dict(self.publishing.values), "posted": self.publishing.of(run, os.path.join(root, "publish"))}

    def choose(self, run, piece, title, picture):
        """The title or the picture to post, kept in the video's own file for whatever posts it next."""
        root = self.runs.folder(run)
        if self.claude.running() == run:
            raise Refused(409, "Claude is working on this flight. Your choice can be kept once it is done.")
        text = lambda v: v if isinstance(v, str) else None
        with self.publishing.lock:
            if not kitfile.choose(os.path.join(root, "publish"), str(piece or "").removesuffix(".md"), text(title), text(picture)):
                raise Refused(409, "The kit has changed. Load the page again.")
        return self.kit(run)

    def reveal(self, run, path):
        """Shows a file of the run in Explorer, selected: where to drag it from into an upload page."""
        root = os.path.realpath(self.runs.folder(run))
        full = os.path.realpath(os.path.join(root, str(path or "")))
        if not full.startswith(root + os.sep) or not os.path.exists(full):
            raise Refused(404, "That file is not in this flight's folder.")
        if os.name != "nt":
            raise Refused(404, "Showing a file in its folder works on Windows only.")
        subprocess.Popen(["explorer", f"/select,{full}"])  # explorer answers 1 even when it worked
        return {"ok": True}

    # Deleting what a run made ---------------------------------------------------------------------------
    def in_use(self, run):
        """Why the run's files must stay as they are now, or None."""
        root = self.runs.folder(run)
        if self.claude.running() == run:
            return "Claude is working on this flight. Stop it, or wait until it is done."
        testing = self.tryouts.running()
        if testing and testing["run"] == run:
            return "A camera move is being tested for this flight. Stop the test, or wait until it is done."
        folder = self.claude.flown()
        try:
            here = bool(folder) and os.path.commonpath([os.path.abspath(folder), root]) == root
        except ValueError:  # another drive
            here = False
        if here:
            return "The pilot is flying this flight. Wait until the aircraft is handed back."
        if any(r["run"] == run and self.ideas.busy(r) for r in self.ideas.index()):
            return "Claude is still thinking about an idea for this flight. Stop it first."
        return None

    def outputs(self, run):
        found, talk = self.runs.outputs(run), self.claude.kept(run) + self.ideas.kept(run)
        groups = [{"key": k, "name": name, "what": what, "keep": keep, "files": found[k]["files"], "size": found[k]["size"]} for k, name, what, keep in store.GROUPS]
        groups.append({"key": "talk", "name": "Conversation and costs", "keep": True, "files": len(talk), "size": sum(os.path.getsize(p) for p in talk if os.path.isfile(p)),
                       "what": "What was asked and answered, kept by the app outside the repository. Without it the next request starts afresh, and Usage forgets its cost."})
        plan_file = self.runs.file(run)
        return {"groups": groups, "plan": os.path.getsize(plan_file) if os.path.isfile(plan_file) else 0, "busy": self.in_use(run),
                "finished": "finish" in self.claude.view(run)["done"]}

    def clean(self, run, keys, whole=False):
        """Deletes the groups chosen; `whole` deletes the flight, its plan and its conversation too."""
        known = {k for k, *_ in store.GROUPS} | {"talk"}
        keys = [k for k in dict.fromkeys(keys) if k in known] if not whole else sorted(known)
        if not keys:
            raise Refused(422, "Choose what to delete.")
        with self.claude.lock:  # no step starts while its files go
            why = self.in_use(run)
            if why:
                raise Refused(409, why)
            files = size = 0
            stayed = []
            if "talk" in keys:
                for f, s, left in (self.claude.forget(run), self.ideas.forget(run)):
                    files, size, stayed = files + f, size + s, stayed + left
            if whole:
                f, s, left = self.runs.delete(run)
            else:
                f, s, left = self.runs.remove(run, [k for k in keys if k != "talk"])
        return {"files": files + f, "size": size + s, "stayed": (stayed + left)[:50], "gone": whole and not left}

    def reset(self, run, keep=()):
        """The flight from scratch: everything it made and its conversation go. `keep` may hold "plan" and "stage"."""
        groups = [k for k, *_ in store.GROUPS if k != "stage" or "stage" not in keep] + ["talk"]
        done = self.clean(run, groups)
        done["version"] = self.runs.read(run)[1] if "plan" in keep else self.runs.blank_plan(run)
        return done

    def live(self, run):
        """Where this run's aircraft is now, from the last line its pilot wrote, and what was recorded since filming began."""
        folder, root = self.claude.flown(), self.runs.folder(run)
        try:
            mine = bool(folder) and os.path.commonpath([os.path.abspath(folder), root]) == root
        except ValueError:  # another drive
            mine = False
        return {**self.aircraft(folder if mine else None), "film": self.filming(root, folder if mine else None)}

    def filming(self, root, flown):
        """What was recorded of a run since its filming last began. Each recording has its own log
        (logs/<shot list>.shots.jsonl), opened before the first shot, so the newest is the one going on.
        The session begins at the latest recording of most of the plan; the ones after it film a few shots
        again and add to it: a new try that fails doesn't take away a shot already recorded.
        It is being filmed now when the pilot the newest shot list follows is flying."""
        try:
            logs = [(e.stat().st_mtime, e.name[:-len(".shots.jsonl")], e.path) for e in os.scandir(os.path.join(root, "logs"))
                    if e.name.endswith(".shots.jsonl") and e.is_file()]
        except OSError:
            return None
        if not logs:
            return None
        logs.sort(reverse=True)
        planned = len(shot_names(read_object(os.path.join(root, "scenario.json"))))
        session = []
        for _, name, path in logs:
            got = recorded(path)
            session.insert(0, (name, got))
            if 2 * max(len(got), len(shot_names(read_object(os.path.join(root, f"{name}.json"))))) >= planned:
                break
        shots = {}
        for name, got in session:
            for shot, r in got.items():
                if r["reason"] == "finished" or shots.get(shot, {}).get("reason") != "finished":
                    shots[shot] = {**r, "in": name}
        name, latest = session[-1]
        plan_of = self.shot_list(root, name)
        now = False
        if flown:
            pilot = plan_of.get("pilot")
            follows = os.path.join(self.runs.repo, pilot) if isinstance(pilot, str) else None
            now = follows is None or os.path.normcase(os.path.abspath(follows)) == os.path.normcase(os.path.abspath(flown))
        return {"name": name, "now": now, "shots": shots, "recordings": len(session), "list": shot_names(plan_of), "done": list(latest)}

    def shot_list(self, root, name):
        """The shot list a recording was made from: <name>.json, or one in refly/ that has this name."""
        got = read_object(os.path.join(root, f"{name}.json"))
        if got:
            return got
        try:
            files = [e.path for e in os.scandir(os.path.join(root, "refly")) if e.name.endswith(".shots.json")]
        except OSError:
            return {}
        return next((x for x in map(read_object, files) if x.get("name") == name), {})

    def aircraft(self, folder):
        try:
            if not folder:
                return {"flying": False}
            with open(os.path.join(folder, "pilot.jsonl"), "rb") as f:
                f.seek(max(0, f.seek(0, os.SEEK_END) - 8192))
                lines = f.read().decode("utf-8", "replace").splitlines()
        except (OSError, ValueError):
            return {"flying": False}
        for line in reversed(lines):
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if isinstance(r, dict) and all(isinstance(r.get(k), (int, float)) for k in ("lat", "lon")):
                got = {"flying": True, **{k: r.get(k) for k in ("t", "lat", "lon", "alt_ft", "agl_ft", "gs", "hdg", "track", "phase", "ground")}}
                cues = self.cues(os.path.join(folder, "pilot.jsonl"))
                # The pilot adds each flight to the same log, and ends each one with plan-end or abort-<why>.
                ends = [i for i, (c, _) in enumerate(cues[:-1]) if c == "plan-end" or c.startswith("abort-")]
                cues = cues[ends[-1] + 1:] if ends else cues
                if cues:
                    # Its latest cue, the n-th of that name, `ago` seconds before this line: the shots start
                    # on cues, so the page puts the aircraft on the plan from it.
                    name, at = cues[-1]
                    got["cue"] = {"cue": name, "n": sum(c == name for c, _ in cues) - 1,
                                  "ago": round(r["t"] - at, 1) if isinstance(r.get("t"), (int, float)) else None}
                return got
        return {"flying": True}

    def cues(self, path):
        """Every cue the pilot sent so far, as (cue, t): read once, then only what was added since."""
        with self._cue_lock:
            return self._read_cues(path)

    def _read_cues(self, path):
        seen, done, cues = self._cues
        if seen != path:
            done, cues = 0, []
        try:
            with open(path, "rb") as f:
                if f.seek(0, os.SEEK_END) < done:  # emptied or replaced: read it again from the start
                    done, cues = 0, []
                f.seek(done)
                new = f.read()
        except OSError:
            return []
        cues = list(cues)
        end = new.rfind(b"\n") + 1  # a line being written is read next time
        for line in new[:end].splitlines():
            if b'"cue"' not in line:
                continue
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if isinstance(r, dict) and isinstance(r.get("cue"), str) and isinstance(r.get("t"), (int, float)):
                cues.append((r["cue"], r["t"]))
        self._cues = (path, done + end, cues)
        return cues

    def flown(self, run):
        """The path of this run's latest flight, a rehearsal too, as [lat, lon, height in feet] every 2 s or more."""
        root, logs = self.runs.folder(run), []
        for deep in ("*", os.path.join("*", "*")):
            logs += glob.glob(os.path.join(glob.escape(root), deep, "pilot.jsonl"))
        path, last, over = [], None, False
        try:
            with open(max(logs, key=os.path.getmtime), "rb") as f:
                f.seek(max(0, f.seek(0, os.SEEK_END) - 8_000_000))  # the latest flights are at the end
                lines = f.read().splitlines()
        except (OSError, ValueError):
            return {"path": []}
        for line in lines:
            try:
                r = json.loads(line)
            except ValueError:
                continue
            if not isinstance(r, dict) or not plan.number(r.get("t")):
                continue
            if "cue" in r:
                over = over or str(r["cue"]) == "plan-end" or str(r["cue"]).startswith("abort-")
            elif all(plan.number(r.get(k)) for k in ("lat", "lon", "alt_ft")):
                if last is not None and (over or not 0 <= r["t"] - last < 120):  # the log goes on with another flight
                    path, last = [], None
                over = False
                if last is None or r["t"] - last >= 2:
                    path.append([round(r["lat"], 5), round(r["lon"], 5), round(r["alt_ft"])])
                    last = r["t"]
        return {"path": path[::len(path) // 2000 + 1]}

    def zone(self, at):
        try:
            lat, lon = float(at.get("lat", "")), float(at.get("lon", ""))
        except ValueError:
            raise Refused(422, "A time zone needs a latitude and a longitude.") from None
        if not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise Refused(422, "That place is not on the map.")
        return {"zone": self.zones(lat, lon)}

    def places(self, words):
        try:
            got = store.fetch_json("https://geocoding-api.open-meteo.com/v1/search?" + urllib.parse.urlencode({"name": words[:80], "count": 8}))
        except (OSError, ValueError):
            raise Refused(502, "The place search is not reachable. Type the latitude and longitude instead.") from None
        return [{"name": p["name"], "where": ", ".join(x for x in (p.get("admin1"), p.get("country")) if x), "lat": p["latitude"], "lon": p["longitude"]}
                for p in got.get("results", [])]


class Server(http.server.ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = os.name != "nt"  # on Windows it would let two servers share the port


class Handler(http.server.BaseHTTPRequestHandler):
    app = None
    remote = False  # True on the listener for other devices
    device = None
    server_version, sys_version = "SimPilot", ""
    timeout = 30

    def log_message(self, *_):
        pass

    def reply(self, status, body=b"", kind="application/json", **headers):
        if not isinstance(body, bytes):
            body = json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", kind + ("; charset=utf-8" if kind.startswith(("text", "application/json")) else ""))
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Content-Security-Policy", CSP)
        self.send_header("X-Content-Type-Options", "nosniff")
        # The map tile servers ask for the page's origin; the key in the address is never sent on.
        self.send_header("Referrer-Policy", "strict-origin-when-cross-origin")
        self.send_header("Cache-Control", "no-store")
        for k, v in headers.items():
            self.send_header(k.replace("_", "-"), v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def same(self, given):
        return hmac.compare_digest((given or "").encode(), self.app.token.encode())

    def cookie(self, name=None):
        name = (name or f"simpilot{self.app.port}") + "="
        return next((c.strip()[len(name):] for c in self.headers.get("Cookie", "").split(";") if c.strip().startswith(name)), "")

    def hosts(self):
        return self.app.lan.hosts(self.app.lan_port) if self.remote else self.app.hosts

    def read_body(self):
        if self.command == "GET":
            return None
        if self.headers.get("Origin") not in {f"http://{h}" for h in self.hosts()}:
            raise Refused(403, "Wrong origin.")
        if self.headers.get_content_type() != "application/json":
            raise Refused(415, "JSON only.")
        size = int(self.headers.get("Content-Length") or 0)
        if not 0 <= size <= MAX_BODY:
            raise Refused(413, "Too large.")
        body = json.loads(self.rfile.read(size) or b"{}")
        if not isinstance(body, dict):
            raise Refused(400, "An object is expected.")
        return body

    def let_in_device(self, url):
        """On the network: a paired device goes on; any other gets the pairing page, and may only pair. True when answered."""
        if self.app.lan_http is None:
            raise Refused(503, "Sim Pilot is not open to other devices now.")
        name = f"simpilotlan{self.app.lan_port}"
        self.device = self.app.lan.device(self.cookie(name))
        if self.device:
            return False
        if self.command == "POST" and url.path == "/api/pair":
            body = self.read_body()
            try:
                key, device = self.app.lan.pair(body.get("code"), self.headers.get("User-Agent"), self.client_address[0])
            except Refused:
                time.sleep(0.5)  # slower guessing, on top of the few tries a code allows
                raise
            self.reply(200, {"ok": True, "name": device["name"]}, Set_Cookie=f"{name}={key}; HttpOnly; SameSite=Strict; Path=/; Max-Age=31536000")
            return True
        if self.command == "GET" and not url.path.startswith(("/api/", "/files/", "/sounds/")):
            self.page("/pair.html" if url.path == "/" else url.path)
            return True
        raise Refused(401, "This device is not paired with Sim Pilot. Open the address again to pair it.", pair=True)

    def handle_any(self):
        try:
            if self.headers.get("Host") not in self.hosts():
                raise Refused(403, "Wrong address.")
            url = urllib.parse.urlsplit(self.path)
            query = dict(urllib.parse.parse_qsl(url.query))
            if self.remote:
                if self.let_in_device(url):
                    return
            elif self.command == "GET" and url.path == "/" and "key" in query:
                if not self.same(query["key"]):
                    raise Refused(403, "This address is from an earlier start. Use the one the app printed last.")
                self.reply(303, b"", "text/plain", Location="/", Set_Cookie=f"simpilot{self.app.port}={self.app.token}; HttpOnly; SameSite=Strict; Path=/")
                return
            elif not self.same(self.cookie()):
                raise Refused(401, "Open the app with the address it printed when it started.")
            body = self.read_body()
            if not self.app.runs.repo and url.path.startswith(("/api/", "/files/", "/sounds/")) and (self.command, url.path) not in NO_FOLDER:
                raise Refused(409, "Choose the folder for the flights first.")
            if url.path.startswith("/api/"):
                self.reply(200, self.api(url.path[5:], query, body))
            elif self.command == "GET" and url.path.startswith("/files/"):
                self.media(url.path[7:])
            elif self.command == "GET" and url.path.startswith("/sounds/"):
                self.sound(urllib.parse.unquote(url.path[8:]))
            elif self.command == "GET":
                self.page(url.path)
            else:
                raise Refused(405, "Not here.")
        except Refused as e:
            self.close_connection = True
            self.reply(e.status, {"error": str(e), **e.more})
        except (ValueError, UnicodeDecodeError):
            self.close_connection = True
            self.reply(400, {"error": "The request can't be read."})
        except (ConnectionError, TimeoutError):
            self.close_connection = True
        except Exception as e:
            print(f"{self.command} {self.path.split('?')[0]}: {type(e).__name__}: {e}", file=sys.stderr)
            self.close_connection = True
            self.reply(500, {"error": f"The app hit an error: {type(e).__name__}: {e}"})

    do_GET = do_POST = do_PUT = handle_any

    def api(self, path, query, body):
        app, (name, _, run) = self.app, path.partition("/")
        run = urllib.parse.unquote(run)
        match (self.command, name, bool(run)):
            case ("GET", "ping", False):  # the page's heartbeat: is the app still there?
                return {"ok": True}
            case ("GET", "runs", False):
                if not app.runs.repo:
                    last = store.remembered_repo(app.claude.data)
                    return {"runs": [], "history": [], "folder": None, "missing": last, "suggested": store.suggested_repo(app.claude.data), "remote": self.remote}
                return {"runs": app.runs.list(), "history": app.runs.history(), "folder": app.runs.root, "remote": self.remote}
            case ("PUT", "folder", False) if self.remote:
                raise Refused(403, "Only the computer that runs Sim Pilot can change its folders.")
            case ("PUT", "folder", False):
                app.use_repo(body.get("path"))
                return {"folder": app.runs.root}
            case ("POST", "runs", False):
                name = str(body.get("name") or "")
                if body.get("invent"):  # Claude names the flight; the folder needs a name before that
                    app.claude.program()
                    if app.claude.running():
                        raise Refused(409, "Claude is still working on another flight. One at a time: there is one simulator.")
                    concept = body.get("concept") if isinstance(body.get("concept"), dict) else {}
                    idea = "\n".join(f"{k}: {str(concept[k])[:600]}" for k in ideas.CONCEPT if concept.get(k)) or str(body.get("idea") or "")
                    made = app.runs.create_free(str(concept.get("title") or " ".join(idea.split()[:5]) or "new flight"))
                    app.claude.ask(made, "invent", idea, note=app.moves_note())
                    app.ideas.put("", closed=True)
                    return {"id": made}
                return {"id": app.runs.create(name, body.get("copy"))}
            case ("GET", "usage", False):
                return ideas.report(app)
            case ("PUT", "usage", False):
                app.claude.prefs(body)
                return ideas.report(app)
            case ("POST", "ideas", _):  # with "kind" it asks; otherwise it shows the answer, tried on the scenario given
                sc = body.get("scenario")
                if run and (wrong := plan.shape_error(sc)):
                    raise Refused(422, f"This scenario can't be read: {wrong}.")
                if run:
                    app.runs.folder(run)
                if body.get("kind"):
                    app.ideas.ask(run, str(body["kind"]), body.get("say"), sc, body.get("target"))
                if body.get("stop"):
                    app.ideas.put(run, stopped=True)
                if body.get("close"):
                    app.ideas.put(run, closed=True)
                return app.ideas.view(run, sc)
            case ("GET", "work", True):
                return {**app.claude.view(run), "files": app.files(run)}
            case ("POST", "work", True):
                allow = body.get("allow") if isinstance(body.get("allow"), list) else []
                step = str(body.get("step") or "ask")
                if app.tryouts.running():
                    raise Refused(409, "A camera move is being tested in the simulator. Stop the test, or wait until it is done.")
                app.bring_takes(run)
                app.claude.ask(run, step, body.get("say"), [str(x) for x in allow], app.moves_note() if step == "invent" else app.finish_note() if step == "finish" else "")
                return app.claude.view(run)
            case ("POST", "stop", True):
                app.claude.stop(run)
                return app.claude.view(run)
            case ("GET", "runs", True):
                sc, version = app.runs.read(run)
                return {"scenario": sc, "version": version, "library": app.library(run)}
            case ("GET", "live", True):
                return app.live(run)
            case ("GET", "flown", True):
                return app.flown(run)
            case ("GET", "version", True):
                return {"version": app.runs.read(run)[1], "moves": app.moves.signature(app.runs.folder(run))}
            case ("GET", "library", True):
                return app.library(run)
            case ("POST", "takes", True):  # keeps a camera move Claude proposed
                app.runs.folder(run)
                return {"take": app.ideas.keep_take(run, body.get("id"), body.get("n")), "library": app.library(run)}
            case ("GET", "tryout", True):
                return {**app.tryouts.view(run), "pack": app.pack.view(run)}
            case ("POST", "tryout", True):
                match body.get("do"):
                    case "start":
                        app.tryouts.start(run, body.get("take"))
                    case "stop":
                        app.tryouts.stop()
                    case "right" | "wrong" as said:
                        app.tryouts.judge(run, body.get("take"), said == "right")
                    case _:
                        raise Refused(422, "The app doesn't know this.")
                return {**app.tryouts.view(run), "pack": app.pack.view(run)}
            case ("POST", "pack", True):
                app.pack.start(run, body.get("take"))
                return {**app.tryouts.view(run), "pack": app.pack.view(run)}
            case ("PUT", "runs", True):
                return {"version": app.runs.write(run, body.get("scenario"), body.get("base"))}
            case ("POST", "plan", True):
                return app.assess(run, body.get("scenario"))
            case ("POST", "check", True):
                return app.check(run)
            case ("GET", "publish", True):
                return app.kit(run)
            case ("PUT", "publish", False):
                values = body.get("values") if isinstance(body.get("values"), dict) else {}
                return {"values": app.publishing.fill(values)}
            case ("PUT", "publish", True):
                if "title" in body or "picture" in body:
                    return app.choose(run, body.get("piece"), body.get("title"), body.get("picture"))
                folder = os.path.join(app.runs.folder(run), "publish")
                return {"posted": app.publishing.mark(run, body.get("piece"), body.get("place"), body.get("posted") is True, body.get("link"), folder)}
            case ("GET", "sounds", True):
                return sounds.view(app.runs.repo, app.runs.read(run)[0])
            case ("POST", "sounds", False) if self.remote:
                raise Refused(403, "Only the computer that runs Sim Pilot can open its folders.")
            case ("POST", "sounds", False):
                return sounds.show(app.runs.repo)
            case ("POST", "reveal", True) if self.remote:
                raise Refused(403, "Only the computer that runs Sim Pilot can open its folders.")
            case ("POST", "reveal", True):
                return app.reveal(run, body.get("path"))
            case ("GET", "clean", True):
                return app.outputs(run)
            case ("POST", "clean", True):
                groups = body.get("groups") if isinstance(body.get("groups"), list) else []
                return app.clean(run, [str(k) for k in groups], body.get("whole") is True)
            case ("POST", "reset", True):
                keep = body.get("keep") if isinstance(body.get("keep"), list) else []
                return app.reset(run, [str(k) for k in keep])
            case ("POST", "airport", False):
                return app.airport(body.get("icao"))
            case ("GET", "places", False):
                return {"places": app.places(query.get("q", ""))}
            case ("GET", "ground", False):
                return app.ground(query)
            case ("GET", "zone", False):
                return app.zone(query)
            case ("GET", "lan", False):
                return {"remote": True, "device": {"id": self.device["id"], "name": self.device["name"]}} if self.remote else app.lan_view()
            case ("POST", "lan", False) if self.remote:  # a device may only forget itself
                if body.get("forget"):
                    app.lan.remove(self.device["id"])
                    return {"ok": True}
                raise Refused(403, "Only the computer that runs Sim Pilot can do that.")
            case ("PUT", "lan", False) if not self.remote:
                app.set_lan(body.get("on"))
                return app.lan_view()
            case ("POST", "lan", False):
                if body.get("code"):
                    if not app.lan_http:
                        raise Refused(409, "Turn on other devices first.")
                    app.lan.new_code()
                if body.get("remove"):
                    app.lan.remove(str(body["remove"]))
                return app.lan_view()
            case ("PUT", "lan", False):
                raise Refused(403, "Only the computer that runs Sim Pilot can do that.")
        raise Refused(404, "Not found.")

    def page(self, path):
        name = "index.html" if path == "/" else urllib.parse.unquote(path).lstrip("/")
        full = os.path.realpath(os.path.join(WEB, name))
        if not full.startswith(os.path.realpath(WEB) + os.sep) or not os.path.isfile(full):
            raise Refused(404, "Not found.")
        with open(full, "rb") as f:
            self.reply(200, f.read(), TYPES.get(os.path.splitext(full)[1]) or mimetypes.guess_type(full)[0] or "application/octet-stream")

    def media(self, path):
        """A file of a run, in parts when the player asks for one: that is how a video can be searched."""
        run, _, name = urllib.parse.unquote(path).partition("/")
        root = os.path.realpath(self.app.runs.folder(run))
        full, kind = os.path.realpath(os.path.join(root, name)), MEDIA.get(os.path.splitext(name)[1].lower())
        if not kind or not full.startswith(root + os.sep) or not os.path.isfile(full):
            raise Refused(404, "Not found.")
        self.send_part(full, kind)

    def sound(self, name):
        """A sound the user downloaded for their flights."""
        kind = MEDIA.get(os.path.splitext(name)[1].lower()) or ""
        if not kind.startswith("audio/"):
            raise Refused(404, "Not found.")
        self.send_part(sounds.file(self.app.runs.repo, name), kind)

    def send_part(self, full, kind):
        with open(full, "rb") as f:
            size = os.fstat(f.fileno()).st_size
            m = re.fullmatch(r"bytes=(\d*)-(\d*)", self.headers.get("Range") or "")
            a, b, part = 0, size - 1, False
            if m and (m.group(1) or m.group(2)):
                part = True
                if m.group(1):
                    a, b = int(m.group(1)), min(int(m.group(2) or size - 1), size - 1)
                else:
                    a = max(0, size - int(m.group(2)))
                if a > b:
                    self.reply(416, b"", "text/plain", Content_Range=f"bytes */{size}")
                    return
            self.send_response(206 if part else 200)
            self.send_header("Content-Type", kind + ("; charset=utf-8" if kind.startswith("text") else ""))
            self.send_header("Content-Length", str(max(0, b - a + 1)))
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'none'; sandbox")
            self.send_header("Cache-Control", "no-cache")
            if part:
                self.send_header("Content-Range", f"bytes {a}-{b}/{size}")
            self.end_headers()
            f.seek(a)
            left = b - a + 1
            while left > 0:
                data = f.read(min(1 << 18, left))
                if not data:
                    break
                self.wfile.write(data)
                left -= len(data)
