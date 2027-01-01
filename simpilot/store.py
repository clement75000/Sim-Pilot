"""The run files (<repo>/out/media/<run>/scenario.json) and what the app remembers about the world:
ground heights and airports, in the user's local data folder, never in the repository."""
import array
import datetime
import hashlib
import json
import math
import os
import re
import struct
import tempfile
import threading
import time
import urllib.parse
import urllib.request
import zlib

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


# What a run's folder holds, by what the skills write there. `keep`: hard to make again without the user or the simulator,
# so it is not ticked by default. The plan (scenario.json) goes only with the whole flight.
GROUPS = [
    ("temp", "Temporary files", "Files left half written, caches, stop signals.", False),
    ("edit", "Edit working files", "Segments and clips the cut is rendered from. Rendering again makes them again.", False),
    ("checks", "Checks and contact sheets", "Screenshots, sound tests, tests of camera moves and contact sheets made while checking.", False),
    ("logs", "Flight logs and film plans", "What the pilot and the recorder wrote, and the plans made from the scenario.", False),
    ("raw", "Raw footage", "What was filmed in the simulator. Only flying again makes it again.", True),
    ("music", "Music", "The samples, the one you picked, and the full score.", True),
    ("finals", "Finished videos and copy", "The video, the Shorts, thumbnails and the text to publish.", True),
    ("takes", "Camera moves", "The Shot Director takes made for this flight.", True),
    ("stage", "Your own flight, saved", "Saved before filming, so that Finish can put it back in the simulator.", True),
    ("lessons", "Lessons", "What was learnt on this flight.", True),
    ("other", "Other files", "What you ticked as posted, and anything the app doesn't know.", True),
]
TOP = {"raw": "raw", "segments": "edit", "edit": "edit", "edl.json": "edit", "checks": "checks", "tests": "checks", "sheets": "checks", "contact": "checks",
       "frames": "checks", "pilot": "logs", "rehearsal": "logs", "logs": "logs", "music": "music", "videos": "finals", "publish": "finals",
       "package": "finals", "thumbnails": "finals", "thumbs": "finals", "covers": "finals", "takes": "takes", "stage": "stage",
       "backup": "stage", "lessons.md": "lessons", "__pycache__": "temp", "tmp": "temp", "temp": "temp"}
TEMP = re.compile(r".*\.(tmp|part|partial|bak|cuts\.json)|STOP|ffmpeg2pass.*|~\$.*|\.~lock.*|Thumbs\.db|\.DS_Store", re.I)
FINAL = re.compile(r"(final|highlight|short|thumb|cover)[^/]*\.(mp4|mov|webm|png|jpe?g|webp|txt|md)", re.I)


def group_of(top, name, is_dir):
    """The group of a file: `top` is the first part of its path in the run's folder, `name` its own name."""
    if TEMP.fullmatch(name) or top in ("__pycache__", "tmp", "temp"):
        return "temp"
    if top == "publish" and name == "posted.json":
        return "other"  # the videos may go to free space, but not what is known of them
    if top in TOP:
        return TOP[top]
    if not is_dir and FINAL.fullmatch(top):
        return "finals"
    if not is_dir and top.lower().endswith(".json"):
        return "logs"  # film.json, rehearsal.json, a seat: made from the scenario
    return "other"


def walk(root):
    """Every file under root, as (path, size). Links are listed, never followed."""
    try:
        entries = list(os.scandir(root))
    except OSError:
        return
    for e in entries:
        try:
            if e.is_dir(follow_symlinks=False) and not e.is_symlink() and not getattr(e, "is_junction", lambda: False)():
                yield from walk(e.path)
            else:
                yield e.path, e.stat(follow_symlinks=False).st_size
        except OSError:
            continue


def remove_file(path):
    for left in range(10, -1, -1):  # Windows refuses for a moment while someone reads it
        try:
            os.remove(path)
            return True
        except FileNotFoundError:
            return True
        except PermissionError:
            if not left:
                return False
            try:
                os.chmod(path, 0o600)  # read-only files can't be removed on Windows
            except OSError:
                pass
            time.sleep(0.05)
        except OSError:
            return False


