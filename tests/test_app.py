"""python -B -m unittest discover -s tests"""
import copy
import http.client
import json
import os
import re
import socket
import subprocess
import sys
import tempfile
import threading
import time
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import helpers as h
from simpilot import claude, ideas, kitfile, plan, publish, server, skill, sounds, store


class Planning(unittest.TestCase):
    def test_a_complete_scenario_has_no_problems(self):
        r = h.assess(h.scenario())
        self.assertEqual(r["problems"], [])
        self.assertTrue(all(s["t0"] is not None for s in r["shots"]))
        self.assertFalse(r["pending"])

    def test_the_skills_own_check_passes_it_too(self):
        """Without a simulator it can only note what it could not check; with one of ours, it checks the runways."""
        SC, s = plan.SC, h.scenario()

        class Sim:
            def __init__(self, *_): pass
            def airport(self, icao): return h.airport()
            def close(self): pass

        old = SC.Sim, SC.ground_heights, SC.LEDGER
        SC.Sim, SC.ground_heights, SC.LEDGER = Sim, lambda pts: h.hills([p[:2] for p in pts]), "no-such-file"
        try:
            bad, notes = SC.check(s)
        finally:
            SC.Sim, SC.ground_heights, SC.LEDGER = old
        self.assertEqual(bad, [])

    def test_low_waypoint_climb_and_unchecked_parts(self):
        s = h.scenario()
        s["legs"][1]["points"][1]["alt_ft"] = 3500
        self.assertIn("terrain", h.codes(h.assess(s)))
        s["legs"][1]["points"][1]["alt_ft"] = 9000
        self.assertIn("climb", h.codes(h.assess(s)))
        s = h.scenario()  # what scenario.py doesn't look at: the first waypoint, and a straight leg
        s["legs"][1]["points"][0]["alt_ft"] = 1700
        self.assertIn(("terrain", "legs[1].points[0]"), [(p["code"], p["at"]) for p in h.assess(s)["problems"]])
        s = h.scenario()
        s["legs"].insert(2, {"do": "hold", "sec": 200, "heading": 60, "alt_ft": 2200})
        self.assertIn("legs[2]", [p["at"] for p in h.assess(s)["problems"] if p["code"] == "terrain"])

    @unittest.skipUnless(sounds.skill_sounds, "the skill found has no sounds.py yet")
    def test_sounds(self):
        s = h.scenario()
        s["sounds"] = [{"id": "wind", "kind": "effect", "search": ["wind"], "use": [{"shot": "s1"}]}]
        self.assertEqual(h.assess(s)["problems"], [])
        s["sounds"].append({"id": "bell", "kind": "effect", "search": ["bell"], "use": [{"shot": "gone"}]})
        self.assertEqual([(p["code"], p["at"]) for p in h.assess(s)["problems"]], [("sounds", "sounds[1]")])
        self.assertTrue(h.assess({**s, "sounds": [{"id": ["x"]}, {}]})["problems"])
        self.assertIn("sounds", plan.shape_error({**s, "sounds": {"wind": 1}}))
        self.assertIn("sounds", plan.shape_error({**s, "sounds": ["wind"]}))

    def test_shots(self):
        s = h.scenario()
        s["shots"][8]["cue"] = "wp-Seefled"
        bad = [p for p in h.assess(s)["problems"] if p["code"] == "unknown-cue"]
        self.assertIn("wp-Seefeld", bad[0]["message"])
        s = h.scenario()
        s["shots"][1]["delaySec"] = 5
        self.assertIn("too-late", h.codes(h.assess(s)))
        s = h.scenario()
        s["shots"][0]["take"] = "epic-threshold"  # ground only, in the climb
        self.assertIn("wrong-moment", h.codes(h.assess(s)))

    def test_every_leg_sends_the_cues_the_pilot_sends(self):
        """The pilot's own phases, flown by the skill's fake aircraft, against what the timeline says."""
        sys.path.insert(0, os.path.join(skill.find(), "scripts"))
        import test_pilot as T
        e = T.S.runway_ends(T.airport())[0]
        lat, lon = T.S.along(e["lat"], e["lon"], 90, 30)
        legs = [{"do": "takeoff", "airport": "TEST", "runway": "09"}, {"do": "circuit", "airport": "TEST", "runway": "09"}, {"do": "land", "airport": "TEST", "runway": "09"}]
        _, cues, _, trace = T.fly(T.Fake(lat, lon, 301.17, 90, 0), legs)
        s = {**h.scenario(), "legs": legs, "start": {"at": "runway", "airport": "TEST", "runway": "09"}}
        r = plan.assess(s, h.takes(), lambda i: T.airport(), lambda pts: [300.0] * len(pts))
        mine = {c["cue"]: c["t"] for c in r["cues"]}
        self.assertEqual(set(cues), set(mine) - {"plan-end"})
        self.assertAlmostEqual(r["seconds"], trace[-1][0]["t"], delta=0.35 * r["seconds"])

    def test_all_legs_and_starts_without_an_airport(self):
        s = h.scenario()
        s["legs"] = [{"do": "taxi", "airport": "XXXX", "to": "26"}, {"do": "takeoff", "airport": "XXXX", "runway": "26"}, {"do": "hold", "sec": 60},
                     {"do": "orbit", "lat": 47.3, "lon": 11.3, "radius_m": 900, "alt_ft": 5000}, {"do": "circuit", "airport": "XXXX", "runway": "26"},
                     {"do": "land", "airport": "XXXX", "runway": "26", "stop": False}, {"do": "taxi", "airport": "XXXX", "to": "parking", "index": 2}]
        for start in ({"at": "parking", "airport": "XXXX", "index": 1}, {"at": "final", "airport": "XXXX", "runway": "26"}, {"at": "air", "lat": 47, "lon": 11, "alt_ft": 5000, "heading": 0}, {}):
            r = h.assess({**s, "start": start})
            self.assertGreater(r["seconds"], 300)
            self.assertTrue(any("Get it from the simulator" in n["message"] for n in r["notes"]))

    def test_unfinished_and_wrong_scenarios_never_raise(self):
        for change in ({}, {"legs": [{"do": "teleport"}]}, {"legs": [{"do": "route", "points": [{"name": "x"}]}]}, {"legs": [{"do": "orbit", "lat": "a", "lon": 1, "radius_m": 2}]},
                       {"aircraft": "ufo"}, {"shots": [{}]}, {"legs": [{"do": "hold", "sec": 5, "kt": "fast"}], "start": {"at": "air", "lat": 1, "lon": 1, "alt_ft": 9}}):
            self.assertTrue(h.assess({**store.blank(), **change})["problems"], change)

    def test_heights_unknown_are_said_not_guessed(self):
        self.assertNotIn("climb", h.codes(h.assess(h.scenario(), known=False, heights=lambda p: [None] * len(p))))
        r = h.assess(h.scenario(), heights=lambda p: [None] * len(p))
        self.assertTrue(r["pending"])
        self.assertNotIn("terrain", h.codes(r))

    def test_a_terrain_problem_says_from_when_to_when(self):
        s = h.scenario()
        s["legs"][1]["points"][1]["alt_ft"] = 3500
        r = h.assess(s)
        low = [p for p in r["problems"] if p["code"] == "terrain"]
        self.assertTrue(low)
        for p in low:
            self.assertTrue(any(a <= p["t"] <= b for a, b in p["spans"]), p)  # the worst moment is in one
            self.assertTrue(all(0 <= a < b <= r["seconds"] for a, b in p["spans"]), p)

    def test_two_low_stretches_near_one_waypoint_stay_apart(self):
        profile = {"limits": {"min_agl_m": 60}}  # 100 m with the margin
        path = [{"t": 10.0 * i, "alt_m": 500, "field_m": None, "on_ground": False, "at": "legs[0]", "name": "Zirl"} for i in range(8)]
        ground = [0, 450, 480, 0, None, 460, 0, 0]
        p, = plan.terrain_problems(path, ground, profile)
        self.assertEqual((p["t"], p["spans"]), (20.0, [[5.0, 25.0], [45.0, 55.0]]))
        path[2]["name"] = "Telfs"  # another place: two problems, which meet
        a, b = plan.terrain_problems(path, ground, profile)
        self.assertEqual((a["spans"], b["spans"]), ([[5.0, 15.0], [45.0, 55.0]], [[15.0, 25.0]]))
        p, = plan.terrain_problems(path[:2], ground, profile)  # nothing after it
        self.assertEqual(p["spans"], [[5.0, 10.0]])


