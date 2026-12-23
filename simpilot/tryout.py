"""Plays a new camera move in the simulator and records it, with the skill's own director. A take may leave this computer
only after that: it played to its end, and the user watched the recording and said it looks right.

The answer belongs to the take's exact content (takes.digest): a take changed since has to be played again.
"""
import json
import os
import re
import shutil
import sys
import threading
import time

from . import claude, skill, store, takes
from .store import Refused

JOB = os.path.join(os.path.dirname(os.path.abspath(__file__)), "tryout_job.py")
WAIT = 300  # seconds for the aircraft to be as the take needs it
ENDED = {"refused": "Shot Director refused it. Its shot-director.log says why.", "skipped": "The aircraft was not as this camera move needs within 5 minutes.",
         "stopped": "It was stopped before its end.", "viewPicked": "It was cut short: someone picked a view in the simulator.", "replaced": "It was cut short: another camera move replaced it.",
         "notShown": "Shot Director never showed it.", "outOfRing": "It was cut short: the aircraft flew out of the camera's reach.", "error": "It failed with an error."}


class Tryouts:
    def __init__(self, app, director=None):
        self.app, self.lock, self.director = app, threading.RLock(), director  # tests put a stand-in here
        self.path = os.path.join(app.moves.data, "takes-tested.json")  # {"now": the test that runs, "tests": {digest: result}}

    def load(self):
        try:
            with open(self.path, encoding="utf-8") as f:
                got = json.load(f)
            return {"now": got.get("now"), "tests": dict(got["tests"])}
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            return {"now": None, "tests": {}}

    def save(self, state):
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        store.write_file(self.path, json.dumps(state, ensure_ascii=False).encode("utf-8"))

    def take(self, run, name):
        t = self.app.takes(run).get(str(name or ""))
        if not t:
            raise Refused(404, "This camera move is not there any more.")
        return t["take"]

    # One test --------------------------------------------------------------------------------------------------
    def start(self, run, name):
        take, root = self.take(run, name), self.app.runs.folder(run)
        director = self.director or os.path.join(os.path.dirname(skill.find()), "studio", "scripts", "director.py")
        if not os.path.isfile(director):
            raise Refused(503, "The studio skill, which plays camera moves, was not found beside the sim-pilot skill.")
        if not self.director and not shutil.which("ffmpeg"):
            raise Refused(503, "ffmpeg records the test, and it was not found on this computer.")
        with self.app.claude.lock, self.lock:  # no step of Claude's starts meanwhile
            if self.running():
                raise Refused(409, "A camera move is being tested. One at a time: there is one simulator.")
            if self.app.claude.running():
                raise Refused(409, "Claude is working on a flight. Wait until it is done: there is one simulator.")
            if self.app.claude.flown():
                raise Refused(409, "The pilot is flying. Wait until the aircraft is handed back.")
            folder = os.path.join(root, "tests", str(name))
            stamp = f"try-{int(time.time())}"
            os.makedirs(os.path.join(folder, "takes"), exist_ok=True)
            store.write_file(os.path.join(folder, "takes", f"{name}.json"), json.dumps(take, ensure_ascii=False).encode("utf-8"))
            try:
                sc = self.app.runs.read(run)[0]
            except Refused:
                sc = {}
            film = {"project": folder, "name": stamp, "leadSec": 1, "gapSec": 1, **{k: sc[k] for k in ("outputIdx", "audioDevice") if k in sc},
                    "shots": [{"name": str(name), "take": str(name), "waitWhen": True, "maxWaitSec": WAIT}]}
            store.write_file(os.path.join(folder, f"{stamp}.json"), json.dumps(film).encode("utf-8"))
            now = {"run": run, "take": str(name), "digest": takes.digest(take), "name": stamp, "at": time.time()}
            now["pid"] = claude.start([sys.executable, "-B", JOB, director, os.path.join(folder, f"{stamp}.json"), os.path.join(folder, f"{stamp}.stop")], "",
                                      os.path.join(folder, f"{stamp}.log"), self.app.runs.repo, {"MEDIA_REPO": self.app.runs.repo, "PYTHONIOENCODING": "utf-8"})
            self.save({**self.load(), "now": now})

    def file(self, now, end):
        return os.path.join(self.app.runs.root, now["run"], "tests", now["take"], f"{now['name']}{end}")

    def running(self):
        """The test that runs now, or None. One that ended is written down first."""
        with self.lock:
            state = self.load()
            now = state["now"]
            if not now:
                return None
            if claude.alive(now["pid"]):
                if "no status from Shot Director" in self.said(now):  # it would film an empty wait
                    self.stop()
                return now
            state["tests"][now["digest"]] = self.result(now)
            state["now"] = None
            self.save(state)
            return None

    def said(self, now):
        out = ""
        for end in (".log", ".log.err"):
            try:
                with open(self.file(now, end), encoding="utf-8", errors="replace") as f:
                    out += f.read()[-20000:]
            except OSError:
                pass
        return out

    def result(self, now):
        said, row = self.said(now), None
        folder = os.path.dirname(self.file(now, ""))
        try:
            with open(os.path.join(folder, "logs", f"{now['name']}.shots.jsonl"), encoding="utf-8") as f:
                row = json.loads(f.read().splitlines()[-1])
        except (OSError, ValueError, IndexError):
            pass
        reason = row.get("reason") if isinstance(row, dict) else None
        out = {"take": now["take"], "run": now["run"], "at": now["at"], "reason": reason or "error", "ok": None, "why": None, "clip": None,
               **({k: row.get(k) for k in ("t0", "t1", "aircraft")} if reason else {})}
        clip = os.path.join("tests", now["take"], "raw", f"{now['name']}.mp4").replace(os.sep, "/")
        if os.path.isfile(os.path.join(self.app.runs.root, now["run"], clip)):
            out["clip"] = clip
        if "SimConnect_Open failed" in said:
            out["why"] = "The simulator is not running."
        elif "SimConnect.dll not found" in said:
            out["why"] = "SimConnect.dll was not found. The simulator's SDK has it: set SIMCONNECT_DLL to its path."
        elif "no status from Shot Director" in said:
            out["why"] = "Shot Director did not answer. Is it installed, and is a flight loaded?"
        elif reason != "finished":
            if not reason and os.path.exists(self.file(now, ".stop")):
                out["why"] = ENDED["stopped"]
            else:
                out["why"] = ENDED.get(reason) or "It ended without playing: " + (([x.strip() for x in said.splitlines() if x.strip()] or ["no reason given"])[-1])[:300]
        elif not out["clip"]:
            out["why"] = "It played, but nothing was recorded, so there is nothing to look at. Test it again."
        return out

    def stop(self):
        with self.lock:
            now = self.load()["now"]
            if now and claude.alive(now["pid"]):
                with open(self.file(now, ".stop"), "w"):
                    pass

    # What it is worth ---------------------------------------------------------------------------------------------
    def filmed(self, run, name, take):
        """A flight's own recording that shows this very take played to its end, as a test's result; None without one."""
        root = self.app.runs.folder(run)
        copy = os.path.join(root, "takes", f"{name}.json")
        same = [t for t in takes.read(copy)[1] if takes.digest(t) == takes.digest(take)]
        try:
            logs = sorted(((e.stat().st_mtime, e.name[:-len(".shots.jsonl")], e.path) for e in os.scandir(os.path.join(root, "logs")) if e.name.endswith(".shots.jsonl")), reverse=True)
        except OSError:
            return None
        for at, log, path in logs if same else []:
            clip = f"raw/{log}.mp4"
            # The take may have been changed after it was filmed.
            if at < os.path.getmtime(copy) or not os.path.isfile(os.path.join(root, clip)):
                continue
            try:
                with open(path, encoding="utf-8", errors="replace") as f:
                    lines = f.read().splitlines()
            except OSError:
                continue
            for line in reversed(lines):
                try:
                    r = json.loads(line)
                except ValueError:
                    continue
                if isinstance(r, dict) and r.get("take") == take["id"] and r.get("reason") == "finished":
                    return {"take": name, "run": run, "at": at, "reason": "finished", "ok": None, "why": None, "clip": clip, "filmed": True,
                            **{k: r.get(k) for k in ("t0", "t1", "aircraft")}}
        return None

    def test(self, run, name, take=None):
        """The latest result for a take as it is now, or None."""
        take = take or self.take(run, name)
        got = self.load()["tests"].get(takes.digest(take))
        return got if got and got["reason"] == "finished" and got["clip"] else self.filmed(run, name, take) or got

    def judge(self, run, name, right):
        """The user watched the recording."""
        with self.lock:
            self.running()
            take = self.take(run, name)
            got = self.test(run, name, take)
            if not got or got["reason"] != "finished" or not got["clip"]:
                raise Refused(409, "Test this camera move in the simulator first. It has to play to its end.")
            state = self.load()
            state["tests"][takes.digest(take)] = {**got, "ok": right is True}
            self.save(state)

    def passed(self, take):
        got = self.load()["tests"].get(takes.digest(take))
        return bool(got and got["reason"] == "finished" and got["ok"] is True)

    def view(self, run):
        """For the page: the test that runs, and the result for each take that could go to the pack."""
        now = self.running()
        busy = None
        if now:
            said = self.said(now)
            busy = {"take": now["take"], "run": now["run"], "since": now["at"], "stopping": os.path.exists(self.file(now, ".stop")),
                    "doing": "ended" if re.search(r" ended \w", said) else "playing" if re.search(r" playing ", said) else "waiting" if " waiting for " in said else "starting"}
        new = {k: t["take"] for k, t in self.app.takes(run).items() if t["source"] in ("made", "run")}
        return {"now": busy, "tests": {k: self.test(run, k, t) for k, t in new.items()}}