def slugify(text):
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:60].strip("-")


class Runs:
    def __init__(self, repo):
        self.lock = threading.Lock()
        self.use(repo)

    def use(self, repo):
        """Keeps the flights in this folder. None: not chosen yet, so there are none and the page asks."""
        self.repo = os.path.abspath(repo) if repo else ""
        self.root = os.path.join(self.repo, "out", "media") if repo else ""
        self.ledger = os.environ.get("MEDIA_LEDGER") or os.path.join(self.root, "scenarios.jsonl")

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

    def outputs(self, run):
        """What the run's folder holds, by group: {key: {"files", "size", "paths"}}. The scenario is not in any group."""
        root, out = self.folder(run), {k: {"files": 0, "size": 0, "paths": []} for k, *_ in GROUPS}
        for path, size in walk(root):
            rel = os.path.relpath(path, root).replace(os.sep, "/")
            if rel == "scenario.json":
                continue
            top = rel.split("/")[0]
            g = out[group_of(top, rel.split("/")[-1], "/" in rel)]
            g["files"] += 1
            g["size"] += size
            g["paths"].append(path)
        return out

    def remove(self, run, keys):
        """Deletes the files of these groups, then the folders left empty. Returns (files, bytes, paths that stayed)."""
        root, found = self.folder(run), self.outputs(run)
        files = size = 0
        stayed = []
        with self.lock:
            for k in keys:
                for path in found[k]["paths"]:
                    try:
                        n = os.lstat(path).st_size
                    except OSError:
                        continue
                    if remove_file(path):
                        files, size = files + 1, size + n
                    else:
                        stayed.append(os.path.relpath(path, root).replace(os.sep, "/"))
            for folder, dirs, _ in os.walk(root, topdown=False):
                if folder != root:
                    try:
                        os.rmdir(folder)  # only when empty
                    except OSError:
                        pass
        return files, size, stayed

    def delete(self, run):
        """The whole flight: every file, then its folder. Returns (files, bytes, paths that stayed)."""
        root = self.folder(run)
        files, size, stayed = self.remove(run, [k for k, *_ in GROUPS])
        if not stayed:
            n = os.path.getsize(self.file(run)) if os.path.isfile(self.file(run)) else 0
            if remove_file(self.file(run)):
                files, size = files + 1, size + n
            try:
                os.rmdir(root)
            except OSError:
                stayed.append("")
        return files, size, stayed

    def blank_plan(self, run):
        """The scenario back to an empty one, with the same name and folders."""
        with self.lock:
            try:
                old, _ = self.read(run)
            except Refused:
                old = {}
            sc = blank()
            sc.update(slug=str(old.get("slug") or slugify(run[11:]) or run), project=f"out/media/{run}", pilot=f"out/media/{run}/pilot")
            data = (json.dumps(sc, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
            write_file(self.file(run), data)
            return hashlib.sha256(data).hexdigest()[:16]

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


def remembered_repo(folder):
    """The folder whose out/media holds the runs, as last chosen, or None."""
    try:
        with open(os.path.join(folder, "settings.json"), encoding="utf-8") as f:
            repo = json.load(f).get("repo")
        return repo if isinstance(repo, str) else None
    except (OSError, ValueError, AttributeError):
        return None


def remember_repo(folder, repo):
    path = os.path.join(folder, "settings.json")
    try:
        with open(path, encoding="utf-8") as f:
            settings = json.load(f)
    except (OSError, ValueError):
        settings = {}
    os.makedirs(folder, exist_ok=True)
    write_file(path, json.dumps({**(settings if isinstance(settings, dict) else {}), "repo": repo}).encode("utf-8"))


def suggested_repo(folder):
    """What the page proposes when no folder is in use: the last one, or a new one in the user's own folder."""
    return remembered_repo(folder) or os.path.join(os.path.expanduser("~"), "Sim Pilot")


def typed_repo(text):
    """The folder the user typed, made if it isn't there. The runs always go to its out/media, where the skill
    looks for them, so a path that already ends there means the folder above."""
    text = str(text or "").strip().strip('"').strip()
    if not text or "\0" in text or not os.path.isabs(text):
        raise Refused(422, "Write the whole path of the folder, such as " + (r"D:\Flights." if os.name == "nt" else "/home/me/flights."))
    path = os.path.normpath(text)
    above, last = os.path.split(path)
    if last.lower() == "media" and os.path.basename(above).lower() == "out":
        path = os.path.dirname(above)
    try:
        os.makedirs(os.path.join(path, "out", "media"), exist_ok=True)
        with tempfile.TemporaryFile(dir=os.path.join(path, "out", "media")):
            pass
    except OSError as e:
        raise Refused(422, f"Flights can't be saved in {path}: {e.strerror or e}.") from None
    return path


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
        self.lock, self.saving, self.busy = threading.Lock(), threading.Lock(), False
        try:
            with open(self.path, encoding="utf-8") as f:
                self.known = {k: v for k, v in json.load(f).items() if plan.number(v)}
        except (OSError, ValueError, AttributeError):
            pass

    def key(self, lat, lon):
        return f"{round(lat * self.GRID)},{round(lon * self.GRID)}"

    def __call__(self, points):
        with self.lock:
            keys = [self.key(a, b) for a, b in points]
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
                    break
            try:
                got = self.get(part)
            except Exception as e:  # the network, or a strange answer: say so, and try again later
                with self.lock:
                    self.error, self.retry, self.busy = str(e), time.time() + 30, False
                return
            with self.lock:
                self.error = None
                self.known.update(zip(part, got))
                for k in part:
                    self.queue.pop(k, None)
        self.save()

    def get(self, keys):
        """Asks the service, now, for the heights at these keys: all of them, or an error."""
        got = self.fetch([tuple(int(x) / self.GRID for x in k.split(",")) for k in keys])
        if len(got) != len(keys) or not all(plan.number(g) for g in got):
            raise ValueError("an incomplete answer")
        return got

    def save(self):
        with self.saving:
            with self.lock:
                known = dict(self.known)
            try:
                os.makedirs(os.path.dirname(self.path), exist_ok=True)
                write_file(self.path, json.dumps(known).encode())
            except OSError:
                pass  # only a cache

    def state(self):
        with self.lock:
            return {"fetching": self.busy, "error": self.error}


def terrain_tile(z, x, y):
    """A square of the public terrain tiles, as the PNG it is kept in. It gets the number of the square only."""
    with urllib.request.urlopen(f"https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png", timeout=15) as r:
        return r.read()


def tile_heights(png):
    """The heights in such a square, in metres, row by row from its north-west corner: each pixel's colour is a height."""
    head, size, at, packed = png[:8], Relief.TILE, 8, b""
    if head != b"\x89PNG\r\n\x1a\n" or struct.unpack(">IIBBBBB", png[16:29]) != (size, size, 8, 2, 0, 0, 0):
        raise ValueError("not a terrain tile")
    while at < len(png):
        n, kind = struct.unpack(">I4s", png[at:at + 8])
        if kind == b"IDAT":
            packed += png[at + 8:at + 8 + n]
        at += 12 + n
    raw, wide, out = zlib.decompress(packed), size * 3, array.array("f")
    if len(raw) != size * (wide + 1):
        raise ValueError("not a whole terrain tile")
    above = bytes(wide)
    for r in range(size):
        how, line = raw[r * (wide + 1)], bytearray(raw[r * (wide + 1) + 1:(r + 1) * (wide + 1)])
        if how == 1:
            for i in range(3, wide):
                line[i] = (line[i] + line[i - 3]) & 255
        elif how == 2:
            line = bytearray((a + b) & 255 for a, b in zip(line, above))
        elif how == 3:
            for i in range(wide):
                line[i] = (line[i] + ((line[i - 3] if i > 2 else 0) + above[i] >> 1)) & 255
        elif how == 4:
            for i in range(wide):
                a, b, c = (line[i - 3], above[i], above[i - 3]) if i > 2 else (0, above[i], 0)
                p, q, o = abs(b - c), abs(a - c), abs(a + b - 2 * c)
                line[i] = (line[i] + (a if p <= q and p <= o else b if q <= o else c)) & 255
        out.extend(line[i] * 256 + line[i + 1] + line[i + 2] / 256 - 32768 for i in range(0, wide, 3))
        above = line
    return out


class Relief:
    """The ground around a route, as a grid of heights to draw. It is only a picture: the safety check asks `Heights`
    for its own points. The two share nothing, since a picture needs thousands of points and the service `Heights` asks
    allows only a few thousand an hour. This one comes from map squares of 256 by 256 heights, kept on disk."""

    GRID = 1000  # lines per degree
    MOST = 40000  # points in a grid
    STEPS = (*range(1, 16), *(k * 2 ** n for n in range(1, 10) for k in range(8, 16)), 8192)  # in 0.001°
    ROOM = 4  # the edge moves by this many steps, so a small change of the route keeps the grid
    TILE, TILES, KEPT = 256, 32, 300  # heights along a square, squares in a picture, squares on disk

    def __init__(self, folder, fetch=terrain_tile):
        self.folder, self.fetch = os.path.join(folder, "relief"), fetch
        self.known, self.queue, self.error, self.retry = {}, [], None, 0.0
        self.last = (None, None)  # the last whole picture: it is asked for again and again
        self.lock, self.busy = threading.Lock(), False

    def grid(self, south, west, north, east):
        """The grid that covers this box with room around it: (first row, first column, row step, column step,
        rows, columns), in 0.001°. It keeps to fixed lines, so a waypoint moved a little keeps the same grid."""
        if east < west:  # across the 180° line
            east += 360
        shrink = max(math.cos(math.radians(round((south + north) / 2))), 0.05)  # a degree of longitude is this much shorter
        side = max(0.02, 0.15 * max(north - south, (east - west) * shrink))
        south, north = max(-90, south - side), min(90, north + side)
        west, east = west - side / shrink, east + side / shrink
        if east - west > 360:
            west, east = -180, 180
        unit = self.GRID
        for step in self.STEPS:
            across = min(self.STEPS, key=lambda s: abs(s - step / shrink))
            down, over = step * self.ROOM, across * self.ROOM
            row, col = max(math.floor(south * unit / down) * down, -90 * unit), math.floor(west * unit / over) * over
            rows = math.ceil((north * unit - row) / down) * self.ROOM + 1
            cols = math.ceil((east * unit - col) / over) * self.ROOM + 1
            while row + (rows - 1) * step > 90 * unit:  # not past the pole
                rows -= 1
            if rows * cols <= self.MOST:
                break
        return row, col, step, across, rows, cols

    def squares(self, row, col, down, over, rows, cols):
        """Which squares cover the grid: (zoom, the grid's columns and rows as pixels counted from the map's north-west corner)."""
        def pixel(lat):
            lat = math.radians(max(-85.05, min(85.05, lat)))  # the map ends there
            return (1 - math.asinh(math.tan(lat)) / math.pi) / 2

        xs = [((col + c * over) / self.GRID + 180) / 360 for c in range(cols)]
        ys = [pixel((row + r * down) / self.GRID) for r in range(rows)]
        for z in range(13, -1, -1):  # as fine as the grid, and no finer
            n = self.TILE * 2 ** z
            wide = (math.floor(xs[-1] * n) // self.TILE - math.floor(xs[0] * n) // self.TILE + 2) * (math.floor(ys[0] * n) // self.TILE - math.floor(ys[-1] * n) // self.TILE + 2)
            if z == 0 or (wide <= self.TILES and 360 / n >= over / self.GRID / 2):
                return z, [x * n - 0.5 for x in xs], [max(0, min(y * n - 0.5, n - 1.001)) for y in ys]  # a height is at the middle of its pixel

    def __call__(self, south, west, north, east):
        """Never waits. `heights` are in metres, row by row from the south-west corner, and None until all are there.
        `lon` may pass 180 for a route across that line."""
        shape = self.grid(south, west, north, east)
        row, col, down, over, rows, cols = shape
        out = {"lat": row / self.GRID, "lon": col / self.GRID, "lat_step": down / self.GRID, "lon_step": over / self.GRID, "rows": rows, "cols": cols}
        with self.lock:
            if self.last[0] == shape:
                return {**out, "heights": self.last[1], "error": None}
        z, xs, ys = self.squares(*shape)
        size, around = self.TILE, self.TILE * 2 ** z
        across = [(math.floor(x) % around, (math.floor(x) + 1) % around, x % 1) for x in xs]
        along = [(int(y), min(int(y) + 1, around - 1), y - int(y)) for y in ys]
        need = list(dict.fromkeys((z, x // size, y // size) for y0, y1, _ in along for y in (y0, y1) for x0, x1, _ in across for x in (x0, x1)))
        with self.lock:
            self.queue = [k for k in need if k not in self.known]  # only the newest question is worth fetching
            if self.queue:
                if not self.busy and time.time() >= self.retry:
                    self.busy, self.error = True, None
                    threading.Thread(target=self.work, daemon=True).start()
                return {**out, "heights": None, "error": self.error}
            tiles = {k: self.known.pop(k) for k in need}
            self.known.update(tiles)  # the latest last
            for k in list(self.known)[:-2 * self.TILES]:
                del self.known[k]
        heights = []
        for y0, y1, v in along:
            up, low = [{x: tiles[z, x, y // size] for x in {x // size for a, b, _ in across for x in (a, b)}} for y in (y0, y1)]
            a, b = y0 % size * size, y1 % size * size
            for x0, x1, u in across:
                p, q, i, j = x0 // size, x1 // size, x0 % size, x1 % size
                heights.append(round((up[p][a + i] * (1 - u) + up[q][a + j] * u) * (1 - v) + (low[p][b + i] * (1 - u) + low[q][b + j] * u) * v, 1))
        with self.lock:
            self.last = (shape, heights)
        return {**out, "heights": heights, "error": None}

    def work(self):
        while True:
            with self.lock:
                if not self.queue:
                    self.busy = False
                    return
                key = self.queue[0]
            try:
                got = self.square(key)
            except Exception as e:  # the network, or a strange answer: the picture can wait
                with self.lock:
                    self.error, self.retry, self.busy = str(e), time.time() + 30, False
                return
            with self.lock:
                self.known[key] = got
                self.queue = [k for k in self.queue if k != key]

    def square(self, key):
        path = os.path.join(self.folder, "-".join(map(str, key)) + ".png")
        try:
            with open(path, "rb") as f:
                return tile_heights(f.read())
        except (OSError, ValueError, zlib.error, struct.error):
            pass
        png = self.fetch(*key)
        got = tile_heights(png)
        try:
            os.makedirs(self.folder, exist_ok=True)
            write_file(path, png)
            old = sorted((e.stat().st_mtime, e.path) for e in os.scandir(self.folder) if e.name.endswith(".png"))
            for _, p in old[:-self.KEPT]:
                os.remove(p)
        except OSError:
            pass  # only a cache
        return got


def open_meteo_zone(lat, lon):
    return fetch_json("https://api.open-meteo.com/v1/forecast?" + urllib.parse.urlencode({"latitude": lat, "longitude": lon, "timezone": "auto"}))["timezone"]


class Zones:
    """The time zone of a place, to know where the sun is at a local time. Asked once for each place, to about 10 km."""

    def __init__(self, folder, fetch=open_meteo_zone):
        self.path, self.fetch, self.lock = os.path.join(folder, "zones.json"), fetch, threading.Lock()
        try:
            with open(self.path, encoding="utf-8") as f:
                self.known = {k: v for k, v in json.load(f).items() if isinstance(v, str)}
        except (OSError, ValueError, AttributeError):
            self.known = {}

    def __call__(self, lat, lon):
        """Its name, such as Europe/Vienna, or None when it can't be asked now."""
        lat, lon = round(lat, 1), round(lon, 1)
        key = f"{lat},{lon}"
        with self.lock:
            if key not in self.known:
                try:
                    zone = self.fetch(lat, lon)
                except (OSError, ValueError, KeyError):
                    return None
                if not isinstance(zone, str):
                    return None
                self.known[key] = zone
                try:
                    os.makedirs(os.path.dirname(self.path), exist_ok=True)
                    write_file(self.path, json.dumps(self.known).encode())
                except OSError:
                    pass  # only a cache
            return self.known[key]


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