class Publishing(unittest.TestCase):
    """The studio skill's publish/ folder, read into pieces and fields to paste. Markdown is never changed."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        self.folder = h.publish_kit(self.root)
        self.kit = publish.kit(self.root)
        self.by = {p["id"]: p for p in self.kit["pieces"]}

    def tearDown(self):
        self.tmp.cleanup()

    def fields(self, piece):
        return {(s["platform"], f["label"]): f for s in self.by[piece]["sections"] for f in s["fields"]}

    def test_pieces_in_posting_order(self):
        self.assertTrue(self.kit["ready"])
        self.assertEqual([(p["id"], p["kind"]) for p in self.kit["pieces"]],
                         [("youtube-flight.md", "youtube"), ("short-s1-saddle.md", "short"), ("social.md#reddit", "reddit"), ("social.md", "social"), ("odd.md", "other")])
        self.assertEqual(self.kit["loose"], [])

    def test_the_youtube_video(self):
        p, f = self.by["youtube-flight.md"], self.fields("youtube-flight.md")
        self.assertEqual(p["video"], "videos/flight.mp4")
        self.assertEqual(p["pictures"], ["miniatures/flight-thumb-2-valley.jpg", "miniatures/flight-thumb-1-ridge.jpg"])  # the pick first
        title = f[("YouTube", "Title")]
        self.assertEqual(title["text"], "Can a Skyhawk Clear the Seefeld Saddle?")
        self.assertEqual([o["text"] for o in title["options"]], ["Can a Skyhawk Clear the Seefeld Saddle?", "Over the Saddle"])
        self.assertEqual(title["limit"], 100)
        d = f[("YouTube", "Description")]
        self.assertEqual(d["text"], "\nA Skyhawk looks for the low way out of the Inn valley.\nLivery: [LIVERY CREDIT]\n\nCHAPTERS\n0:00 Take-off".strip("\n"))
        self.assertEqual((d["limit"], f[("YouTube", "Tags")]["limit"]), (5000, 500))
        self.assertEqual(f[("YouTube", "Tags")]["count"], len("msfs 2020,cessna 172,innsbruck") + 4)  # quotes around the tags of two words
        self.assertEqual(p["places"], ["YouTube"])
        self.assertIn("Settings:", p["sections"][0]["notes"])  # about the piece, not to paste

    def test_a_short_per_platform(self):
        p, f = self.by["short-s1-saddle.md"], self.fields("short-s1-saddle.md")
        self.assertEqual(f[("YouTube Shorts", "Title")]["text"], "Can it clear the saddle?")
        self.assertEqual(f[("YouTube Shorts", "Description")]["text"], "Line one.\nLine two #MSFS2020")  # line breaks kept
        self.assertEqual((f[("TikTok", "Caption")]["text"], f[("TikTok", "Caption")]["limit"]), ("A caption for TikTok #msfs", 2200))
        self.assertEqual(p["pictures"][0], "miniatures/short-s1-saddle-cover-2-b.png")  # "Pick: cover 2"
        self.assertEqual(p["places"], ["YouTube Shorts", "TikTok"])

    def test_reddit_on_its_own(self):
        f = self.fields("social.md#reddit")
        self.assertEqual(f[("Reddit", "Title")]["text"], "I flew a Skyhawk through the Seefeld saddle")
        self.assertEqual(f[("Reddit", "Body")]["text"], "The saddle is at 1,200 m.\n\nVideo: [VIDEO LINK]")
        self.assertEqual(self.by["social.md#reddit"]["places"], ["r/flightsim", "r/MicrosoftFlightSim"])
        self.assertEqual(self.by["social.md#reddit"]["pictures"], ["miniatures/card-1200x630.png"])
        x = self.fields("social.md")
        self.assertEqual([k[1] for k in x], ["Post 1", "Post 2"])
        self.assertEqual(x[("X / Bluesky", "Post 1")]["limit"], 280)

    def test_the_index_and_the_placeholders(self):
        r = self.kit["readme"]
        self.assertEqual(r["before"], ["**The livery.** Fill in `[LIVERY CREDIT]` in `youtube-flight.md`.", "Read each subreddit's rules."])
        self.assertEqual(r["order"], ["The video.", "The Short the day after."])
        self.assertEqual([n["name"] for n in r["notes"]], ["Not verified"])
        self.assertEqual({x["name"]: x["files"] for x in self.kit["placeholders"]},
                         {"[LIVERY CREDIT]": ["README.md", "youtube-flight.md"], "[VIDEO LINK]": ["social.md"]})

    def test_odd_files_never_raise_and_nothing_changes(self):
        self.assertEqual(self.by["odd.md"]["places"], ["Posted"])
        for name, text in h.KIT.items():
            with open(os.path.join(self.folder, name), encoding="utf-8") as f:
                self.assertEqual(f.read(), text)
        self.assertEqual(publish.kit(os.path.join(self.root, "nowhere"))["ready"], False)

    def test_without_a_kit_the_finished_files_show(self):
        import shutil
        shutil.rmtree(self.folder)
        for n in ["final.mp4", "cut-music.mp4", "raw/take.mp4", "thumbs/t1.jpg", "segments/a.mp4"]:
            os.makedirs(os.path.dirname(os.path.join(self.root, n)), exist_ok=True)
            open(os.path.join(self.root, n), "wb").close()
        k = publish.kit(self.root)
        self.assertEqual((k["ready"], k["loose"]), (False, ["cut-music.mp4", "final.mp4", "thumbs/t1.jpg"]))


def studio():
    """The studio skill beside the sim-pilot skill, or None when it has no files for videos yet."""
    folder = os.path.join(os.path.dirname(skill.find()), "studio")
    return folder if os.path.isdir(os.path.join(folder, "references", "publish-schema")) else None


VIDEO = {
    "schema": "publish/1", "id": "youtube-flight", "source": {"app": "sim-pilot", "project": "saddle"}, "kind": "video", "language": "en",
    "video": {"file": "videos/flight.mp4", "sha256": "a" * 64, "seconds": 250, "width": 1920, "height": 1080},
    "pictures": {"pick": "miniatures/flight-thumb-2-valley.jpg", "all": ["miniatures/flight-thumb-1-ridge.jpg", "miniatures/flight-thumb-2-valley.jpg"]},
    "youtube": {"title": "Can it clear the saddle?", "titles": ["Can it clear the saddle?", "Over the Saddle"], "description": "The low way out.\n[LIVERY CREDIT]",
                "tags": ["msfs 2020", "cessna"], "category": "GAMING", "madeForKids": False, "isAiGeneratedContent": False},
    "tiktok": {"caption": "Low! #msfs"}, "posts": [{"where": "Reddit", "title": "I flew it", "text": "All of it."}],
    "rights": {"platforms": ["youtube", "tiktok"], "credits": []}, "notes": "Post it on a Friday.", "later": {"kept": True},
}


class VideoFiles(unittest.TestCase):
    """publish/<id>.json and posted.json, which Flight-Studio and Shorts-Studio share."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        self.folder = h.publish_kit(self.root)
        self.put("youtube-flight.json", VIDEO)

    def tearDown(self):
        self.tmp.cleanup()

    def put(self, name, data):
        with open(os.path.join(self.folder, name), "w", encoding="utf-8") as f:
            f.write(data if isinstance(data, str) else json.dumps(data))

    def get(self, name):
        with open(os.path.join(self.folder, name), encoding="utf-8") as f:
            return f.read() if name.endswith(".md") else json.load(f)

    def piece(self, name="youtube-flight.md"):
        return next(p for p in publish.kit(self.root)["pieces"] if p["id"] == name)

    @unittest.skipUnless(studio(), "the skill found has no publish-schema yet")
    def test_the_skills_own_examples(self):
        examples = os.path.join(studio(), "references", "publish-schema", "examples")
        for kind in ("good", "bad"):
            names = os.listdir(os.path.join(examples, kind))
            self.assertTrue(names)
            for n in names:
                x = kitfile.load(os.path.join(examples, kind, n))
                with self.subTest(n):
                    self.assertEqual(kitfile.fault(x, x["id"]) is None, kind == "good", kitfile.fault(x, x["id"]))

    def test_odd_files_are_refused_and_never_raise(self):
        self.assertIsNone(kitfile.fault(VIDEO, "youtube-flight"))
        self.assertIsNotNone(kitfile.fault(VIDEO, "youtube-other"))
        for k in VIDEO:
            for bad in (None, 1, "x", [], {}, [1], [{}], {"all": 3, "pick": 1, "titles": [[]], "platforms": [{}], "credits": [1]}):
                if k not in ("later", "notes", "language", "posts"):
                    with self.subTest(f"{k}: {bad}"):
                        self.assertIsNotNone(kitfile.fault({**VIDEO, k: bad}, "youtube-flight"))
        for x in (None, [], "x", 1):
            self.assertIsNotNone(kitfile.fault(x, "youtube-flight"))

    def test_a_piece_from_its_file(self):
        p = self.piece()
        f = {(s["platform"], x["label"]): x for s in p["sections"] for x in s["fields"]}
        self.assertEqual((p["title"], p["video"], p["pictures"][0]), ("Can it clear the saddle?", "videos/flight.mp4", "miniatures/flight-thumb-2-valley.jpg"))
        self.assertEqual(p["places"], ["YouTube", "TikTok", "Reddit"])
        self.assertEqual([o["best"] for o in f[("YouTube", "Title")]["options"]], [True, False])
        self.assertEqual((f[("YouTube", "Tags")]["text"], f[("YouTube", "Tags")]["limit"]), ("msfs 2020, cessna", 500))
        self.assertEqual((f[("TikTok", "Caption")]["text"], f[("Reddit", "Title")]["text"], f[("Reddit", "Body")]["text"]), ("Low! #msfs", "I flew it", "All of it."))
        self.assertIn("Post it on a Friday.", p["sections"][0]["notes"])
        self.assertIn({"name": "[LIVERY CREDIT]", "files": ["README.md", "youtube-flight.md"]}, publish.kit(self.root)["placeholders"])
        self.assertNotIn("saves", self.piece("short-s1-saddle.md"))  # an older kit's piece, from Markdown alone
        os.remove(os.path.join(self.folder, "youtube-flight.md"))
        self.assertEqual(self.piece()["file"], "publish/youtube-flight.json")

    def test_a_file_with_a_mistake_shows_the_text_and_says_so(self):
        self.put("youtube-flight.json", {**VIDEO, "schema": "publish/2"})
        p = self.piece()
        self.assertEqual(p["title"], "YouTube: the flight")
        self.assertIn("youtube-flight.json can't be used", p["fault"])
        os.remove(os.path.join(self.folder, "youtube-flight.md"))
        self.put("youtube-flight.json", "{")
        self.assertIn("not valid JSON", self.piece()["fault"])

    def test_a_choice_goes_into_the_file(self):
        hand = self.get("youtube-flight.md")
        self.assertTrue(kitfile.choose(self.folder, "youtube-flight", title="Over the Saddle"))
        self.assertTrue(kitfile.choose(self.folder, "youtube-flight", picture="miniatures/flight-thumb-1-ridge.jpg"))
        x = self.get("youtube-flight.json")
        self.assertEqual((x["youtube"]["title"], x["youtube"]["titles"][0]), ("Over the Saddle", "Can it clear the saddle?"))
        self.assertEqual((x["pictures"]["pick"], x["later"]), ("miniatures/flight-thumb-1-ridge.jpg", {"kept": True}))
        self.assertEqual(self.get("youtube-flight.md"), hand)  # written by hand: never replaced
        p = self.piece()
        self.assertEqual((p["pictures"][0], p["sections"][1]["fields"][0]["chosen"]), ("miniatures/flight-thumb-1-ridge.jpg", 1))
        for bad in ({"title": "Another"}, {"picture": "miniatures/none.jpg"}, {"picture": "../x.jpg"}):
            self.assertFalse(kitfile.choose(self.folder, "youtube-flight", **bad))
        self.assertFalse(kitfile.choose(self.folder, "../youtube-flight", title="Over the Saddle"))
        self.assertFalse(kitfile.choose(self.folder, "short-s1-saddle", title="x"))

    @unittest.skipUnless(studio() and kitfile.shutil.which("node"), "needs Node.js and a skill with publish-json.mjs")
    def test_the_text_is_made_again_by_the_skill(self):
        os.remove(os.path.join(self.folder, "youtube-flight.md"))
        kitfile.choose(self.folder, "youtube-flight", title="Over the Saddle")
        self.assertTrue(self.get("youtube-flight.md").startswith("# YouTube: Over the Saddle"))
        kitfile.choose(self.folder, "youtube-flight", title="Can it clear the saddle?")
        self.assertTrue(self.get("youtube-flight.md").startswith("# YouTube: Can it clear the saddle?"))

    def test_ticks_are_shared_and_old_ones_move(self):
        desk = publish.Publishing(os.path.join(self.root, "data"))
        desk.posted = {"run": {"youtube-flight.md|TikTok": {"at": 1000.5, "link": "not a link"}, "short-s1-saddle.md|YouTube Shorts": {"at": 2000, "link": ""},
                               "social.md#reddit|r/flightsim": {"at": 3000, "link": ""}, "README|Read": {"at": 4000, "link": ""}}}
        other = {"short-else": {"youtube": {"at": "2026-12-01T10:00:00+01:00", "url": "https://youtu.be/e", "of": "1"}, "vimeo": {"at": "2026-12-01T10:00:00Z"}}}
        self.put("posted.json", {"schema": "posted/1", "posted": other, "later": 1})
        before = desk.of("run", self.folder)
        self.assertEqual(before["short-else.md|YouTube Shorts"]["link"], "https://youtu.be/e")
        self.assertEqual(len(before), 5)
        after = desk.mark("run", "youtube-flight.md", "YouTube", True, "youtu.be/x", self.folder)
        self.assertEqual(set(after), {*before, "youtube-flight.md|YouTube"})
        x = self.get("posted.json")
        self.assertEqual((x["later"], x["posted"]["short-else"]), (1, other["short-else"]))
        self.assertEqual(x["posted"]["youtube-flight"]["youtube"]["url"], "https://youtu.be/x")
        self.assertEqual(x["posted"]["youtube-flight"]["tiktok"], {"at": "1970-01-01T00:16:40.500Z"})
        self.assertEqual(sorted(desk.posted["run"]), ["README|Read", "social.md#reddit|r/flightsim"])
        # The day stays when the link changes, and what another app said of it too
        desk.mark("run", "short-else.md", "YouTube Shorts", True, "https://youtu.be/f", self.folder)
        self.assertEqual(self.get("posted.json")["posted"]["short-else"]["youtube"], {"at": "2026-12-01T09:00:00.000Z", "of": "1", "url": "https://youtu.be/f"})
        self.assertNotIn("youtube-flight.md|YouTube", desk.mark("run", "youtube-flight.md", "YouTube", False, "", self.folder))
        with self.assertRaises(store.Refused):
            desk.mark("run", "youtube-flight.md", "YouTube", True, "javascript:alert(1)", self.folder)
        # A file this version can't read is never written over, and no tick is lost
        self.put("posted.json", '{"schema": "posted/2"}')
        with self.assertRaises(store.Refused):
            desk.mark("run", "youtube-flight.md", "YouTube", True, "", self.folder)
        self.assertEqual(self.get("posted.json"), {"schema": "posted/2"})


