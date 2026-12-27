"""Camera moves: where they come from, and what the plan and the skill get of them."""
import copy
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import helpers as h
from simpilot import pack as packs
from simpilot import server, takes, tryout
from simpilot.store import Refused


def take(name="my-move", **more):
    return {"format": "shot-director/take", "version": 4, "id": name, "title": name.replace("-", " ").capitalize(), "when": {"onGround": False},
            "fit": {"wingspanM": 11, "lengthM": 8.3, "noseM": 2.4, "scaleBy": "wingspan"},
            "shots": [{"kind": "orbit", "durationSec": 10, "radius": 30, "height": 5, "fromDeg": 0, "toDeg": 90}], **more}


def pack(*found, title="Cinematic flight"):
    return {"format": "shot-director/pack", "version": 4, "title": title, "license": "CC0-1.0", "takes": list(found)}


def write(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(data if isinstance(data, str) else json.dumps(data))
    return path


# A checkout as small as takes_job.mjs needs it: Node runs its .ts as it is.
INDEX = """export const PACK_FORMAT = 'shot-director/pack';
export const FORMAT_VERSION = 5;
export const BUILT_IN_TAKES = %s;
export const parseDocumentValue = (t) => ([t, ...(t.takes ?? [])].some((x) => x.title === 'Refused') ? { ok: false, error: 'not by my rules' } : { ok: true });
"""


class Library(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.at = lambda *p: os.path.join(self.tmp.name, *p)

    def again(self, library):
        library.looked = 0  # as if 2 seconds went by
        return library.all()

    def test_all_of_shot_directors_own_with_nothing_else_around(self):
        got = h.library(self.at("data")).all()
        own = [e for e in got.values() if e["source"] == takes.OWN]
        self.assertGreaterEqual(len(own), 42)
        self.assertEqual((got["air-showcase"]["group"], got["air-showcase"]["shots"]), ("Sequences", 5))
        self.assertEqual({got[k]["group"] for k in ("gate-orbit", "tail-chase", "ga-propeller")},
                         {"Shot Director, on the ground", "Shot Director, in the air", "Shot Director, anywhere"})
        self.assertEqual(got["epic-swoop"]["group"], "Large scale")
        self.assertEqual({k: w for k, e in got.items() if (w := takes.check(e["take"]))}, {})

    def test_where_takes_come_from_and_new_ones_appear(self):
        shipped, inbox = self.at("community", "takes"), self.at("work", "Exports")
        write(os.path.join(shipped, "built-in.sdpack"), pack(take("gate-orbit"), take("brand-new"), title="Shot Director"))
        write(os.path.join(shipped, "cinematic-flight.sdpack"), pack(take("epic-swoop"), take("from-the-pack"), take("gate-orbit", title="Not this one")))
        write(os.path.join(inbox, "mine.sdtake"), take("my-tour", tags=["sequence"]))
        write(os.path.join(inbox, "clash.sdtake"), take("gate-orbit", title="Mine"))
        write(os.path.join(inbox, "broken.sdtake"), "{ half")
        write(os.path.join(inbox, "odd.sdpack"), {"takes": [1, {"id": "x"}, take("../out")]})
        library = h.library(self.at("data"), shipped=[shipped], player=[inbox])
        got = library.all()
        self.assertEqual((got["brand-new"]["source"], got["from-the-pack"]["group"], got["my-tour"]["group"]), (takes.OWN, "Cinematic flight pack", "Sequences"))
        self.assertEqual(got["gate-orbit"]["title"], "Gate orbit")  # a file never stands in for one that ships
        self.assertEqual(got["epic-swoop"]["source"], "skill")
        self.assertFalse({"tail-chase", "x", "../out"} & set(got))
        before = library.signature()
        write(os.path.join(inbox, "later.sdtake"), take("made-later"))
        self.assertIn("made-later", self.again(library))
        self.assertNotEqual(library.signature(), before)
        library.keep(take("made-here"))
        self.assertEqual(library.all()["made-here"]["group"], "Made here")

    def test_a_flights_copy_keeps_its_place_in_the_list(self):
        run, library = self.at("run"), h.library(self.at("data"))
        write(os.path.join(run, "takes", "side-arc.json"), {**library.all()["side-arc"]["take"], "title": "Side arc, wider"})
        write(os.path.join(run, "takes", "only-here.json"), take("only-here"))
        got = library.of(run)
        self.assertEqual((got["side-arc"]["group"], got["side-arc"]["title"]), ("Shot Director, in the air", "Side arc, wider"))
        self.assertEqual(got["only-here"]["group"], "Only in this flight")
        self.assertNotIn("only-here", library.all())
        self.assertEqual(library.bring(run, ["side-arc", "front-quarter", "epic-swoop", "unknown", "front-quarter"]), ["front-quarter"])
        self.assertEqual(takes.read(os.path.join(run, "takes", "front-quarter.json"))[1], [library.all()["front-quarter"]["take"]])

    @unittest.skipUnless(shutil.which("node"), "needs Node.js")
    def test_a_checkout_is_read_live(self):
        repo, index = self.at("Shot-Director"), self.at("Shot-Director", "packages", "take-format", "src", "index.ts")
        write(index, INDEX % json.dumps([take("one")]))
        write(os.path.join(repo, "packs", "a", "a.sdpack"), pack(take("packed")))
        self.assertTrue(takes.is_checkout(repo))
        library = h.library(self.at("data"), checkout=repo)
        got = library.all()
        self.assertEqual((got["one"]["source"], got["packed"]["source"], library.error), (takes.OWN, "pack", None))
        self.assertNotIn("tail-chase", got)
        self.assertEqual(library.wrong([take("good"), take("bad", title="Refused"), take("worse", shots=[])]), [None, "not by my rules", "it needs 1 to 64 shots"])
        time.sleep(0.02)
        write(index, INDEX % json.dumps([take("one"), take("two")]))
        self.assertIn("two", self.again(library))
        write(index, "broken {")  # mid-edit: the last good list stays, and the page says so
        self.assertIn("two", self.again(library))
        self.assertIn("could not be read", library.error)
        library.node = self.at("no-node")  # a new start, without Node
        self.assertIn("two", h.library(self.at("data"), checkout=repo, node=self.at("no-node")).all())

    def test_the_formats_rules(self):
        self.assertIsNone(takes.check(take()))
        shot = take()["shots"][0]
        for change in ({"extra": 1}, {"id": "Not So"}, {"title": ""}, {"title": "x" * 61}, {"shots": []}, {"shots": [{**shot, "radius": 3000}]}, {"shots": [{**shot, "kind": "zoom"}]},
                       {"shots": [{**shot, "look": {"kind": "target", "point": [0, 1]}}]}, {"shots": [{**shot, "durationSec": True}]}, {"when": {"minGroundSpeedKt": 50, "maxGroundSpeedKt": 5}},
                       {"shots": [{"kind": "path", "durationSec": 5, "keys": [[0, 0, 0]]}]}, {"fit": {}}, {"tags": 3}, {"version": 9}, {"shots": [None]}, {"when": []}):
            self.assertIsInstance(takes.check(take(**change)), str, change)
        long = {"kind": "path", "durationSec": 1, "keys": [[1234.56, 1234.56, 1234.56]] * 64}
        self.assertIn("too long", takes.check(take(shots=[long] * 8)))
        near = {"kind": "path", "durationSec": 5, "keys": [[0, 0, 0], [1, 1, 1]], "near": "gearLeft"}
        self.assertEqual((takes.oldest_version(take()), takes.oldest_version(take(shots=[near]))), (4, 5))


class InThePlan(unittest.TestCase):
    def test_hold_times_and_takes_too_long_to_send(self):
        s = h.scenario()
        plain = h.assess(s)["shots"]
        s["shots"][13].update(holdSec=5)
        self.assertEqual(h.assess(s)["shots"][13]["sec"], plain[13]["sec"])  # it has no held shots
        s["shots"][13].update(take="fixed-cuts")
        self.assertEqual(h.assess(s)["shots"][13]["sec"], 35)  # seven cameras, 5 s each
        s = h.scenario()
        s["shots"][0]["take"] = "huge"
        known = {**h.takes(), "huge": takes.entry(take("huge", shots=[{"kind": "path", "durationSec": 1, "keys": [[1234.56, 1234.56, 1234.56]] * 64}] * 8), "player", "Yours")}
        from simpilot import plan
        r = plan.assess(copy.deepcopy(s), known, lambda i: h.airport(), h.hills)
        self.assertIn("take-too-large", h.codes(r))


class Making(unittest.TestCase):
    """A new camera move from Claude's answer to the pack, with stand-ins for Claude Code, the simulator and GitHub."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.at = lambda *p: os.path.join(self.tmp.name, *p)
        env = mock.patch.dict(os.environ, {"FAKE_LOG": self.at("log"), "FAKE_GH": self.at("gh.json"), "MEDIA_LEDGER": self.at("history.jsonl"), "GIT_CONFIG_GLOBAL": self.at("gitconfig"),
                                           "GIT_CONFIG_NOSYSTEM": "1"})
        env.start()
        self.addCleanup(env.stop)
        write(self.at("gitconfig"), "[user]\nname = T\nemail = t@example.com\n[init]\ndefaultBranch = dev\n[core]\nautocrlf = false\n")
        self.app = server.App(self.at("repo"), self.at("data"), h.hills, command=[sys.executable, "-B", os.path.join(h.ROOT, "tests", "fake_claude.py")], library=h.library(self.at("data")))
        self.addCleanup(self.app.http.server_close)
        self.app.tryouts.director = os.path.join(h.ROOT, "tests", "fake_director.py")
        self.app.pack.tools = {"gh": [sys.executable, "-B", os.path.join(h.ROOT, "tests", "fake_gh.py")]}
        flown = mock.patch.object(self.app.claude, "flown", lambda: self.flying)
        self.flying = None
        flown.start()
        self.addCleanup(flown.stop)
        self.run_ = self.app.runs.create("x")
        self.folder = self.app.runs.folder(self.run_)

    def until(self, done, seconds=20):
        end = time.time() + seconds
        while time.time() < end:
            if done():
                return
            time.sleep(0.05)
        self.fail("it took too long")

    def refused(self, status, f, *args):
        with self.assertRaises(Refused) as e:
            f(*args)
        self.assertEqual(e.exception.status, status, e.exception)
        return str(e.exception)

    def play(self, name, end="finished"):
        with mock.patch.dict(os.environ, {"FAKE_END": end}):
            self.app.tryouts.start(self.run_, name)
        self.until(lambda: not self.app.tryouts.running())
        return self.app.tryouts.view(self.run_)["tests"][name]

    def test_claude_draws_and_the_user_keeps(self):
        ask = lambda say, **target: self.app.ideas.ask(self.run_, "take", say, h.scenario(), target)
        self.refused(422, ask, "")
        self.refused(422, lambda: ask("x", base="not-there"))
        ask("Lower", base="side-arc", shot=3, name="s4")
        self.until(lambda: not self.app.ideas.view(self.run_)["busy"])
        got = self.app.ideas.view(self.run_)
        self.assertEqual(([m["take"]["id"] for m in got["moves"]], got["failed"], got["target"]["shot"]), (["epic-ridge-reveal", "dive-and-settle"], 1, 3))
        first, second = [m["take"] for m in got["moves"]]
        self.assertEqual((first["version"], first["license"], first["tags"], second["tags"]), (4, "CC0-1.0", ["epic"], ["sequence"]))
        self.assertEqual(first["fit"], self.app.takes()["side-arc"]["take"]["fit"])  # a variant keeps its aircraft
        with open(self.at("log"), encoding="utf-8") as f:
            text = json.loads(f.readline())["text"]
        for words in ("variants of", '"radius":50', "The user's wish: Lower", '"name": "s4"', "Air showcase"):
            self.assertIn(words, text)
        self.assertEqual(self.app.ideas.keep_take(self.run_, got["id"], 0), "epic-ridge-reveal")
        self.assertEqual(self.app.ideas.keep_take(self.run_, got["id"], 0), "epic-ridge-reveal")  # twice is once
        self.assertEqual(self.app.ideas.view(self.run_)["moves"][0]["kept"], "epic-ridge-reveal")
        self.refused(404, self.app.ideas.keep_take, self.run_, got["id"], 7)
        other = self.app.runs.create("another")
        self.assertEqual(self.app.takes(other)["epic-ridge-reveal"]["group"], "Made here")

    def test_a_title_or_id_that_exists_gets_a_number(self):
        shots = {"when": {}, "shots": take()["shots"]}
        got, _ = takes.build({"title": "Side arc", "large": False, "json": json.dumps(shots)}, None, self.app.takes())
        self.assertEqual((got["id"], got["title"]), ("side-arc-2", "Side arc 2"))
        for bad in ("[]", "{", json.dumps({**shots, "fit": {}}), json.dumps({"shots": 3})):
            with self.assertRaises((ValueError, TypeError)):
                takes.build({"title": "x", "json": bad}, None, {})

    def test_the_test_in_the_simulator(self):
        self.app.moves.keep(take())
        t = self.app.tryouts
        self.refused(409, t.judge, self.run_, "my-move", True)  # never played
        self.flying = "somewhere"
        self.assertIn("pilot", self.refused(409, t.start, self.run_, "my-move"))
        self.flying = None
        with mock.patch.object(self.app.claude, "running", lambda: "other"):
            self.refused(409, t.start, self.run_, "my-move")
        self.assertIn("not running", self.play("my-move", "no simulator")["why"])
        got = self.play("my-move", "outOfRing")
        self.assertIn("reach", got["why"])
        self.refused(409, t.judge, self.run_, "my-move", True)  # cut short
        self.assertFalse(t.passed(take()))
        got = self.play("my-move")
        self.assertEqual((got["reason"], got["ok"], got["aircraft"], got["why"]), ("finished", None, "Test Skyhawk", None))
        self.assertTrue(os.path.isfile(os.path.join(self.folder, *got["clip"].split("/"))))
        self.assertFalse(t.passed(take()))  # nobody looked yet
        t.judge(self.run_, "my-move", False)
        self.assertFalse(t.passed(take()))
        t.judge(self.run_, "my-move", True)
        self.assertTrue(t.passed(take()))
        self.assertTrue(t.passed({**take(), "version": 5, "author": "someone"}))
        self.assertFalse(t.passed(take(description="changed since")))
        self.assertIsNone(self.app.filming(self.folder, None))  # not a recording of the flight
        self.assertEqual(self.app.files(self.run_), [])
        self.assertEqual(self.app.runs.outputs(self.run_)["other"]["files"], 0)

    def test_stopping_a_test(self):
        self.app.moves.keep(take())
        with mock.patch.dict(os.environ, {"FAKE_END": "wait"}):
            self.app.tryouts.start(self.run_, "my-move")
        self.until(lambda: self.app.tryouts.view(self.run_)["now"]["doing"] == "waiting")
        self.refused(409, self.app.tryouts.start, self.run_, "my-move")
        self.assertIn("being tested", self.app.in_use(self.run_))
        self.app.tryouts.stop()
        self.until(lambda: not self.app.tryouts.running())
        got = self.app.tryouts.view(self.run_)["tests"]["my-move"]
        self.assertEqual((got["reason"], got["why"]), ("error", tryout.ENDED["stopped"]))
        self.assertTrue(got["clip"])  # the director closed its recording

    def test_a_take_the_flight_filmed_counts_as_played(self):
        path = write(os.path.join(self.folder, "takes", "my-move.json"), take())
        os.utime(path, (1, 1))
        write(os.path.join(self.folder, "raw", "film.mp4"), "video")
        write(os.path.join(self.folder, "logs", "film.shots.jsonl"), json.dumps({"name": "s1", "take": "my-move", "reason": "finished", "t0": 5, "t1": 15}))
        got = self.app.tryouts.view(self.run_)["tests"]["my-move"]
        self.assertEqual((got["filmed"], got["clip"], got["ok"]), (True, "raw/film.mp4", None))
        self.assertFalse(self.app.tryouts.passed(take()))
        self.app.tryouts.judge(self.run_, "my-move", True)
        self.assertTrue(self.app.tryouts.passed(take()))
        write(path, take(description="changed after it was filmed"))
        self.assertIsNone(self.app.tryouts.view(self.run_)["tests"]["my-move"])

    # The pack ----------------------------------------------------------------------------------------------
    def git(self, *args, cwd=None):
        return subprocess.run(["git", *args], cwd=cwd or self.at("Shot-Director"), check=True, capture_output=True, text=True, encoding="utf-8").stdout

    def shot_director(self):
        """Its repository as the export needs it, with a bare one as its GitHub."""
        repo = self.at("Shot-Director")
        write(os.path.join(repo, "packages", "take-format", "src", "index.ts"), INDEX % json.dumps([take("one")]))
        write(os.path.join(repo, "packages", "take-format", "src", "schema.ts"), "export const FORMAT_VERSION = 4;")
        write(os.path.join(repo, "packs", "cinematic-flight", "cinematic-flight.sdpack"), json.dumps({**pack(take("packed")), "author": "someone"}, indent=2) + "\n")
        write(os.path.join(repo, "packs", "README.md"), "| Pack | Takes | What |\n| --- | ----- | --- |\n| [cinematic-flight](cinematic-flight/cinematic-flight.sdpack) | 1     | Moves |\n")
        self.git("init", "-q", "--bare", self.at("hub"), cwd=self.tmp.name)
        self.git("init", "-q")
        self.git("add", ".")
        self.git("commit", "-qm", "start")
        self.git("tag", "v0.1.1")
        self.git("remote", "add", "origin", self.at("hub"))
        self.git("push", "-q", "origin", "dev")
        self.app.moves = self.app.moves.__class__(self.at("data"), repo, ([], []))

    def send(self, name):
        self.app.pack.start(self.run_, name)
        self.until(lambda: not self.app.pack.busy)
        return self.app.pack.view(self.run_)["packed"][name]

    @unittest.skipUnless(shutil.which("node") and shutil.which("git"), "needs Node.js and git")
    def test_only_a_tested_take_goes_into_the_pack(self):
        self.shot_director()
        self.app.moves.keep(take())
        self.app.moves.keep(take("second"))
        write(self.at("Shot-Director", "notes.txt"), "the user's own work")
        before = (self.git("status", "--porcelain"), self.git("branch"), self.git("rev-parse", "HEAD"))
        self.assertIn("Test this", self.refused(409, self.app.pack.start, self.run_, "my-move"))
        self.play("my-move", "viewPicked")
        self.refused(409, self.app.pack.start, self.run_, "my-move")
        self.play("my-move")
        self.refused(409, self.app.pack.start, self.run_, "my-move")  # played, but nobody said it looks right
        self.app.tryouts.judge(self.run_, "my-move", True)
        self.refused(422, self.app.pack.start, self.run_, "one")  # Shot Director's own
        got = self.send("my-move")
        self.assertEqual((got["url"], got["error"]), ("https://github.com/x/y/pull/1", None))
        self.play("second")
        self.app.tryouts.judge(self.run_, "second", True)
        self.assertEqual(self.send("second")["url"], "https://github.com/x/y/pull/1")  # joins the open one
        with open(self.at("gh.json"), encoding="utf-8") as f:
            rows = json.load(f)
        self.assertEqual(len(rows), 1)
        branch = rows[0]["headRefName"]
        out = json.loads(self.git("show", f"{branch}:{packs.FILE}", cwd=self.at("hub")))
        self.assertEqual([(t["id"], t.get("author"), t["version"]) for t in out["takes"]][1:], [("my-move", "someone", 4), ("second", "someone", 4)])
        self.assertIn("| 3     | Moves |", self.git("show", f"{branch}:packs/README.md", cwd=self.at("hub")))
        self.assertEqual(self.git("log", "--format=%s", f"dev..{branch}", cwd=self.at("hub")).split("\n")[:2], ["feat(packs): Second take", "feat(packs): My move take"])
        self.assertEqual((self.git("status", "--porcelain"), self.git("branch"), self.git("rev-parse", "HEAD")), before)  # the user's checkout is untouched
        self.assertEqual(len(self.git("worktree", "list").splitlines()), 1)
        self.assertIn("my-move (https://github.com/x/y/pull/1)", self.app.finish_note())

    @unittest.skipUnless(shutil.which("node") and shutil.which("git"), "needs Node.js and git")
    def test_what_the_pack_refuses(self):
        self.shot_director()
        near = {"kind": "path", "durationSec": 5, "keys": [[0, 0, 0], [1, 1, 1]], "near": "gearLeft"}
        for name, more, words in (("wheels", {"shots": [near]}, "can't read yet"), ("clash", {"title": "Packed"}, "already has another"), ("bad", {"title": "Refused"}, "own check refused")):
            self.app.moves.keep(take(name, **more))
            self.play(name)
            self.app.tryouts.judge(self.run_, name, True)
            got = self.send(name)
            self.assertIsNone(got["url"])
            self.assertIn(words, got["error"])
        self.assertEqual(self.git("branch", cwd=self.at("hub")).split(), ["*", "dev"])
        self.assertEqual(len(self.git("worktree", "list").splitlines()), 1)


class Camera(unittest.TestCase):
    """web/camera.mjs: where the 3D view puts a shot's camera."""

    @unittest.skipUnless(shutil.which("node"), "needs Node.js")
    def test_the_camera_is_placed_around_the_aircraft(self):
        # Eastwards at 50 m/s and 1000 m, over flat ground at 0 m; x is east, y up, z south.
        module = Path(__file__).resolve().parent.parent.joinpath("web", "camera.mjs").as_uri()
        script = """
          const { cameraAt } = await import(%s);
          const path = [{ t: 0, x: 0, y: 1000, z: 0 }, { t: 100, x: 5000, y: 1000, z: 0 }], ground = () => 0, film = { t0: 50, t1: 60, path, ground };
          const take = (...shots) => ({ fit: { wingspanM: 22, lengthM: 20, noseM: 5, scaleBy: 'wingspan' }, shots });
          const at = (shot, u) => { const v = cameraAt({ ...film, shot: {}, take: take(shot) }, u); return v && [...v.eye, ...v.to].map((n) => Math.round(n) + 0); };
          const still = { kind: 'fixed', durationSec: 10, anchor: { aheadSec: 6, side: 20, up: 4, aboveGround: false } };
          console.log(JSON.stringify([
            at({ kind: 'path', durationSec: 10, keys: [[20, 10, -40], [20, 10, -40]] }, 0),
            at({ kind: 'orbit', durationSec: 10, radius: 40, height: 0, fromDeg: 0, toDeg: 90 }, 1),
            at({ kind: 'path', durationSec: 10, keys: [[0, -4000, 0], [0, -4000, 0]] }, 0)[1],
            at(still, 0), at(still, 1),
            at({ kind: 'view', durationSec: 10, view: { type: 'fixed', index: 0, role: 'tail' } }, 0),
            cameraAt({ ...film, shot: { head: { looks: [{ at: 0, look: 'right', sec: 1 }] } } }, 0).to[2] > 80]));
        """ % json.dumps(module)
        done = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        # Drawn on an aircraft twice as wide, so at half the distance: right of an aircraft going east is south.
        self.assertEqual(json.loads(done.stdout), [[2480, 1005, 10, 2500, 1000, 0], [3000, 1000, 20, 3000, 1000, 0], 1,
                                                   [2800, 1002, 10, 2500, 1000, 0], [2800, 1002, 10, 3000, 1000, 0], None, True])


class Sky(unittest.TestCase):
    """web/sky.mjs: where the sun is."""

    @unittest.skipUnless(shutil.which("node"), "needs Node.js")
    def test_the_sun_is_where_almanacs_say(self):
        module = Path(__file__).resolve().parent.parent.joinpath("web", "sky.mjs").as_uri()
        script = """
          const { moment, sunAt, sunWords, light } = await import(%s);
          const at = (date, time, zone, lat, lon) => { const m = moment(date, time, zone, lon), s = sunAt(m.ms, lat, lon); return [m.add / 3600000, m.sure, Math.round(s.el), Math.round(s.az)]; };
          console.log(JSON.stringify([
            at('2026-06-21', '13:16', 'Europe/Vienna', 47.26, 11.34), // 90 - 47.3 + 23.4, due south
            at('2026-12-21', '12:27', 'America/Phoenix', 36.92, -111.45),
            at('2026-12-21', '13:00', 'Australia/Sydney', -33.87, 151.21).slice(0, 3),
            at('2026-06-21', '13:16', null, 47.26, 11.34).slice(0, 2), at('2026-06-21', '13:16', 'Not/AZone', 47.26, 11.34)[1],
            moment('', '13:16', null, 0),
            [sunWords({ el: 20, az: 270 }), sunWords({ el: 20, az: 350 }, 10), sunWords({ el: 20, az: 270 }, 0), sunWords({ el: -3, az: 0 }), sunWords({ el: -30, az: 0 })],
            light({ el: -30, az: 0 }).sun, light({ el: 30, az: 90 }).up.map((v) => Math.round(v * 10) / 10 + 0)]));
        """ % json.dumps(module)
        done = subprocess.run(["node", "--input-type=module", "-e", script], capture_output=True, encoding="utf-8", timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(json.loads(done.stdout), [
            [2, True, 66, 180], [-7, True, 30, 181], [11, True, 79], [1, False], False, None,
            ["Sun 20° high, in the west", "Sun 20° high, in front of the camera", "Sun 20° high, to the left of the camera", "The sun is below the horizon", "Night"],
            [0, 0, 0], [0.9, 0.5, 0]])


if __name__ == "__main__":
    unittest.main()
