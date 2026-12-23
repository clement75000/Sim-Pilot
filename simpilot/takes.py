"""Every camera move that can be filmed: Shot Director's own takes and sequences, its packs, the player's saved files, the
skill's, and the ones made in this app. Nothing is listed by hand: a take added to any of these places appears by itself.

Shot Director's own come from its checkout beside this repository (or SD_REPO), read live with its own code; else from
the installed add-on, which ships them as packs in `takes/`; else from built-in.sdpack here, a copy of those lists.
To renew that copy: python -m simpilot.takes
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import threading
import time

from . import skill, store

HERE = os.path.dirname(os.path.abspath(__file__))
COPY, JOB = os.path.join(HERE, "built-in.sdpack"), os.path.join(HERE, "takes_job.mjs")
AREA = 8192  # the client data area a play command must fit in (the skill's director.py)
VERSION = 5  # the take format this app writes and checks: docs/take-format.md in Shot Director
OWN = "Shot Director"
_auto = object()


# Finding Shot Director ------------------------------------------------------------------------------------
def is_checkout(folder):
    return os.path.isfile(os.path.join(folder, "packages", "take-format", "src", "index.ts"))


def find_checkout():
    if "SD_REPO" in os.environ:
        given = os.environ["SD_REPO"]
        return os.path.abspath(given) if given and is_checkout(given) else None
    beside = os.path.join(os.path.dirname(os.path.dirname(HERE)), "Shot-Director")
    return beside if is_checkout(beside) else None


def find_installed():
    """(folders of packs the add-on ships, folders of the player's own files), for each edition of the simulator here."""
    roaming, local = os.environ.get("APPDATA"), os.environ.get("LOCALAPPDATA")
    configs, works = [], []
    if roaming:
        for name in ("Microsoft Flight Simulator", "Microsoft Flight Simulator 2024"):
            configs.append(os.path.join(roaming, name))
        works += [os.path.join(roaming, "Microsoft Flight Simulator", "Packages", "shot-director", "work"),
                  os.path.join(roaming, "Microsoft Flight Simulator 2024", "WASM", "MSFS2024", "shot-director", "work")]
    if local:
        for name in ("Microsoft.FlightSimulator_8wekyb3d8bbwe", "Microsoft.Limitless_8wekyb3d8bbwe"):
            configs.append(os.path.join(local, "Packages", name, "LocalCache"))
        works += [os.path.join(local, "Packages", "Microsoft.FlightSimulator_8wekyb3d8bbwe", "LocalState", "packages", "shot-director", "work"),
                  os.path.join(local, "Packages", "Microsoft.Limitless_8wekyb3d8bbwe", "LocalState", "WASM", "MSFS2024", "shot-director", "work")]
    shipped = []
    for folder in configs:
        try:
            with open(os.path.join(folder, "UserCfg.opt"), encoding="utf-8", errors="replace") as f:
                m = re.search(r'^\s*InstalledPackagesPath\s+"([^"]+)"', f.read(), re.M)
        except OSError:
            continue
        if m:
            shipped.append(os.path.join(m.group(1), "Community", "shot-director", "takes"))
    return shipped, [os.path.join(w, n) for w in works for n in ("Inbox", "Exports")]


# Reading and checking takes -------------------------------------------------------------------------------
def length(take, hold=None):
    """How long it plays. Only a take that `holds` listens to the hold time, and then every shot lasts that long."""
    if take.get("holds") and hold is not None:
        return len(take["shots"]) * min(30.0, max(2.0, hold))
    return sum(s["durationSec"] for s in take["shots"])


def command_size(take, **more):
    """Bytes of the command director.py sends to play it."""
    return len(json.dumps({"v": 1, "id": 10000, "op": "play", "take": take, **more}, separators=(",", ":")).encode())


def digest(take):
    """The same for the same camera move: the format's version number and who signs it change nothing."""
    return hashlib.sha256(json.dumps({k: v for k, v in take.items() if k not in ("version", "author")}, sort_keys=True).encode()).hexdigest()[:16]


def usable(take):
    """Whether the app can list and play it: Shot Director checks the rest itself."""
    try:
        return bool(re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}", take["id"])) and isinstance(take["title"], str) and isinstance(take.get("when") or {}, dict) \
            and length(take) > 0 and isinstance(take["fit"], dict)
    except (KeyError, TypeError, AttributeError):
        return False


def read(path):
    """(pack title or None, the takes) of a .sdtake, .sdpack or take .json file. Nothing when it can't be read."""
    try:
        with open(path, encoding="utf-8-sig") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return None, []
    return unpack(d)


def unpack(d):
    if not isinstance(d, dict):
        return None, []
    if isinstance(d.get("takes"), list):
        return str(d.get("title") or "Pack"), [t for t in d["takes"] if usable(t)]
    return None, [d] if usable(d) else []


def entry(take, source, group):
    return {"title": take["title"], "description": take.get("description") or "", "when": take.get("when") or {}, "sec": round(length(take), 1),
            "shots": len(take["shots"]), "source": source, "group": group, "take": take}


def group_of(take):
    """Where one of Shot Director's own goes in the list."""
    if "sequence" in (take.get("tags") or []):
        return "Sequences"
    ground = (take.get("when") or {}).get("onGround")
    return f"{OWN}, " + ("anywhere" if ground is None else "on the ground" if ground else "in the air")


SKYHAWK = {"wingspanM": 11, "lengthM": 8.3, "noseM": 2.4, "scaleBy": "wingspan"}  # what the skill's epic-* takes are drawn on
EASE, ENGINES, GEAR = ("linear", "inOut", "in", "out"), [f"engine{n}" for n in range(1, 5)], ["gearNose", "gearLeft", "gearRight"]
ROLES = ["captain", "first-officer", "window-left", "window-right", "wing-left", "wing-right", "engine-left", "engine-right", "tail", "belly"]


def check(take):
    """What is wrong with a take by the format's rules (docs/take-format.md), or None."""
    def need(ok, what):
        if not ok:
            raise ValueError(what)

    def keys(o, at, must, may=()):
        need(isinstance(o, dict), f"{at} is not an object")
        need(not set(o) - set(must) - set(may), f"{at} has a key that doesn't exist: {', '.join(sorted(set(o) - set(must) - set(may)))}")
        need(set(must) <= set(o), f"{at} has no {', '.join(sorted(set(must) - set(o)))}")

    def num(v, lo, hi, at):
        need(isinstance(v, (int, float)) and not isinstance(v, bool) and lo <= v <= hi, f"{at} is not a number from {lo} to {hi}")

    def point(v, at):
        need(isinstance(v, list) and len(v) == 3, f"{at} is not [x, y, z]")
        for n in v:
            num(n, -2000, 2000, at)

    def words(v, top, at, least=0):
        need(isinstance(v, str) and least <= len(v) <= top, f"{at} is not a text of {least} to {top} characters")

    try:
        keys(take, "the take", ("format", "version", "id", "title", "when", "fit", "shots"), ("description", "author", "license", "tags", "holds"))
        need(take["format"] == "shot-director/take" and take["version"] in range(2, VERSION + 1), "it is not a take this app knows")
        need(isinstance(take["id"], str) and re.fullmatch(r"[a-z0-9][a-z0-9-]{0,63}", take["id"]), "its id is not made of small letters, digits and dashes")
        words(take["title"], 60, "the title", 1)
        need(take["title"].strip() == take["title"], "the title starts or ends with a space")
        for k, top in (("description", 280), ("author", 60), ("license", 40)):
            if k in take:
                words(take[k], top, f"the {k}")
        tags = take.get("tags", [])
        need(isinstance(tags, list) and len(tags) <= 12, "it has more than 12 tags")
        for t in tags:
            words(t, 24, "a tag", 1)
        need(isinstance(take.get("holds", False), bool), "holds is not true or false")
        w = take["when"]
        keys(w, "when", (), ("onGround", "minGroundSpeedKt", "maxGroundSpeedKt", "aircraft"))
        need(isinstance(w.get("onGround", False), bool), "onGround is not true or false")
        for k in ("minGroundSpeedKt", "maxGroundSpeedKt"):
            if k in w:
                num(w[k], 0, 1000, k)
        need(w.get("minGroundSpeedKt", 0) <= w.get("maxGroundSpeedKt", 1000), "its lowest speed is above its highest")
        if "aircraft" in w:
            need(isinstance(w["aircraft"], list) and 1 <= len(w["aircraft"]) <= 16, "aircraft is not a list of 1 to 16 types")
            for a in w["aircraft"]:
                words(a, 32, "an aircraft type", 1)
        f = take["fit"]
        keys(f, "fit", ("wingspanM", "lengthM", "noseM", "scaleBy"), ("points",))
        num(f["wingspanM"], 1, 120, "the wingspan")
        num(f["lengthM"], 1, 120, "the length")
        num(f["noseM"], -120, 120, "the nose")
        need(f["scaleBy"] in ("none", "wingspan", "length"), "scaleBy is not none, wingspan or length")
        if "points" in f:
            keys(f["points"], "points", (), ENGINES + GEAR)
            for k, p in f["points"].items():
                point(p, k)
        need(isinstance(take["shots"], list) and 1 <= len(take["shots"]) <= 64, "it needs 1 to 64 shots")
        for n, s in enumerate(take["shots"], 1):
            at = f"shot {n}"
            need(isinstance(s, dict), f"{at} is not an object")
            kind, camera = s.get("kind"), ("ease", "look")
            if kind == "orbit":
                keys(s, at, ("kind", "durationSec", "radius", "height", "fromDeg", "toDeg"), camera)
                num(s["radius"], 0, 2000, f"{at}: radius")
                num(s["height"], -2000, 2000, f"{at}: height")
                num(s["fromDeg"], -1080, 1080, f"{at}: fromDeg")
                num(s["toDeg"], -1080, 1080, f"{at}: toDeg")
            elif kind == "path":
                keys(s, at, ("kind", "durationSec", "keys"), (*camera, "fromGround", "near"))
                need(isinstance(s["keys"], list) and 2 <= len(s["keys"]) <= 64, f"{at} needs 2 to 64 keys")
                for k in s["keys"]:
                    point(k, f"{at}: a key")
                need(isinstance(s.get("fromGround", False), bool), f"{at}: fromGround is not true or false")
                need("near" not in s or s["near"] in ENGINES + GEAR, f"{at} is near a point that doesn't exist")
            elif kind == "fixed":
                keys(s, at, ("kind", "durationSec", "anchor"), camera)
                keys(s["anchor"], f"{at}: anchor", ("side", "up", "aboveGround"), ("ahead", "aheadSec"))
                num(s["anchor"].get("ahead", 0), -2000, 2000, f"{at}: ahead")
                num(s["anchor"].get("aheadSec", 0), 0, 120, f"{at}: aheadSec")
                num(s["anchor"]["side"], -2000, 2000, f"{at}: side")
                num(s["anchor"]["up"], -2000, 2000, f"{at}: up")
                need(isinstance(s["anchor"]["aboveGround"], bool), f"{at}: aboveGround is not true or false")
            elif kind == "view":
                keys(s, at, ("kind", "durationSec", "view"))
                keys(s["view"], f"{at}: view", ("type", "index"), ("role",))
                need(s["view"]["type"] in ("pilot", "instrument", "quickview", "externalQuickview", "fixed"), f"{at}: no such type of view")
                num(s["view"]["index"], 0, 99, f"{at}: index")
                need(isinstance(s["view"]["index"], int), f"{at}: index is not a whole number")
                need("role" not in s["view"] or s["view"]["role"] in ROLES, f"{at}: no such role")
            else:
                need(False, f"{at} is of a kind that doesn't exist")
            num(s["durationSec"], 0.5, 600, f"{at}: its length")
            need(s.get("ease", "inOut") in EASE, f"{at}: no such ease")
            if "look" in s:
                look = s["look"]
                need(isinstance(look, dict), f"{at}: look is not an object")
                if look.get("kind") == "target":
                    keys(look, f"{at}: look", ("kind", "point"), ("leadSec",))
                    point(look["point"], f"{at}: look")
                    num(look.get("leadSec", 0), 0, 30, f"{at}: leadSec")
                else:
                    keys(look, f"{at}: look", ("kind", "pitch", "heading"))
                    need(look["kind"] == "direction", f"{at}: no such look")
                    num(look["pitch"], -89, 89, f"{at}: pitch")
                    num(look["heading"], -180, 180, f"{at}: heading")
        need(command_size(take, holdSec=30, maxDistanceM=20000) < AREA, "it is too long to be sent to Shot Director")
    except ValueError as e:
        return str(e)
    except TypeError:
        return "one of its values is of the wrong kind"
    return None


def build(answer, base, known):
    """A take from what Claude answered ({"title", "description", "large", "json"}): the app sets the rest. `base` is the take it is
    a variant of, `known` the entries there are. Returns (take, id of the same take when it was kept already). Raises ValueError."""
    given = json.loads(answer["json"])
    if not isinstance(given, dict) or set(given) - {"when", "shots", "holds"}:
        raise ValueError("it holds more than when, shots and holds")
    title = " ".join(str(answer["title"]).split())[:56].strip()
    out = {"format": "shot-director/take", "version": VERSION, "id": "", "title": title, "description": " ".join(str(answer.get("description") or "").split())[:280],
           "license": "CC0-1.0", "tags": (["epic"] if answer.get("large") else []) + (["sequence"] if len(given.get("shots") or []) > 1 else []),
           "when": given.get("when") or {}, "fit": base["fit"] if base else SKYHAWK, "shots": given.get("shots")}
    if given.get("holds"):
        out["holds"] = True
    moves = lambda t: json.dumps([t["when"], t["fit"], t["shots"], t.get("holds", False)], sort_keys=True)
    kept = next((k for k, e in known.items() if e["source"] == "made" and moves(e["take"]) == moves(out)), None)
    if kept:
        return known[kept]["take"], kept
    names = {e["title"].lower() for e in known.values()}
    slug = ("epic-" if answer.get("large") else "") + (store.slugify(title)[:50].strip("-") or "camera-move")
    n = 1
    while out["title"].lower() in names or slug + (f"-{n}" if n > 1 else "") in known:
        n += 1
        out["title"] = f"{title} {n}"
    out["id"] = slug + (f"-{n}" if n > 1 else "")
    wrong = check(out)
    if wrong:
        raise ValueError(wrong)
    out["version"] = oldest_version(out)
    return out, None


def oldest_version(take):
    """The oldest format version that holds it, from 4 on (what Shot Director 0.1.1 reads)."""
    gear = any(s.get("near") in GEAR for s in take["shots"]) or any(k in GEAR for k in take["fit"].get("points") or {})
    return 5 if gear else 4


# The library ----------------------------------------------------------------------------------------------
class Library:
    """All takes but those of one run: {id: entry}. Files are looked at again at most every 2 s, and read again when they changed."""

    def __init__(self, data, checkout=_auto, installed=_auto, node=None):
        self.data, self.node = data, node
        self.checkout = find_checkout() if checkout is _auto else checkout
        self.shipped, self.player = find_installed() if installed is _auto else installed
        self.made = os.path.join(data, "takes")
        self.kept = os.path.join(data, "shot-director-takes.json")  # what the checkout said last
        self.lock, self.looked, self.stamp, self.known, self.error = threading.RLock(), 0.0, None, {}, None
        self.tried = (None, 0.0)

    def program(self):
        node = self.node or shutil.which("node")
        if not node:
            raise OSError("Node.js is not installed")
        return node

    def job(self, *args, given=None):
        """Runs takes_job.mjs on the checkout. Raises OSError or ValueError with the reason."""
        try:
            r = subprocess.run([self.program(), JOB, self.checkout, *args], input=given, capture_output=True, text=True, encoding="utf-8", errors="replace",
                               timeout=30, cwd=HERE, creationflags=0x08000000 if os.name == "nt" else 0)
        except subprocess.TimeoutExpired:
            raise OSError("Node.js did not answer in 30 s") from None
        if r.returncode:
            lines = [x.strip() for x in r.stderr.splitlines() if x.strip()]
            raise OSError(next((x for x in lines if "Error" in x), "Node.js stopped without a reason")[:300])
        return json.loads(r.stdout)

    # What it looks at ---------------------------------------------------------------------------------------
    @staticmethod
    def files(folder, *ends):
        try:
            return sorted((e.path, e.stat().st_mtime_ns, e.stat().st_size) for e in os.scandir(folder) if e.name.lower().endswith(ends) and e.is_file())
        except OSError:
            return []

    def sources(self):
        """The take-format sources of the checkout: its takes change only with them."""
        if not self.checkout:
            return []
        return [f for f in self.files(os.path.join(self.checkout, "packages", "take-format", "src"), ".ts") if not f[0].endswith(".test.ts")]

    def packs(self):
        root = os.path.join(self.checkout, "packs") if self.checkout else None
        try:
            folders = sorted(e.path for e in os.scandir(root) if e.is_dir()) if root else []
        except OSError:
            folders = []
        return [f for d in folders for f in self.files(d, ".sdpack")]

    def look(self):
        return {"sources": self.sources(), "packs": self.packs(), "shipped": [f for d in self.shipped for f in self.files(d, ".sdpack")],
                "player": [f for d in self.player for f in self.files(d, ".sdtake", ".sdpack")], "made": self.files(self.made, ".json"),
                "skill": self.files(os.path.join(skill.find(), "takes"), ".json")}

    def built_in(self, seen):
        """Shot Director's own takes: from the checkout, else the installed add-on, else the copy here."""
        if seen["sources"]:
            mark = hashlib.sha256(json.dumps(seen["sources"]).encode()).hexdigest()
            try:
                with open(self.kept, encoding="utf-8") as f:
                    kept = json.load(f)
            except (OSError, ValueError):
                kept = {}
            if not isinstance(kept, dict):
                kept = {}
            if kept.get("mark") == mark:
                self.error = None
                return unpack(kept.get("pack"))[1]
            if self.tried[0] != mark or time.time() - self.tried[1] > 60:  # a checkout that can't be read is tried once a minute
                self.tried = (mark, time.time())
                try:
                    pack = self.job()
                    found = unpack(pack)[1]
                    if not found:
                        raise ValueError("it gave no takes")
                    self.error = None
                    os.makedirs(self.data, exist_ok=True)
                    store.write_file(self.kept, json.dumps({"mark": mark, "pack": pack}).encode())
                    return found
                except (OSError, ValueError) as e:
                    self.error = f"Shot Director's takes could not be read from its folder, so the list may be older: {e}"
            found = unpack(kept.get("pack"))[1]
            if found:
                return found
        shipped = [f[0] for f in seen["shipped"] if os.path.basename(f[0]) == "built-in.sdpack"]
        return next((t for t in (read(p)[1] for p in shipped) if t), None) or read(COPY)[1]

    def all(self):
        with self.lock:
            if self.known and time.time() - self.looked < 2:
                return self.known
            seen = self.look()
            stamp = json.dumps(seen)
            if stamp != self.stamp or (self.error and time.time() - self.tried[1] > 60):
                self.known = self.gather(seen)
                self.stamp = stamp
            self.looked = time.time()
            return self.known

    def gather(self, seen):
        out = {}
        for t in self.built_in(seen):
            out[t["id"]] = entry(t, OWN, group_of(t))
        for path, *_ in [f for f in seen["shipped"] if os.path.basename(f[0]) != "built-in.sdpack"] + seen["packs"]:
            title, found = read(path)
            for t in found:
                if out.get(t["id"], {}).get("source") != OWN:
                    out[t["id"]] = entry(t, "pack", f"{title} pack")
        for path, *_ in seen["skill"]:
            for t in read(path)[1]:
                name = os.path.basename(path)[:-5]  # shots name it by its file, as director.py does
                out[name] = entry(t, "skill", "Large scale" if name.startswith("epic-") else "For one aircraft")
        for kind, group in (("player", "Your own, from Shot Director"), ("made", "Made here")):
            for path, *_ in seen[kind]:
                for t in read(path)[1]:
                    if t["id"] not in out or out[t["id"]]["source"] == kind:  # a file never stands in for a take that ships
                        out[t["id"]] = entry(t, kind, "Sequences" if kind == "player" and "sequence" in (t.get("tags") or []) else group)
        return out

    def of(self, folder=None):
        """The takes a run can use: all of them, and the ones in its own `takes` folder. The run's copy is what is played."""
        out = dict(self.all())
        for path, *_ in self.files(os.path.join(folder, "takes"), ".json") if folder else []:
            for t in read(path)[1]:
                name, known = os.path.basename(path)[:-5], None
                known = out.get(name)
                out[name] = entry(t, known["source"] if known else "run", known["group"] if known else "Only in this flight")
        return out

    def signature(self, folder=None):
        self.all()
        own = self.files(os.path.join(folder, "takes"), ".json") if folder else []
        return hashlib.sha256((str(self.stamp) + json.dumps(own) + str(self.error)).encode()).hexdigest()[:12]

    def bring(self, folder, names):
        """Copies the takes a run films into its own folder: the skill's director.py looks there first, and doesn't know most of the others."""
        known, brought = self.all(), []
        for name in dict.fromkeys(names):
            path = os.path.join(folder, "takes", f"{name}.json")
            if name in known and known[name]["source"] != "skill" and not os.path.exists(path):
                os.makedirs(os.path.dirname(path), exist_ok=True)
                store.write_file(path, (json.dumps(known[name]["take"], ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
                brought.append(name)
        return brought

    # Takes made here ----------------------------------------------------------------------------------------
    def wrong(self, takes):
        """What is wrong with each take, or None: by the rules here, then by Shot Director's own code when it is at hand."""
        out = [check(t) for t in takes]
        good = [n for n, w in enumerate(out) if w is None]
        if good and self.checkout:
            try:
                for n, w in zip(good, self.job("check", given=json.dumps([takes[n] for n in good]))):
                    out[n] = w
            except (OSError, ValueError):
                pass  # checked by the rules here; adding it to the pack asks for Shot Director's own check again
        return out

    def keep(self, take):
        os.makedirs(self.made, exist_ok=True)
        with self.lock:
            store.write_file(os.path.join(self.made, take["id"] + ".json"), (json.dumps(take, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
            self.looked = 0.0


def renew(checkout):
    """Writes the copy that ships with the app from a checkout."""
    pack = Library(os.devnull, checkout, ([], [])).job()
    store.write_file(COPY, (json.dumps(pack, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8"))
    return len(pack["takes"])


if __name__ == "__main__":
    where = find_checkout()
    print(f"{renew(where)} takes written to {COPY}" if where else "No Shot Director checkout was found: set SD_REPO.")