class Served(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = self.tmp.name
        self.repo, self.data = os.path.join(d, "repo"), os.path.join(d, "data")
        os.makedirs(self.repo)
        with open(os.path.join(d, "s.json"), "w") as f:
            json.dump(h.scenario(), f)
        self.env = {"FAKE_LOG": os.path.join(d, "log"), "FAKE_SCENARIO": os.path.join(d, "s.json"), "MEDIA_LEDGER": os.path.join(d, "history.jsonl")}
        os.environ.update(self.env)
        self.app = server.App(self.repo, self.data, h.hills, command=[sys.executable, "-B", os.path.join(h.ROOT, "tests", "fake_claude.py")], library=h.library(self.data))
        threading.Thread(target=self.app.http.serve_forever, daemon=True).start()

    def tearDown(self):
        run = self.app.claude.running()
        if run:
            claude.kill_tree(self.app.claude.load(run)["turns"][-1]["pid"])
        time.sleep(0.6)
        self.app.http.shutdown()
        self.app.http.server_close()
        for k in self.env:
            os.environ.pop(k, None)
        self.tmp.cleanup()

    def ask(self, method, path, body=None, **headers):
        c = http.client.HTTPConnection("127.0.0.1", self.app.port, timeout=20)
        base = {"Cookie": f"simpilot{self.app.port}={self.app.token}", "Host": f"127.0.0.1:{self.app.port}"}
        if body is not None:
            base.update({"Content-Type": "application/json", "Origin": f"http://127.0.0.1:{self.app.port}"})
        c.request(method, path, None if body is None else json.dumps(body), {k: v for k, v in {**base, **headers}.items() if v is not None})
        r = c.getresponse()
        raw = r.read()
        c.close()
        return r.status, json.loads(raw) if r.headers.get_content_type() == "application/json" else raw, r.headers

    def wait(self, run, seconds=15):
        end = time.time() + seconds
        while time.time() < end:
            w = self.ask("GET", f"/api/work/{run}")[1]
            if not w["turns"][-1]["busy"]:
                return w
            time.sleep(0.1)
        self.fail("still busy")

    def test_only_the_page_gets_in(self):
        self.assertEqual(self.ask("GET", "/api/runs", Cookie=None)[0], 401)
        self.assertEqual(self.ask("GET", "/api/ping")[:2], (200, {"ok": True}))
        self.assertEqual(self.ask("GET", "/api/ping", Cookie=None)[0], 401)
        self.assertEqual(self.ask("GET", "/api/runs", Host="evil.example")[0], 403)
        self.assertEqual(self.ask("POST", "/api/runs", {"name": "a"}, Origin="http://evil.example")[0], 403)
        self.assertEqual(self.ask("POST", "/api/runs", {"name": "a"}, **{"Content-Type": "text/plain"})[0], 415)
        self.assertEqual(self.ask("GET", "/?key=wrong", Cookie=None)[0], 403)
        status, _, head = self.ask("GET", f"/?key={self.app.token}", Cookie=None)
        self.assertEqual((status, head["Location"]), (303, "/"))
        self.assertIn("HttpOnly", head["Set-Cookie"])
        self.assertEqual(self.ask("GET", "/")[0], 200)
        for path in ("/../app.py", "/%2e%2e/app.py", "/files/..%2f..%2fx/a.md", "/api/runs/..%2f.."):
            self.assertEqual(self.ask("GET", path)[0], 404, path)

    def test_the_flights_folder_can_be_changed(self):
        old = self.ask("POST", "/api/runs", {"name": "Before"})[1]["id"]
        os.makedirs(self.data, exist_ok=True)
        with open(os.path.join(self.data, "settings.json"), "w") as f:
            json.dump({"other": 1}, f)
        new = os.path.join(self.tmp.name, "my flights")
        for typed in (new, os.path.join(new, "out", "media"), f'"{new}"'):
            self.assertEqual(self.ask("PUT", "/api/folder", {"path": typed})[:2], (200, {"folder": os.path.join(new, "out", "media")}))
        with open(os.path.join(self.data, "settings.json")) as f:
            self.assertEqual(json.load(f), {"other": 1, "repo": new})
        self.assertEqual(self.ask("GET", "/api/runs")[1]["runs"], [])
        made = self.ask("POST", "/api/runs", {"name": "After"})[1]["id"]
        self.assertTrue(os.path.isfile(os.path.join(new, "out", "media", made, "scenario.json")))
        self.assertTrue(os.path.isfile(os.path.join(self.repo, "out", "media", old, "scenario.json")))
        blocked = os.path.join(self.tmp.name, "file")
        open(blocked, "w").close()
        for wrong in ("", "flights", blocked, None):
            self.assertEqual(self.ask("PUT", "/api/folder", {"path": wrong})[0], 422, wrong)
        self.app.claude.running = lambda: made
        try:
            self.assertEqual(self.ask("PUT", "/api/folder", {"path": self.repo})[0], 409)
        finally:
            del self.app.claude.running
        self.assertEqual(self.app.runs.repo, new)
        self.assertEqual(self.ask("PUT", "/api/folder", {"path": self.repo})[0], 200)
        self.assertEqual([r["id"] for r in self.ask("GET", "/api/runs")[1]["runs"]], [old])

    def test_the_page_asks_for_the_folder_when_there_is_none(self):
        gone = os.path.join(self.tmp.name, "gone")
        for last in (None, gone):  # the first start, then a drive that isn't connected
            if last:
                store.remember_repo(self.data, last)
            self.app.runs.use(None)
            got = self.ask("GET", "/api/runs")[1]
            self.assertEqual((got["runs"], got["folder"], got["missing"]), ([], None, last))
            self.assertEqual(got["suggested"], last or os.path.join(os.path.expanduser("~"), "Sim Pilot"))
            self.assertEqual(self.ask("GET", "/api/usage")[0], 200)
            self.assertEqual(self.ask("GET", "/")[0], 200)
            for method, path, body in (("POST", "/api/runs", {"name": "a"}), ("GET", "/api/runs/web", None), ("POST", "/api/ideas", {}),
                                       ("GET", "/files/web/a.mp4", None), ("GET", "/sounds/a.mp3", None)):
                self.assertEqual(self.ask(method, path, body)[0], 409, path)
            self.assertFalse(os.path.exists(gone))
            self.assertEqual(self.ask("PUT", "/api/folder", {"path": self.repo})[0], 200)
            self.assertEqual(self.ask("POST", "/api/runs", {"name": f"After {last and 'the drive'}"})[0], 200)

    def test_plan_a_flight_by_hand(self):
        run = self.ask("POST", "/api/runs", {"name": "Out through Seefeld"})[1]["id"]
        self.assertEqual(self.ask("POST", "/api/runs", {"name": "out through seefeld!"})[0], 409)
        got = self.ask("GET", f"/api/runs/{run}")[1]
        sc = {**h.scenario(), "project": got["scenario"]["project"], "pilot": got["scenario"]["pilot"], "mine": {"kept": 1}}
        status, saved, _ = self.ask("PUT", f"/api/runs/{run}", {"scenario": sc, "base": got["version"]})
        self.assertEqual(status, 200)
        path = os.path.join(self.repo, "out", "media", run, "scenario.json")
        with open(path, encoding="utf-8") as f:
            self.assertEqual(json.load(f), sc)
        with open(path, "a") as f:
            f.write("\n")  # someone else changes it
        self.assertEqual(self.ask("PUT", f"/api/runs/{run}", {"scenario": sc, "base": saved["version"]})[0], 409)
        self.assertEqual(self.ask("PUT", f"/api/runs/{run}", {"scenario": {"legs": 1}, "base": "x"})[0], 422)
        r = self.ask("POST", f"/api/check/{run}", {})[1]  # the real scenario.py, without a simulator
        self.assertTrue(any("runways not checked" in n for n in r["notes"]) or not r["ok"], r)
        copied = self.ask("POST", "/api/runs", {"name": "again", "copy": run})[1]["id"]
        self.assertEqual(self.ask("GET", f"/api/runs/{copied}")[1]["scenario"]["slug"], "again")
        with open(path, "w") as f:
            f.write("{ broken")
        rows = {r["id"]: r for r in self.ask("GET", "/api/runs")[1]["runs"]}
        self.assertIn("not valid JSON", rows[run]["error"])
        self.assertIsNone(rows[copied]["error"])

    def test_run_the_skill_with_buttons(self):
        run = self.ask("POST", "/api/runs", {"invent": True, "idea": "Escape the Inn valley"})[1]["id"]
        self.assertTrue(run.endswith("escape-the-inn-valley"))
        w = self.wait(run)
        t = w["turns"][-1]
        self.assertEqual((t["question"], t["options"], w["done"]), ("Is this the story you want to film?", ["Yes, keep it", "Another story"], ["invent"]))
        self.assertNotIn("```", t["text"])
        self.assertEqual(t["steps"][0]["text"], "Look at what was filmed before")
        self.assertEqual(self.ask("GET", f"/api/runs/{run}")[1]["scenario"]["project"], f"out/media/{run}")
        time.sleep(0.7)
        self.ask("POST", f"/api/work/{run}", {"step": "music"})
        w = self.wait(run)
        self.assertEqual(w["turns"][-1]["refused"], [{"rule": "Bash(curl *)", "what": "curl https://example.com/a.wav"}])
        self.assertNotIn("music", w["done"])
        os.makedirs(os.path.join(self.repo, "out", "media", run, "music"))
        with open(os.path.join(self.repo, "out", "media", run, "music", "a.wav"), "wb") as f:
            f.write(bytes(range(100)))
        time.sleep(0.7)
        self.ask("POST", f"/api/work/{run}", {"step": "ask", "say": "I allowed what was refused. Go on.", "allow": ["Bash(curl *)", "Bash(rm *)"]})
        w = self.wait(run)
        self.assertEqual(w["turns"][-1]["files"], ["music/a.wav"])
        self.assertEqual([f["path"] for f in w["files"]], ["music/a.wav"])
        status, raw, head = self.ask("GET", f"/files/{run}/music/a.wav", Range="bytes=10-19")
        self.assertEqual((status, raw, head["Content-Range"]), (206, bytes(range(10, 20)), "bytes 10-19/100"))
        self.assertEqual(self.ask("GET", f"/files/{run}/scenario.json")[0], 404)
        self.assertNotIn("music", w["done"])
        time.sleep(0.7)
        self.ask("POST", f"/api/work/{run}", {"step": "ask", "say": 'I pick "Piano".'})
        self.assertIn("music", self.wait(run)["done"])  # the answer that ends it finishes the step its button started
        time.sleep(0.7)
        self.ask("POST", f"/api/work/{run}", {"step": "ask", "say": "close the run and make the take pack"})
        w = self.wait(run)
        self.assertEqual(([s for s in w["done"] if s != "ask"], w["turns"][-1]["finished"]), (["finish", "invent", "music"], ["finish"]))
        with open(self.env["FAKE_LOG"], encoding="utf-8") as f:
            calls = [json.loads(x) for x in f]
        self.assertTrue(calls[0]["text"].startswith("/media:sim-pilot "))
        self.assertIn("Escape the Inn valley", calls[0]["text"])
        self.assertNotIn("--resume", calls[0]["args"])
        self.assertEqual(calls[1]["args"][calls[1]["args"].index("--resume") + 1], "s-1")
        allowed = calls[2]["args"][calls[2]["args"].index("--allowedTools") + 1]
        self.assertIn("Bash(curl *)", allowed)
        self.assertNotIn("Bash(rm *)", allowed)  # never offered, so never allowed
        self.assertEqual(os.path.realpath(calls[0]["cwd"]), os.path.realpath(self.repo))

    def put_sound(self, name, data=bytes(range(100))):
        folder = os.path.join(self.repo, "in", "media")
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, name), "wb") as f:
            f.write(data)

    @unittest.skipUnless(sounds.skill_sounds, "the skill found has no sounds.py yet")
    def test_downloaded_sounds_are_listed_and_suggested(self):
        run = self.ask("POST", "/api/runs", {"name": "x"})[1]["id"]
        got = self.ask("GET", f"/api/sounds/{run}")[1]
        self.assertEqual((got["supported"], got["files"], got["suggest"]), (True, [], {}))
        now = self.ask("GET", f"/api/runs/{run}")[1]
        sc = {**now["scenario"], "sounds": [{"id": "wind", "kind": "effect", "search": ["wind"], "use": []}]}
        self.ask("PUT", f"/api/runs/{run}", {"scenario": sc, "base": now["version"]})
        self.put_sound("Desert Wind.mp3")
        self.put_sound("Pop.mp3")
        self.put_sound("notes.txt")
        got = self.ask("GET", f"/api/sounds/{run}")[1]
        self.assertEqual((sorted(f["name"] for f in got["files"]), got["suggest"]), (["Desert Wind.mp3", "Pop.mp3"], {"wind": ["Desert Wind.mp3"]}))
        self.assertEqual(self.ask("GET", "/api/sounds/nowhere")[0], 404)

    def test_downloaded_sounds_play_and_nothing_else_does(self):
        self.put_sound("Desert Wind.mp3")
        self.put_sound("sounds.json")
        status, raw, head = self.ask("GET", "/sounds/Desert%20Wind.mp3", Range="bytes=10-19")
        self.assertEqual((status, raw, head["Content-Range"], head.get_content_type()), (206, bytes(range(10, 20)), "bytes 10-19/100", "audio/mpeg"))
        os.makedirs(os.path.join(self.repo, "in", "media", "deep"))
        for path in (os.path.join(self.repo, "secret.mp3"), os.path.join(self.repo, "in", "media", "deep", "a.mp3")):
            with open(path, "wb") as f:
                f.write(b"x")
        for name in ("sounds.json", "../../secret.mp3", "..%2F..%2Fsecret.mp3", "..%5C..%5Csecret.mp3", "deep/a.mp3", "none.mp3", ""):
            self.assertEqual(self.ask("GET", f"/sounds/{name}")[0], 404, name)
        self.assertEqual(self.ask("GET", "/sounds/Desert%20Wind.mp3", Cookie=None)[0], 401)

    def test_an_older_skill_has_no_sounds(self):
        run = self.ask("POST", "/api/runs", {"name": "x"})[1]["id"]
        old, sounds.skill_sounds = sounds.skill_sounds, None
        try:
            self.assertFalse(self.ask("GET", f"/api/sounds/{run}")[1]["supported"])
        finally:
            sounds.skill_sounds = old

    def test_the_steps_speak_of_sounds(self):
        for step in ("invent", "cut", "music"):
            self.assertIn("`sounds`", claude.STEPS[step])
        self.assertIn("make no samples", claude.STEPS["music"])

    def test_the_takes_a_flight_uses_go_with_it(self):
        run = self.ask("POST", "/api/runs", {"name": "x"})[1]["id"]
        got = self.ask("GET", f"/api/runs/{run}")[1]
        self.assertIn("air-showcase", got["library"]["takes"])
        sc = {**h.scenario(), "project": got["scenario"]["project"], "pilot": got["scenario"]["pilot"]}
        sc["shots"][3]["take"] = "air-showcase"
        self.ask("PUT", f"/api/runs/{run}", {"scenario": sc, "base": got["version"]})
        folder = os.path.join(self.repo, "out", "media", run, "takes")
        self.assertFalse(os.path.exists(folder))
        seen = self.ask("GET", f"/api/version/{run}")[1]["moves"]
        self.assertEqual(seen, got["library"]["moves"])
        self.ask("POST", f"/api/work/{run}", {"step": "music"})
        self.wait(run)
        self.assertEqual(sorted(os.listdir(folder)), ["air-flyby.json", "air-showcase.json", "high-orbit.json", "low-hang.json", "tail-chase.json"])
        self.assertNotEqual(self.ask("GET", f"/api/version/{run}")[1]["moves"], seen)
        self.assertEqual(self.ask("GET", f"/api/library/{run}")[1]["takes"]["air-showcase"]["group"], "Sequences")

    def test_inventing_knows_every_take(self):
        self.wait(self.ask("POST", "/api/runs", {"invent": True, "idea": "x"})[1]["id"])
        with open(self.env["FAKE_LOG"], encoding="utf-8") as f:
            self.assertIn("air-showcase (78 s, air, sequence)", json.loads(f.readline())["text"])

    def test_ideas_are_tried_before_they_are_shown(self):
        run = self.ask("POST", "/api/runs", {"name": "x"})[1]["id"]
        sc = h.scenario()
        sc["legs"][1]["points"][1]["alt_ft"] = 3500  # into the hill
        self.ask("POST", f"/api/ideas/{run}", {"scenario": sc, "kind": "fix"})
        end = time.time() + 10
        while ((got := self.ask("POST", f"/api/ideas/{run}", {"scenario": sc})[1])["busy"] or any(p["result"]["pending"] for p in got["proposals"])) and time.time() < end:
            time.sleep(0.1)
        self.assertIsNone(got["error"])
        good = got["proposals"][0]
        self.assertEqual((good["left"], good["new"], good["parts"]), (0, [], ["legs"]))
        self.assertGreaterEqual(good["solved"], 1)
        self.assertEqual(good["scenario"]["legs"][1]["points"][1]["alt_ft"], 5000)
        self.assertEqual(got["failed"], 1)  # the fake's second one touches the project folder
        self.assertAlmostEqual(got["used"]["cost"], 0.03)
        with open(self.env["FAKE_LOG"], encoding="utf-8") as f:
            sent = json.loads(f.readlines()[-1])
        self.assertIn("Zirl", sent["text"])
        self.assertEqual(sent["args"][sent["args"].index("--tools") + 1], "")
        self.assertIsNone(self.ask("POST", f"/api/ideas/{run}", {"scenario": sc, "close": True})[1]["kind"])

    def test_what_was_used(self):
        run = self.ask("POST", "/api/runs", {"name": "x"})[1]["id"]
        for _ in range(2):  # the second result carries the first one's total
            self.ask("POST", f"/api/work/{run}", {"step": "ask", "say": "hello"})
            self.wait(run)
            time.sleep(0.6)
        u = self.ask("GET", "/api/usage")[1]
        self.assertEqual([round(r["cost"], 4) for r in u["rows"]], [0.25, 0.25])
        self.assertEqual(u["rows"][0]["tokens"], {"in": 10, "out": 100, "read": 1000, "write": 50})
        self.assertEqual({l["kind"]: l["used"] for l in u["limits"]}, {"five_hour": 0.42, "seven_day": 0.21})
        self.assertEqual(u["usual"], {"ask": 0.25})
        self.assertEqual(self.ask("PUT", "/api/usage", {"model": "opus", "cap": 5})[1]["prefs"]["cap"], 5)
        self.assertEqual(self.ask("PUT", "/api/usage", {"cap": "lots"})[0], 422)
        self.ask("POST", f"/api/work/{run}", {"step": "ask", "say": "hello"})  # may fly: no cost limit
        self.wait(run)
        self.ask("POST", f"/api/work/{run}", {"step": "cut"})
        self.wait(run)
        with open(self.env["FAKE_LOG"], encoding="utf-8") as f:
            free, capped = [json.loads(x)["args"] for x in f.readlines()[-2:]]
        self.assertIn("opus", free)
        self.assertNotIn("--max-budget-usd", free)
        self.assertEqual(capped[capped.index("--max-budget-usd") + 1], "5")

    def test_finds_the_copy_in_vs_code(self):
        name = "claude.exe" if os.name == "nt" else "claude"
        self.assertIsNone(skill.from_editor(self.tmp.name))
        for version in ("2.1.9", "2.1.120"):
            folder = os.path.join(self.tmp.name, ".vscode", "extensions", f"anthropic.claude-code-{version}-win32-x64", "resources", "native-binary")
            os.makedirs(folder)
            with open(os.path.join(folder, name), "w"):
                pass
            os.chmod(os.path.join(folder, name), 0o755)
        self.assertIn("2.1.120", skill.from_editor(self.tmp.name))

    def test_changes_that_make_no_sense_are_refused(self):
        A, sc = ideas.apply, {"legs": [1, 2], "a": {}}
        self.assertEqual(A(sc, [{"op": "insert", "path": "/legs/-", "json": "3"}, {"op": "remove", "path": "/legs/0", "json": ""}])["legs"], [2, 3])
        self.assertEqual(sc["legs"], [1, 2])
        for path, js in (("/project", '"x"'), ("legs", "1"), ("/legs/9", "1"), ("/legs/0/x", "1"), ("/a", "{")):
            with self.assertRaises(ValueError):
                A(sc, [{"op": "set", "path": path, "json": js}])
        with self.assertRaises(ValueError):
            A(sc, [{"op": "set", "path": "/a", "json": "1"}], ("legs",))

    def test_errors_and_plain_answers(self):
        run = self.ask("POST", "/api/runs", {"name": "x"})[1]["id"]
        self.ask("POST", f"/api/work/{run}", {"step": "ask", "say": "please fail"})
        self.assertIn("Invalid API key", self.wait(run)["turns"][-1]["error"])
        self.ask("POST", f"/api/work/{run}", {"step": "ask", "say": "hello"})
        self.assertEqual(self.wait(run)["turns"][-1]["text"], "Plain words without a block.")
        self.assertEqual(self.ask("POST", f"/api/work/{run}", {"step": "ask", "say": " "})[0], 422)

    def test_stop_waits_for_the_pilot_and_a_restart_finds_the_work(self):
        run = self.ask("POST", "/api/runs", {"name": "x"})[1]["id"]
        pilot = os.path.join(self.repo, "out", "media", run, "pilot")
        os.makedirs(pilot)
        self.ask("POST", f"/api/work/{run}", {"step": "film"})
        self.assertEqual(self.ask("POST", f"/api/work/{run}", {"step": "cut"})[0], 409)
        self.assertEqual(self.ask("POST", "/api/runs", {"invent": True})[0], 409)
        again = claude.Claude(store.Runs(self.repo), self.data)  # the app was closed and opened
        self.assertEqual(again.running(), run)
        flying = threading.Event()  # the heartbeat file is shared with a real pilot: never touch it here
        flying.set()
        self.app.claude.flown = lambda: pilot if flying.is_set() else None
        pid = again.load(run)["turns"][-1]["pid"]
        t = threading.Thread(target=self.app.claude.end, args=(run, 0, 20, 1))
        t.start()
        try:
            time.sleep(1.5)
            self.assertTrue(os.path.exists(os.path.join(pilot, "STOP")))
            self.assertTrue(claude.alive(pid))  # not before the aircraft is handed back
        finally:
            flying.clear()  # the pilot hands the aircraft back
            t.join(15)
        self.assertFalse(claude.alive(pid))
        self.assertTrue(self.wait(run)["turns"][-1]["stopped"])

    def put_files(self, run, names):
        root = os.path.join(self.repo, "out", "media", run)
        for n in names:
            os.makedirs(os.path.dirname(os.path.join(root, n)), exist_ok=True)
            with open(os.path.join(root, n), "wb") as f:
                f.write(b"x" * 10)
        return root

    def test_what_a_flight_hands_over_to_post(self):
        run = self.ask("POST", "/api/runs", {"name": "Over the saddle"})[1]["id"]
        root = os.path.join(self.repo, "out", "media", run)
        h.publish_kit(root)
        got = self.ask("GET", f"/api/publish/{run}")[1]
        self.assertEqual((got["ready"], len(got["pieces"]), got["values"], got["posted"]), (True, 5, {}, {}))
        # Filled in once, for every flight; a value that isn't a placeholder is not kept
        self.assertEqual(self.ask("PUT", "/api/publish", {"values": {"[VIDEO LINK]": "https://youtu.be/x", "nonsense": "y"}})[1]["values"], {"[VIDEO LINK]": "https://youtu.be/x"})
        posted = self.ask("PUT", f"/api/publish/{run}", {"piece": "social.md#reddit", "place": "r/flightsim", "posted": True, "link": "https://reddit.com/r/flightsim/1"})[1]["posted"]
        at = posted["social.md#reddit|r/flightsim"]["at"]
        posted = self.ask("PUT", f"/api/publish/{run}", {"piece": "social.md#reddit", "place": "r/flightsim", "posted": True, "link": "https://reddit.com/r/flightsim/2"})[1]["posted"]
        self.assertEqual(posted["social.md#reddit|r/flightsim"], {"at": at, "link": "https://reddit.com/r/flightsim/2"})  # the day it was posted stays
        again = server.App(self.repo, self.data, h.hills, command=self.app.claude.command, library=h.library(self.data))
        try:
            self.assertEqual(again.kit(run)["values"], {"[VIDEO LINK]": "https://youtu.be/x"})
            self.assertEqual(list(again.kit(run)["posted"]), ["social.md#reddit|r/flightsim"])
        finally:
            again.http.server_close()
        self.assertEqual(self.ask("PUT", f"/api/publish/{run}", {"piece": "social.md#reddit", "place": "r/flightsim", "posted": False})[1]["posted"], {})
        # A video with a file of its own keeps the title chosen, and its ticks are beside it
        with open(os.path.join(root, "publish", "youtube-flight.json"), "w", encoding="utf-8") as f:
            json.dump(VIDEO, f)
        status, got, _ = self.ask("PUT", f"/api/publish/{run}", {"piece": "youtube-flight.md", "title": "Over the Saddle"})
        self.assertEqual((status, got["pieces"][0]["title"]), (200, "Over the Saddle"))
        self.assertEqual(self.ask("PUT", f"/api/publish/{run}", {"piece": "youtube-flight.md", "title": "Another"})[0], 409)
        self.ask("PUT", f"/api/publish/{run}", {"piece": "youtube-flight.md", "place": "YouTube", "posted": True})
        self.assertTrue(os.path.isfile(os.path.join(root, "publish", "posted.json")))
        self.assertEqual(self.ask("GET", f"/api/clean/{run}")[1]["groups"][10]["files"], 1)  # not among the videos to delete
        self.assertEqual(self.ask("PUT", "/api/publish/nowhere", {"piece": "a", "place": "b", "posted": True})[0], 404)
        # Explorer opens only on a file of this flight
        self.assertEqual(self.ask("POST", f"/api/reveal/{run}", {"path": "../../../x"})[0], 404)
        self.assertEqual(self.ask("POST", f"/api/reveal/{run}", {"path": "publish/videos/none.mp4"})[0], 404)
        # The copy files are served as text for the reader
        status, body, head = self.ask("GET", f"/files/{run}/publish/social.md")
        self.assertEqual((status, head.get_content_type()), (200, "text/plain"))
        self.assertIn("Reddit".encode(), body)

    def test_delete_what_a_flight_made(self):
        self.app.claude.flown = lambda: None  # the heartbeat file is shared with a real pilot: never touch it here
        run = self.ask("POST", "/api/runs", {"invent": True, "idea": "x"})[1]["id"]
        self.wait(run)
        root = self.put_files(run, ["raw/film.mkv", "raw/film.mp4.part", "segments/a.mp4", "edit/list.txt", "checks/screen-0.jpg", "pilot/pilot.jsonl",
                                    "pilot/STOP", "film.json", "music/samples/a.wav", "videos/x.mp4", "final.mp4", "takes/epic.json",
                                    "stage/base.FLT", "lessons.md", "notes/odd.bin", "x.tmp"])
        got = self.ask("GET", f"/api/clean/{run}")[1]
        groups = {g["key"]: g for g in got["groups"]}
        self.assertEqual({k: g["files"] for k, g in groups.items() if g["files"]},
                         {"temp": 3, "edit": 2, "checks": 1, "logs": 2, "raw": 1, "music": 1, "finals": 2, "takes": 1, "stage": 1, "lessons": 1, "other": 1, "talk": 3})
        self.assertEqual([k for k, g in groups.items() if not g["keep"]], ["temp", "edit", "checks", "logs"])
        self.assertIsNone(got["busy"])
        self.assertEqual(self.ask("POST", f"/api/clean/{run}", {"groups": []})[0], 422)
        done = self.ask("POST", f"/api/clean/{run}", {"groups": ["temp", "edit", "nonsense"]})[1]
        self.assertEqual((done["files"], done["size"], done["stayed"], done["gone"]), (5, 50, [], False))
        self.assertFalse(os.path.exists(os.path.join(root, "segments")))  # empty folders go too
        self.assertTrue(os.path.isfile(os.path.join(root, "raw", "film.mkv")))
        self.assertTrue(os.path.isfile(os.path.join(root, "scenario.json")))
        self.assertEqual(self.ask("GET", f"/api/work/{run}")[1]["turns"][0]["step"], "invent")  # the conversation stays
        # Never while the pilot flies it
        self.app.claude.flown = lambda: os.path.join(root, "pilot")
        self.assertEqual(self.ask("GET", f"/api/clean/{run}")[1]["busy"], "The pilot is flying this flight. Wait until the aircraft is handed back.")
        self.assertEqual(self.ask("POST", f"/api/clean/{run}", {"groups": ["raw"]})[0], 409)
        self.assertEqual(self.ask("POST", f"/api/reset/{run}", {})[0], 409)
        self.assertTrue(os.path.isfile(os.path.join(root, "raw", "film.mkv")))
        self.app.claude.flown = lambda: None
        # From scratch, keeping the plan and the user's saved flight
        before = self.ask("GET", f"/api/runs/{run}")[1]
        done = self.ask("POST", f"/api/reset/{run}", {"keep": ["plan", "stage"]})[1]
        self.assertEqual(done["version"], before["version"])
        left = sorted(os.path.relpath(os.path.join(d, n), root).replace(os.sep, "/") for d, _, ns in os.walk(root) for n in ns)
        self.assertEqual(left, ["scenario.json", "stage/base.FLT"])
        self.assertEqual(self.ask("GET", f"/api/work/{run}")[1]["turns"], [])
        self.assertFalse([r for r in self.ask("GET", "/api/usage")[1]["rows"] if r["run"] == run])
        # From scratch, the plan too
        sc = before["scenario"]
        done = self.ask("POST", f"/api/reset/{run}", {})[1]
        now = self.ask("GET", f"/api/runs/{run}")[1]
        self.assertEqual(now["version"], done["version"])
        self.assertEqual((now["scenario"]["slug"], now["scenario"]["project"], now["scenario"]["legs"]), (sc["slug"], f"out/media/{run}", []))
        self.assertFalse(os.path.exists(os.path.join(root, "stage")))
        # A new request starts a new conversation
        self.ask("POST", f"/api/work/{run}", {"step": "invent"})
        self.assertEqual(len(self.wait(run)["turns"]), 1)
        with open(self.env["FAKE_LOG"], encoding="utf-8") as f:
            self.assertNotIn("--resume", [json.loads(x) for x in f][-1]["args"])
        # The whole flight
        done = self.ask("POST", f"/api/clean/{run}", {"whole": True})[1]
        self.assertTrue(done["gone"])
        self.assertFalse(os.path.exists(root))
        self.assertNotIn(run, [r["id"] for r in self.ask("GET", "/api/runs")[1]["runs"]])
        self.assertFalse([n for n in os.listdir(self.app.claude.folder) if n.startswith(run)])

    def test_the_aircraft_shows_live_only_on_its_own_run(self):
        run = self.ask("POST", "/api/runs", {"name": "x"})[1]["id"]
        other = self.ask("POST", "/api/runs", {"name": "y"})[1]["id"]
        self.assertEqual(self.ask("GET", f"/api/live/{run}")[1], {"flying": False, "film": None})
        pilot = os.path.join(self.repo, "out", "media", run, "pilot")
        os.makedirs(pilot)
        with open(os.path.join(pilot, "pilot.jsonl"), "w") as f:
            f.write(json.dumps({"t": 1, "cue": "airborne"}) + "\n")
            f.write(json.dumps({"t": 2, "phase": "route", "lat": 47.3, "lon": 11.2, "alt_ft": 5000, "hdg": 270, "gs": 100}) + "\n")
            f.write('{"t": 3, "cue": "wp-Zi')  # being written
        self.app.claude.flown = lambda: pilot  # the heartbeat file is shared with a real pilot: never touch it here
        got = self.ask("GET", f"/api/live/{run}")[1]
        self.assertEqual((got["flying"], got["lat"], got["lon"], got["hdg"], got["phase"]), (True, 47.3, 11.2, 270, "route"))
        self.assertEqual(self.ask("GET", f"/api/live/{other}")[1], {"flying": False, "film": None})
        self.app.claude.flown = lambda: None
        self.assertEqual(self.ask("GET", f"/api/live/{run}")[1], {"flying": False, "film": None})

    def test_the_aircraft_comes_with_the_latest_cue_of_this_flight(self):
        run = self.ask("POST", "/api/runs", {"name": "x"})[1]["id"]
        pilot = os.path.join(self.repo, "out", "media", run, "pilot")
        os.makedirs(pilot)
        path = os.path.join(pilot, "pilot.jsonl")
        at = lambda t: {"t": t, "phase": "route", "lat": 47.3, "lon": 11.2}
        with open(path, "w") as f:  # an earlier flight in the same log
            for line in ({"t": 1, "cue": "wp-A"}, {"t": 2, "cue": "plan-end"}, {"t": 10, "cue": "wp-A"}, at(12), {"t": 13, "cue": "wp-B"}):
                f.write(json.dumps(line) + "\n")
            f.write(json.dumps(at(20)) + "\n")
        self.app.claude.flown = lambda: pilot  # the heartbeat file is shared with a real pilot: never touch it here
        live = lambda: self.ask("GET", f"/api/live/{run}")[1]["cue"]
        self.assertEqual(live(), {"cue": "wp-B", "n": 0, "ago": 7})
        with open(path, "a") as f:  # read on from where it stopped, a line being written left for later
            f.write(json.dumps({"t": 25, "cue": "wp-A"}) + "\n" + json.dumps(at(30)) + "\n" + '{"t": 31, "cue": "wp-')
        self.assertEqual(live(), {"cue": "wp-A", "n": 1, "ago": 5})
        with open(path, "w") as f:  # a log started again
            f.write(json.dumps({"t": 5, "cue": "roll"}) + "\n" + json.dumps(at(6)) + "\n")
        self.assertEqual(live(), {"cue": "roll", "n": 0, "ago": 1})

    def test_the_path_flown_is_that_of_the_latest_flight(self):
        run = self.ask("POST", "/api/runs", {"name": "x"})[1]["id"]
        path = lambda: self.ask("GET", f"/api/flown/{run}")[1]["path"]
        self.assertEqual(path(), [])
        at = lambda t, lat: {"t": t, "phase": "route", "lat": lat, "lon": 11.2, "alt_ft": 5000.4}
        for folder, lines in (("rehearsal", [at(1, 40)]), ("pilot", [at(1, 47), {"t": 2, "cue": "plan-end"}, at(3, 48), at(3.2, 48.1), {"t": 4, "cue": "wp-A"}, at(5, 48.2), {"t": 6, "phase": "x"}, at(7, 48.3)])):
            os.makedirs(os.path.join(self.repo, "out", "media", run, folder))
            log = os.path.join(self.repo, "out", "media", run, folder, "pilot.jsonl")
            with open(log, "w") as f:
                f.write("".join(json.dumps(line) + "\n" for line in lines) + '{"t": 9, "la')  # being written
            os.utime(log, (time.time(), time.time() + (60 if folder == "pilot" else 0)))
        self.assertEqual(path(), [[48, 11.2, 5000], [48.2, 11.2, 5000], [48.3, 11.2, 5000]])
        with open(log, "a") as f:  # a flight that never ended, then another much later
            f.write("\n" + json.dumps(at(1000, 49)) + "\n")
        self.assertEqual(path(), [[49, 11.2, 5000]])

    def test_a_time_zone_is_asked_once_for_each_place(self):
        asked = []
        self.app.zones.fetch = lambda lat, lon: asked.append((lat, lon)) or "Europe/Vienna"
        for at in ("lat=47.31&lon=11.18", "lat=47.29&lon=11.22"):
            self.assertEqual(self.ask("GET", f"/api/zone?{at}")[1], {"zone": "Europe/Vienna"})
        self.assertEqual(asked, [(47.3, 11.2)])
        self.assertEqual(store.Zones(self.data, None)(47.3, 11.2), "Europe/Vienna")  # kept on disk

        def broken(lat, lon):
            raise OSError("no network")

        self.app.zones.fetch = broken
        self.assertEqual(self.ask("GET", "/api/zone?lat=0&lon=0")[1], {"zone": None})
        for at in ("lat=91&lon=0", "lat=nan&lon=0", "lat=x"):
            self.assertEqual(self.ask("GET", f"/api/zone?{at}")[0], 422, at)

    def test_the_shot_list_follows_the_latest_recording(self):
        run = self.ask("POST", "/api/runs", {"name": "x"})[1]["id"]
        root = os.path.join(self.repo, "out", "media", run)
        logs, pilot = os.path.join(root, "logs"), os.path.join(root, "pilot")
        os.makedirs(logs)
        os.makedirs(pilot)
        for name in ("film", "film2"):
            with open(os.path.join(root, f"{name}.json"), "w") as f:
                json.dump({"name": name, "pilot": f"out/media/{run}/pilot", "shots": []}, f)
        with open(os.path.join(logs, "film.shots.jsonl"), "w") as f:
            for n in ("a", "b", "c"):
                f.write(json.dumps({"name": n, "take": "t", "t0": 1, "t1": 2, "reason": "finished"}) + "\n")
        film = lambda: self.ask("GET", f"/api/live/{run}")[1]["film"]
        self.assertEqual((film()["name"], film()["now"], set(film()["shots"])), ("film", False, {"a", "b", "c"}))
        later = time.time() + 5
        with open(os.path.join(logs, "film2.shots.jsonl"), "w") as f:  # a new recording opens its own log before its first shot
            pass
        os.utime(os.path.join(logs, "film2.shots.jsonl"), (later, later))
        self.app.claude.flown = lambda: pilot  # the heartbeat file is shared with a real pilot: never touch it here
        self.assertEqual(film(), {"name": "film2", "now": True, "shots": {}, "recordings": 1, "list": [], "done": []})
        with open(os.path.join(logs, "film2.shots.jsonl"), "w") as f:
            f.write(json.dumps({"name": "a", "reason": "finished", "t0": 3, "t1": 9, "steady": 1.0}) + "\n")
            f.write(json.dumps({"name": "b", "reason": "skipped"}) + "\n")
            f.write(json.dumps({"name": "a", "reason": "finished", "t0": 4, "t1": 8}) + "\n")  # the same log, used again
            f.write('{"name": "b", "rea')  # being written
        os.utime(os.path.join(logs, "film2.shots.jsonl"), (later, later))
        self.assertEqual(film()["shots"], {"a": {"reason": "finished", "t0": 4, "t1": 8, "steady": None, "in": "film2"}})
        self.app.claude.flown = lambda: os.path.join(root, "rehearsal")  # a rehearsal films nothing
        self.assertFalse(film()["now"])
        self.app.claude.flown = lambda: None
        self.assertFalse(film()["now"])

    def test_shots_filmed_again_add_to_the_recording(self):
        run = self.ask("POST", "/api/runs", {"name": "x"})[1]["id"]
        root = os.path.join(self.repo, "out", "media", run)
        for d in ("logs", "refly"):
            os.makedirs(os.path.join(root, d))
        named = lambda names: [{"name": n} for n in names]
        path = os.path.join(root, "scenario.json")
        with open(path, encoding="utf-8") as f:
            sc = json.load(f)
        def put(path, value):
            with open(os.path.join(root, path), "w") as f:
                json.dump(value, f)
        put("scenario.json", {**sc, "shots": named("abcd")})
        put("film.json", {"name": "film", "shots": named("abcd")})
        put("film2.json", {"name": "film2", "shots": named("abc")})
        put("refly/a.shots.json", {"name": "refly-2", "pilot": f"out/media/{run}/pilot7", "shots": named("ad")})
        at = time.time() - 100
        for i, (name, got) in enumerate((("film", {"d": "finished"}), ("film2", {"a": "finished", "b": "skipped", "c": "skipped"}),
                                         ("refly-1", {"b": "finished"}), ("refly-2", {"a": "skipped"}))):
            log = os.path.join(root, "logs", f"{name}.shots.jsonl")
            with open(log, "w") as f:
                f.writelines(json.dumps({"name": n, "reason": r}) + "\n" for n, r in got.items())
            os.utime(log, (at + i, at + i))
        self.app.claude.flown = lambda: os.path.join(root, "pilot7")
        film = self.ask("GET", f"/api/live/{run}")[1]["film"]
        self.assertEqual({n: (s["reason"], s["in"]) for n, s in film["shots"].items()},  # not d: film2 began again
                         {"a": ("finished", "film2"), "b": ("finished", "refly-1"), "c": ("skipped", "film2")})
        self.assertEqual((film["name"], film["now"], film["recordings"], film["list"], film["done"]), ("refly-2", True, 3, ["a", "d"], ["a"]))

    def test_heights_are_fetched_once_and_failures_said(self):
        calls = []

        def slow(points):
            calls.append(len(points))
            return h.hills(points)

        x = store.Heights(self.data, slow)
        self.assertEqual(x([(47.0, 11.0)]), [None])
        time.sleep(0.3)
        self.assertIsNotNone(x([(47.0, 11.0)])[0])
        self.assertIsNotNone(store.Heights(self.data, slow)([(47.0, 11.0)])[0])  # kept on disk
        self.assertEqual(calls, [1])

        def broken(points):
            raise OSError("no network")

        y = store.Heights(os.path.join(self.data, "other"), broken)
        y([(1.0, 1.0)])
        time.sleep(0.2)
        self.assertEqual(y.state()["error"], "no network")

    def until(self, true, seconds=10):
        end = time.time() + seconds
        while not true():
            if time.time() > end:
                self.fail("it took too long")
            time.sleep(0.01)

    SEEFELD = (47.2, 10.95, 47.38, 11.4)

    def test_the_ground_comes_from_squares_kept_on_disk(self):
        asked = []

        def fetch(*key):
            asked.append(key)
            return h.tile(*key)

        relief = store.Relief(self.data, fetch)
        g = relief(*self.SEEFELD)
        self.assertEqual((g["heights"], g["error"]), (None, None))
        south, west, north, east = self.SEEFELD
        self.assertTrue(g["lat"] < south and g["lon"] < west)  # with room around the route
        self.assertTrue(g["lat"] + (g["rows"] - 1) * g["lat_step"] > north and g["lon"] + (g["cols"] - 1) * g["lon_step"] > east)
        self.until(lambda: relief(*self.SEEFELD)["heights"], 40)
        self.assertEqual(len(asked), len(set(asked)))  # nothing twice
        done = relief(*self.SEEFELD)
        self.assertEqual(len(done["heights"]), done["rows"] * done["cols"])
        off = [abs(done["heights"][r * done["cols"] + c] - h.hill(done["lat"] + r * done["lat_step"], done["lon"] + c * done["lon_step"])) for r in range(0, done["rows"], 7) for c in range(0, done["cols"], 7)]
        self.assertLess(max(off), 2)
        times = len(asked)
        again = store.Relief(self.data, fetch)  # kept on disk
        self.until(lambda: again(*self.SEEFELD)["heights"], 40)
        self.assertEqual((again(*self.SEEFELD)["heights"], len(asked)), (done["heights"], times))

    def test_the_ground_picture_and_the_safety_check_share_nothing(self):
        def broken(*key):
            raise OSError("no network")

        checked = []
        heights = store.Heights(self.data, lambda points: checked.append(len(points)) or h.hills(points))
        relief = store.Relief(self.data, broken)
        relief(*self.SEEFELD)
        self.until(lambda: not relief.busy)
        g = relief(*self.SEEFELD)
        self.assertEqual((g["heights"], g["error"], relief.busy), (None, "no network", False))  # and it doesn't insist
        self.assertEqual((heights.state(), checked), ({"fetching": False, "error": None}, []))
        relief.fetch, relief.retry = lambda *key: b"not a picture", 0
        relief(*self.SEEFELD)
        self.until(lambda: not relief.busy)
        self.assertEqual(relief(*self.SEEFELD)["error"], "not a terrain tile")
        self.assertFalse(os.path.exists(relief.folder))  # nothing wrong is kept

    def test_the_grid_fits_any_route(self):
        relief = store.Relief(self.data, h.tile)
        for box in (self.SEEFELD, (47, 11, 47, 11), (-33.9, 151.1, -33.8, 151.3), (40, -74, 51.5, 0), (-60, -180, 80, 180), (89.9, 0, 90, 10), (-90, 0, -89.9, 10), (-17, 179.8, -16.8, -179.9)):
            row, col, down, over, rows, cols = relief.grid(*box)
            self.assertTrue(1 < rows and 1 < cols and rows * cols <= store.Relief.MOST, (box, rows, cols))
            self.assertTrue(-90000 <= row and row + (rows - 1) * down <= 90000, box)
            z, xs, ys = relief.squares(*relief.grid(*box))
            self.assertEqual((len(xs), len(ys)), (cols, rows))
            self.assertTrue(0 <= min(ys) and max(ys) < 256 * 2 ** z - 1, box)
            self.assertLessEqual((xs[-1] - xs[0]) / 256 * (ys[0] - ys[-1]) / 256, store.Relief.TILES)
        row, col, _, over, _, cols = relief.grid(-17, 179.8, -16.8, -179.9)  # across the 180° line, and not round the world
        self.assertTrue(col < 180000 < col + (cols - 1) * over < 190000)
        south, west, north, east = self.SEEFELD
        self.assertEqual(relief.grid(*self.SEEFELD), relief.grid(south, west, north + 0.0001, east))

    def test_the_page_asks_for_the_ground(self):
        self.app.relief.fetch = h.tile
        at = "/api/ground?south=47.2&west=11.2&north=47.21&east=11.22"
        self.assertEqual(self.ask("GET", at, Cookie=None)[0], 401)
        self.until(lambda: self.ask("GET", at)[1]["heights"], 40)
        for wrong in ("", "?south=47&west=11&north=46&east=12", "?south=nan&west=11&north=48&east=12", "?south=47&west=11&north=48&east=inf", "?south=a&west=11&north=48&east=12"):
            self.assertEqual(self.ask("GET", "/api/ground" + wrong)[0], 422, wrong)


