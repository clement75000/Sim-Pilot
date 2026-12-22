"""The run files (<repo>/out/media/<run>/scenario.json) and what the app remembers about the world:
ground heights and airports, in the user's local data folder, never in the repository."""
import datetime
import hashlib
import json
import math
import os
import re
import tempfile
import threading
import time
import urllib.parse
import urllib.request

from . import plan


class Refused(Exception):
    """A request that can't be done; `status` is the HTTP status, the text is for the user."""

    def __init__(self, status, message, **more):
        super().__init__(message)
        self.status, self.more = status, more


def write_file(path, data):
    """Whole or not at all: a reader never sees half a file."""
    fd, tmp = tempfile.mkstemp(dir=os.path.dirname(path), suffix=".tmp")
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
        for left in range(10, -1, -1):  # Windows refuses while someone else reads it
            try:
                os.replace(tmp, path)
                return
            except PermissionError:
                if not left:
                    raise
                time.sleep(0.05)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def slugify(text):
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:60].strip("-")


class Runs:
    def __init__(self, repo):
        self.repo = os.path.abspath(repo)
        self.root = os.path.join(self.repo, "out", "media")
        self.ledger = os.environ.get("MEDIA_LEDGER") or os.path.join(self.root, "scenarios.jsonl")
        self.lock = threading.Lock()

    def folder(self, run):
        """A run's folder; only a direct child of out/media."""
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._ -]*", run or "") or not os.path.isdir(os.path.join(self.root, run)):
            raise Refused(404, "There is no such run.")
        return os.path.join(self.root, run)

    def file(self, run):
        return os.path.join(self.folder(run), "scenario.json")

    def history(self):
        """The scenarios already filmed. A line that is damaged is left out, not fatal."""
        out = []
        try:
            with open(self.ledger, encoding="utf-8") as f:
                for line in f:
                    try:
                        rec = json.loads(line)
                        if isinstance(rec, dict) and rec.get("slug"):
                            out.append(rec)
                    except ValueError:
                        continue
        except OSError:
            pass
        return out

    def read(self, run):
        try:
            with open(self.file(run), "rb") as f:
                raw = f.read()
        except FileNotFoundError:
            raise Refused(404, "This run has no scenario.json.") from None
        version = hashlib.sha256(raw).hexdigest()[:16]
        try:
            sc = json.loads(raw.decode("utf-8-sig"))
            wrong = plan.shape_error(sc)
        except ValueError as e:
            sc, wrong = None, f"it is not valid JSON ({e})"
        if wrong:
            raise Refused(422, f"scenario.json can't be opened: {wrong}. Fix the file, then try again.", version=version)
        return sc, version

    def write(self, run, sc, base):
        """Saves over the version the editor started from; anything newer on disk is never lost."""
        wrong = plan.shape_error(sc)
        if wrong:
            raise Refused(422, f"This can't be saved: {wrong}.")
        with self.lock:
            _, now = self.read(run)
            if now != base:
                raise Refused(409, "The file was changed outside the app.", version=now)
            data = (json.dumps(sc, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode("utf-8")
            write_file(self.file(run), data)
            return hashlib.sha256(data).hexdigest()[:16]

    def list(self):
        filmed = {r["slug"] for r in self.history()}
        out = []
        for name in os.listdir(self.root) if os.path.isdir(self.root) else []:
            path = os.path.join(self.root, name, "scenario.json")
            if not os.path.isfile(path) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._ -]*", name):
                continue
            row = {"id": name, "changed": os.path.getmtime(path), "error": None}
            try:
                sc, _ = self.read(name)
                raw = os.path.join(self.root, name, "raw")
                footage = os.path.isdir(raw) and any(f.endswith((".mp4", ".mkv")) for f in os.listdir(raw))
                row.update(slug=str(sc.get("slug") or name), aircraft=sc.get("title") or sc.get("aircraft") or "",
                           place=(sc.get("place") or {}).get("name") or "", question=(sc.get("story") or {}).get("question") or sc.get("premise") or "",
                           shots=len(sc.get("shots") or []),
                           state="filmed" if sc.get("slug") in filmed else "footage" if footage else "planned")
            except Refused as e:
                row.update(slug=name, error=str(e))
            out.append(row)
        return sorted(out, key=lambda r: -r["changed"])

    def create_free(self, name):
        """Like create, but takes the next free name when this one is used today."""
        base = slugify(name) or "new-flight"
        for n in range(1, 100):
            try:
                return self.create(base if n == 1 else f"{base}-{n}")
            except Refused as e:
                if e.status != 409:
                    raise
        raise Refused(409, "There are too many runs with this name today.")

    def create(self, name, copy=None):
        slug = slugify(name)
        if not slug:
            raise Refused(422, "Give the run a name with letters or digits.")
        run = f"{datetime.date.today().isoformat()}-{slug}"
        if copy:
            sc, _ = self.read(copy)
        else:
            sc = blank()
        sc.update(slug=slug, project=f"out/media/{run}", pilot=f"out/media/{run}/pilot")
        with self.lock:
            folder = os.path.join(self.root, run)
            try:
                os.makedirs(folder)
            except FileExistsError:
                raise Refused(409, f"There is already a run called {run}.") from None
            write_file(os.path.join(folder, "scenario.json"), (json.dumps(sc, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
        return run


def blank():
    """Every key `scenario.py check` asks for, and the two that let director.py film from this file."""
    return {"slug": "", "premise": "", "title": "", "aircraft": "c172", "place": {"name": ""},
            "axes": dict.fromkeys(plan.SC.AXES, ""), "date": datetime.date.today().isoformat(), "time": "17:00",
            "start": {"at": "runway", "airport": "", "runway": ""}, "legs": [], "shots": [], "hook": "", "shorts": [],
            "story": {"question": "", "answer": "", "beats": [{"beat": b, "viewer": "", "shots": []} for b in plan.SC.BEATS]}}


def data_folder():
    return os.environ.get("SIM_PILOT_DATA") or os.path.join(
        os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), ".local", "share"), "sim-pilot")


def fetch_json(url, timeout=15):
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return json.loads(r.read())


def open_meteo(points):
    """Ground heights in metres, from the service scenario.py uses. It gets coordinates only."""
    q = urllib.parse.urlencode({"latitude": ",".join(f"{a:.4f}" for a, _ in points), "longitude": ",".join(f"{b:.4f}" for _, b in points)}, safe=",")
    return fetch_json("https://api.open-meteo.com/v1/elevation?" + q)["elevation"]


class Heights:
    """Ground heights, remembered. Asking never waits: unknown points come back as None and are
    fetched in the background, 100 at a time."""

    GRID = 1000  # about 100 m, the grain of the height data

    def __init__(self, folder, fetch=open_meteo):
        self.path, self.fetch = os.path.join(folder, "heights.json"), fetch
        self.known, self.queue, self.error, self.retry = {}, {}, None, 0.0
        self.lock, self.busy = threading.Lock(), False
        try:
            with open(self.path, encoding="utf-8") as f:
                self.known = {k: v for k, v in json.load(f).items() if plan.number(v)}
        except (OSError, ValueError, AttributeError):
            pass

    def __call__(self, points):
        with self.lock:
            keys = [f"{round(a * self.GRID)},{round(b * self.GRID)}" for a, b in points]
            # The newest question first. Points of much older routes are not worth fetching any more.
            wanted = [k for k in dict.fromkeys([*keys, *self.queue]) if k not in self.known]
            self.queue = dict.fromkeys(wanted[:3000])
            if self.queue and not self.busy and time.time() >= self.retry:
                self.busy = True
                threading.Thread(target=self.work, daemon=True).start()
            return [self.known.get(k) for k in keys]

    def work(self):
        while True:
            with self.lock:
                part = list(self.queue)[:100]
                if not part:
                    self.busy = False
                    known = dict(self.known)
                    break
            try:
                got = self.fetch([tuple(int(x) / self.GRID for x in k.split(",")) for k in part])
                if len(got) != len(part) or not all(plan.number(g) for g in got):
                    raise ValueError("an incomplete answer")
            except Exception as e:  # the network, or a strange answer: say so, and try again later
                with self.lock:
                    self.error, self.retry, self.busy = str(e), time.time() + 30, False
                return
            with self.lock:
                self.error = None
                self.known.update(zip(part, got))
                for k in part:
                    self.queue.pop(k, None)
        try:
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            write_file(self.path, json.dumps(known).encode())
        except OSError:
            pass  # only a cache

    def state(self):
        with self.lock:
            return {"fetching": self.busy, "error": self.error}


class Airports:
    """Airports the simulator has described once, so planning works later without it."""

    def __init__(self, folder):
        self.folder, self.known = os.path.join(folder, "airports"), {}

    def __call__(self, icao):
        icao = str(icao).upper()
        if not re.fullmatch(r"[A-Z0-9]{2,8}", icao):
            return None
        if icao not in self.known:
            try:
                with open(os.path.join(self.folder, icao + ".json"), encoding="utf-8") as f:
                    self.known[icao] = json.load(f)
            except (OSError, ValueError):
                return None
        return self.known[icao]

    def keep(self, icao, data):
        if not data.get("RUNWAY") or not math.isfinite(data.get("LATITUDE", math.nan)):
            raise Refused(502, f"The simulator sent no runways for {icao}.")
        os.makedirs(self.folder, exist_ok=True)
        write_file(os.path.join(self.folder, icao + ".json"), json.dumps(data).encode())
        self.known[icao] = data
