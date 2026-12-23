"""Camera moves: where they come from, and what the plan and the skill get of them."""
import copy
import json
import os
import shutil
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import helpers as h
from simpilot import takes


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
export const parseDocumentValue = (t) => (t.title === 'Refused' ? { ok: false, error: 'not by my rules' } : { ok: true });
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


if __name__ == "__main__":
    unittest.main()