class OtherDevices(unittest.TestCase):
    """The listener for the local network, seen here on 127.0.0.1 as if it were the computer's network address."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.repo, self.data = os.path.join(self.tmp.name, "repo"), os.path.join(self.tmp.name, "data")
        os.makedirs(self.repo)
        os.environ["MEDIA_LEDGER"] = os.path.join(self.tmp.name, "history.jsonl")
        self.app = server.App(self.repo, self.data, h.hills, command=[sys.executable, "-B", os.path.join(h.ROOT, "tests", "fake_claude.py")], find=lambda: ["127.0.0.1"], library=h.library(self.data))
        self.app.lan.state["port"] = 0  # any free port for the test
        threading.Thread(target=self.app.http.serve_forever, daemon=True).start()

    def tearDown(self):
        self.app.close()
        os.environ.pop("MEDIA_LEDGER", None)
        self.tmp.cleanup()

    def ask(self, method, path, body=None, remote=False, key=None, **headers):
        port = self.app.lan_port if remote else self.app.port
        host = f"127.0.0.1:{port}"
        cookie = (f"simpilotlan{port}={key}" if key else None) if remote else f"simpilot{port}={self.app.token}"
        base = {"Cookie": cookie, "Host": host, "User-Agent": "Mozilla/5.0 (iPad; CPU OS 18_0 like Mac OS X) Safari/604.1"}
        if body is not None:
            base.update({"Content-Type": "application/json", "Origin": f"http://{host}"})
        c = http.client.HTTPConnection("127.0.0.1", port, timeout=20)
        c.request(method, path, None if body is None else json.dumps(body), {k: v for k, v in {**base, **headers}.items() if v is not None})
        r = c.getresponse()
        raw = r.read()
        c.close()
        return r.status, json.loads(raw) if r.headers.get_content_type() == "application/json" else raw, r.headers

    def test_off_until_turned_on(self):
        self.assertEqual(self.ask("GET", "/api/lan")[1]["running"], False)
        self.assertIsNone(self.app.lan_http)

    def test_a_taken_port_is_left_for_this_start_only(self):
        with socket.socket() as busy:
            busy.bind(("0.0.0.0", 0))
            busy.listen()
            taken = busy.getsockname()[1]
            self.app.lan.state["port"] = taken
            self.assertTrue(self.ask("PUT", "/api/lan", {"on": True})[1]["running"])
            self.assertNotEqual(self.app.lan_port, taken)
        self.assertEqual(self.app.lan.state["port"], taken)
        with open(os.path.join(self.data, "lan.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f)["port"], taken)

    def test_a_device_pairs_once_with_the_code(self):
        view = self.ask("PUT", "/api/lan", {"on": True})[1]
        self.assertTrue(view["running"])
        code = view["code"]["digits"]
        self.assertRegex(code, r"^\d{6}$")
        # unpaired: the pairing page and nothing else
        status, page, _ = self.ask("GET", "/", remote=True)
        self.assertEqual(status, 200)
        self.assertIn(b"Pair this device", page)
        status, body, _ = self.ask("GET", "/api/runs", remote=True)
        self.assertEqual((status, body.get("pair")), (401, True))
        self.assertEqual(self.ask("GET", "/files/x/a.md", remote=True)[0], 401)
        self.assertEqual(self.ask("GET", "/sounds/a.mp3", remote=True)[0], 401)
        self.assertEqual(self.ask("GET", "/api/runs", remote=True, Host="evil.example")[0], 403)
        self.assertEqual(self.ask("POST", "/api/pair", {"code": code}, remote=True, Origin="http://evil.example")[0], 403)
        wrong = "000000" if code != "000000" else "111111"
        self.assertEqual(self.ask("POST", "/api/pair", {"code": wrong}, remote=True)[0], 403)
        status, body, head = self.ask("POST", "/api/pair", {"code": code}, remote=True)
        self.assertEqual(status, 200)
        self.assertEqual(body["name"], "iPad, Safari")
        self.assertIn("HttpOnly", head["Set-Cookie"])
        key = re.search(r"simpilotlan\d+=([^;]+)", head["Set-Cookie"]).group(1)
        self.assertEqual(self.ask("GET", "/api/runs", remote=True, key=key)[0], 200)
        self.assertEqual(self.ask("POST", "/api/runs", {"name": "From the tablet"}, remote=True, key=key)[0], 200)
        # the code worked once
        self.assertEqual(self.ask("POST", "/api/pair", {"code": code}, remote=True)[0], 403)
        # a device can't manage the others, nor show codes
        self.assertEqual(self.ask("PUT", "/api/lan", {"on": False}, remote=True, key=key)[0], 403)
        self.assertEqual(self.ask("POST", "/api/lan", {"code": True}, remote=True, key=key)[0], 403)
        self.assertTrue(self.ask("GET", "/api/lan", remote=True, key=key)[1]["remote"])
        self.assertEqual(self.ask("POST", "/api/reveal/x", {"path": "a.mp4"}, remote=True, key=key)[0], 403)  # no folders opened from a tablet
        self.assertEqual(self.ask("POST", "/api/sounds", {}, remote=True, key=key)[0], 403)
        self.assertEqual(self.ask("PUT", "/api/folder", {"path": self.repo}, remote=True, key=key)[0], 403)
        self.assertEqual(self.ask("GET", "/sounds/a.mp3", remote=True, key=key)[0], 404)  # it may listen
        # the computer sees it, and the key is not kept
        devices = self.ask("GET", "/api/lan")[1]["devices"]
        self.assertEqual([d["name"] for d in devices], ["iPad, Safari"])
        self.assertNotIn("hash", devices[0])
        with open(os.path.join(self.data, "lan.json"), encoding="utf-8") as f:
            self.assertNotIn(key, f.read())
        # removed: out at once
        self.ask("POST", "/api/lan", {"remove": devices[0]["id"]})
        self.assertEqual(self.ask("GET", "/api/runs", remote=True, key=key)[0], 401)

    def test_a_code_dies_after_five_wrong_tries(self):
        code = self.ask("PUT", "/api/lan", {"on": True})[1]["code"]["digits"]
        wrong = "000000" if code != "000000" else "111111"
        for _ in range(5):
            self.assertEqual(self.ask("POST", "/api/pair", {"code": wrong}, remote=True)[0], 403)
        self.assertEqual(self.ask("POST", "/api/pair", {"code": code}, remote=True)[0], 403)
        self.assertIsNone(self.ask("GET", "/api/lan")[1]["code"])

    def test_a_device_can_forget_itself_and_off_closes_the_door(self):
        code = self.ask("PUT", "/api/lan", {"on": True})[1]["code"]["digits"]
        head = self.ask("POST", "/api/pair", {"code": code}, remote=True)[2]
        key = re.search(r"simpilotlan\d+=([^;]+)", head["Set-Cookie"]).group(1)
        self.assertEqual(self.ask("POST", "/api/lan", {"forget": True}, remote=True, key=key)[0], 200)
        self.assertEqual(self.ask("GET", "/api/runs", remote=True, key=key)[0], 401)
        port = self.app.lan_port
        self.ask("PUT", "/api/lan", {"on": False})
        with self.assertRaises(OSError):
            http.client.HTTPConnection("127.0.0.1", port, timeout=3).request("GET", "/")
        self.assertEqual(self.ask("POST", "/api/lan", {"code": True})[0], 409)


if __name__ == "__main__":
    unittest.main()
