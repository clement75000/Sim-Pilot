"""The launcher and the release build: python -B -m unittest discover -s tests. No network, no Start menu, no registry."""
import contextlib
import hashlib
import http.client
import io
import json
import os
import struct
import subprocess
import sys
import tempfile
import threading
import time
import unittest
import urllib.error
import zipfile
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "installer"))
sys.dont_write_bytecode = True
import build  # noqa: E402
import core  # noqa: E402
import icon  # noqa: E402
import launcher  # noqa: E402
import qr  # noqa: E402


def read(path):
    with open(path, "rb") as f:
        return f.read()


def app_zip(path, top=None, version="9.9.9", more=None):
    """A small app tree as a zip, with or without one top folder like GitHub's archives."""
    files = {n: "x" for n in core.NEEDED}
    files["simpilot/__init__.py"] = f'__version__ = "{version}"\n'
    files["installer/launch.py"] = "# the way in\n"
    files.update(more or {})
    with zipfile.ZipFile(path, "w") as z:
        for name, text in files.items():
            z.writestr(f"{top}/{name}" if top else name, text)
    return path


class Isolated(unittest.TestCase):
    """A home for the installation and a data folder of its own for each test."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.home = os.path.join(self.tmp.name, "Programs", "Sim Pilot")
        self.env = mock.patch.dict(os.environ, {"SIM_PILOT_HOME": self.home, "SIM_PILOT_DATA": os.path.join(self.tmp.name, "data")})
        self.env.start()

    def tearDown(self):
        self.env.stop()
        self.tmp.cleanup()


class WithoutTheSkill(unittest.TestCase):
    def test_the_launcher_and_the_build_start_on_a_computer_without_the_skill(self):
        """They install it: the app's modules that look for the skill as they load must stay out of them."""
        with tempfile.TemporaryDirectory() as tmp:
            env = {**os.environ, "SIM_PILOT_SKILL": tmp, "CLAUDE_CONFIG_DIR": tmp, "SIM_PILOT_DATA": tmp}
            code = ("import sys; sys.path.insert(0, 'installer'); import build, launcher; "
                    "assert 'simpilot.store' not in sys.modules and 'simpilot.plan' not in sys.modules, sorted(sys.modules)")
            r = subprocess.run([sys.executable, "-B", "-c", code], cwd=ROOT, env=env, capture_output=True, text=True, timeout=60)
            self.assertEqual(r.returncode, 0, r.stderr)


class Versions(unittest.TestCase):
    def test_versions_compare_as_numbers_and_a_development_build_is_older_than_any_release(self):
        self.assertEqual(core.parse_version("v1.10.0"), (1, 10, 0))
        self.assertIsNone(core.parse_version("dev-abc1234"))
        self.assertTrue(core.newer("1.10.0", "1.9.3"))
        self.assertFalse(core.newer("1.2.0", "1.2.0"))
        self.assertTrue(core.newer("0.1.0", "dev-abc1234"))
        self.assertFalse(core.newer("dev-abc1234", "0.1.0"))

    def test_checksums_are_read_in_both_forms(self):
        a, b = "a" * 64, "B" * 64
        self.assertEqual(core.parse_sums(f"{a}  one.zip\n{b} *two.zip\nnoise\n"), {"one.zip": a, "two.zip": b.lower()})

    def test_the_app_has_a_release_version(self):
        self.assertTrue(core.parse_version(core.VERSION))
        self.assertEqual(core.tree_version(ROOT), core.VERSION)


class Installing(Isolated):
    def test_a_github_archive_loses_its_top_folder(self):
        dest = os.path.join(self.tmp.name, "v")
        core.unpack(app_zip(os.path.join(self.tmp.name, "a.zip"), top="clement75000-Sim-Pilot-abc"), dest)
        self.assertTrue(core.is_tree(dest))
        self.assertFalse(os.path.exists(dest + ".part"))

    def test_a_zip_that_writes_outside_its_folder_or_is_not_the_app_is_refused(self):
        bad = os.path.join(self.tmp.name, "bad.zip")
        app_zip(bad, more={"../evil.txt": "x"})
        with self.assertRaisesRegex(core.Problem, "outside"):
            core.unpack(bad, os.path.join(self.tmp.name, "v"))
        self.assertFalse(os.path.exists(os.path.join(self.tmp.name, "evil.txt")))
        other = os.path.join(self.tmp.name, "other.zip")
        with zipfile.ZipFile(other, "w") as z:
            z.writestr("readme.txt", "hello")
        with self.assertRaisesRegex(core.Problem, "not Sim Pilot"):
            core.unpack(other, os.path.join(self.tmp.name, "w"))
        self.assertFalse(os.path.exists(os.path.join(self.tmp.name, "w")))
        with open(os.path.join(self.tmp.name, "junk.zip"), "wb") as f:
            f.write(b"not a zip")
        with self.assertRaisesRegex(core.Problem, "not a zip"):
            core.unpack(f.name, os.path.join(self.tmp.name, "x"))

    def test_only_the_current_and_the_previous_version_are_kept_and_one_can_go_back(self):
        for v in ("1.0.0", "1.1.0", "1.2.0"):
            core.add_version(self.home, v, archive=app_zip(os.path.join(self.tmp.name, v + ".zip"), version=v), channel="stable")
        self.assertEqual(sorted(os.listdir(os.path.join(self.home, "versions"))), ["1.1.0", "1.2.0"])
        state = core.read_state(self.home)
        self.assertEqual((state["current"], state["previous"]), ("1.2.0", "1.1.0"))
        self.assertEqual(sorted(state["versions"]), ["1.1.0", "1.2.0"])
        self.assertTrue(os.path.isfile(os.path.join(self.home, "launch.py")))
        state = core.go_back(self.home)
        self.assertEqual((state["current"], state["previous"]), ("1.1.0", "1.2.0"))
        self.assertTrue(core.installed(self.home))

    def test_there_is_no_going_back_from_a_first_install(self):
        core.add_version(self.home, "1.0.0", archive=app_zip(os.path.join(self.tmp.name, "a.zip")))
        with self.assertRaises(core.Problem):
            core.go_back(self.home)

    def test_the_way_in_starts_the_current_version_then_the_previous_then_the_zips_own(self):
        sys.path.insert(0, os.path.join(ROOT, "installer"))
        import launch
        here = os.path.join(self.tmp.name, "root")
        with mock.patch.object(launch, "HERE", here):
            with self.assertRaises(SystemExit):
                launch.launcher()
            zipped = os.path.join(here, "app", "installer", "launcher.py")
            os.makedirs(os.path.dirname(zipped))
            open(zipped, "w").close()
            self.assertEqual(launch.launcher(), zipped)
            with open(os.path.join(here, "install.json"), "w") as f:
                json.dump({"current": "2.0.0", "previous": "1.0.0"}, f)
            before = os.path.join(here, "versions", "1.0.0", "installer", "launcher.py")
            os.makedirs(os.path.dirname(before))
            open(before, "w").close()
            self.assertEqual(launch.launcher(), before)  # 2.0.0 is missing: the previous one starts

    def test_the_bundled_python_is_copied_once_per_version(self):
        source = os.path.join(self.tmp.name, "python")
        os.makedirs(source)
        for name, text in (("python.exe", "x"), ("VERSION.txt", "3.14.11")):
            with open(os.path.join(source, name), "w") as f:
                f.write(text)
        self.assertTrue(core.install_python(self.home, source))
        self.assertFalse(core.install_python(self.home, source))
        self.assertEqual(core.python_version(os.path.join(self.home, "python")), "3.14.11")

    def test_the_repository_is_remembered_where_the_app_looks_for_it(self):
        core.remember_repo(self.tmp.name)
        with open(os.path.join(os.environ["SIM_PILOT_DATA"], "settings.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f), {"repo": os.path.abspath(self.tmp.name)})
        self.assertEqual(core.remembered_repo(), os.path.abspath(self.tmp.name))


class Updates(Isolated):
    def release(self, version="0.2.0"):
        return {"tag_name": f"v{version}", "html_url": "https://example.invalid/r", "body": "Notes", "published_at": "2026-12-01T00:00:00Z",
                "assets": [{"name": f"sim-pilot-app-{version}.zip", "id": 11}, {"name": "SHA256SUMS", "id": 12}]}

    def github(self, answers, gh=None):
        def fetch(url, accept):
            if url not in answers:
                raise urllib.error.HTTPError(url, 404, "Not Found", {}, io.BytesIO())
            return answers[url]
        return core.GitHub(fetch=fetch, gh=gh or (lambda *a: (_ for _ in ()).throw(core.Problem("NO_GH"))))

    def test_a_stable_update_is_checked_against_its_checksum_then_installed(self):
        data = read(app_zip(os.path.join(self.tmp.name, "a.zip"), version="0.2.0"))
        sums = f"{hashlib.sha256(data).hexdigest()}  sim-pilot-app-0.2.0.zip\n".encode()
        g = self.github({core.API + "/releases/latest": json.dumps(self.release()).encode(),
                         core.API + "/releases/assets/11": data, core.API + "/releases/assets/12": sums})
        offer = g.latest("stable")
        self.assertEqual((offer["version"], offer["file"]), ("0.2.0", "sim-pilot-app-0.2.0.zip"))
        state = core.update(self.home, offer, g)
        self.assertEqual((state["current"], state["channel"]), ("0.2.0", "stable"))

    def test_a_damaged_download_is_not_installed(self):
        g = self.github({core.API + "/releases/latest": json.dumps(self.release()).encode(),
                         core.API + "/releases/assets/11": b"broken", core.API + "/releases/assets/12": ("0" * 64 + "  sim-pilot-app-0.2.0.zip").encode()})
        with self.assertRaisesRegex(core.Problem, "damaged"):
            core.update(self.home, g.latest("stable"), g)
        self.assertFalse(core.installed(self.home))

    def test_development_is_the_newest_commit_on_master(self):
        sha = "abcdef0123456789" * 2 + "abcdef01"
        message = "Merge pull request #27 from clement75000/feat/x\n\nfeat(x): new"
        g = self.github({core.API + "/commits/master": json.dumps({"sha": sha, "commit": {"message": message, "committer": {"date": "2026-12-23T14:00:07Z"}}}).encode(),
                         core.API + f"/zipball/{sha}": read(app_zip(os.path.join(self.tmp.name, "d.zip"), top="o-r-abc"))})
        offer = g.latest("development")
        self.assertEqual((offer["version"], offer["notes"]), ("dev-abcdef0", "feat(x): new"))
        state = core.update(self.home, offer, g)
        self.assertEqual(state["channel"], "development")
        self.assertEqual(state["versions"]["dev-abcdef0"]["title"], "feat(x): new")  # the window says what it is
        self.assertEqual((state["versions"]["dev-abcdef0"]["sha"], state["versions"]["dev-abcdef0"]["date"]), (sha, "2026-12-23T14:00:07Z"))
        self.assertEqual(core.commit_title("fix(app): one line"), "fix(app): one line")

    def test_a_private_repository_is_read_through_gh_or_explained(self):
        asked = []
        g = self.github({}, gh=lambda *a: asked.append(a) or json.dumps(self.release("0.3.0")).encode())
        self.assertEqual(g.latest("stable")["version"], "0.3.0")
        self.assertEqual(asked[0][-1], f"repos/{core.REPO}/releases/latest")
        with self.assertRaisesRegex(core.Problem, "GitHub CLI"):
            self.github({}).latest("stable")
        none = self.github({}, gh=lambda *a: (_ for _ in ()).throw(core.Problem("gh: Not Found (HTTP 404)")))
        with self.assertRaisesRegex(core.Problem, "No release has been published yet"):
            none.latest("stable")

    def test_a_release_without_the_app_zip_is_not_offered(self):
        r = self.release()
        r["assets"] = r["assets"][1:]
        with self.assertRaisesRegex(core.Problem, "no sim-pilot-app"):
            self.github({core.API + "/releases/latest": json.dumps(r).encode()}).latest("stable")


class Needs(Isolated):
    def test_sim_pilot_is_ready_with_claude_the_skill_and_a_folder_and_the_rest_is_optional(self):
        none = dict(path="", which=lambda n, path=None: None, python=lambda p: None, find_claude=lambda: None,
                    find_skill=lambda: None, msfs=lambda: None, repo=lambda: None)
        found = core.checks(**none)
        self.assertFalse(core.ready(found))
        by = {c["id"]: c for c in found}
        self.assertEqual(by["claude"]["fix"], "winget")
        self.assertIsNone(by["skill"]["fix"])  # Claude Code installs it, once it is there
        everything = dict(none, find_claude=lambda: "C:/claude.exe", find_skill=lambda: "C:/skill", repo=lambda: self.tmp.name)
        found = core.checks(**everything)
        self.assertTrue(core.ready(found))
        self.assertEqual({c["id"]: c["fix"] for c in found}["claude"], "signin")
        self.assertFalse({c["id"]: c["ok"] for c in found}["ffmpeg"])


class QrCodes(unittest.TestCase):
    # The QR code of "http://192.168.1.10:4392/" with mask 0, as the qrcode package of npm draws it (version 2, level M).
    ADDRESS = [
        "1111111000101001101111111", "1000001011100101001000001", "1011101000001001001011101", "1011101000000000001011101",
        "1011101010010001101011101", "1000001000110101101000001", "1111111010101010101111111", "0000000001101101000000000",
        "1010101000101110000010010", "0101010011100010001100001", "1001001100010110101110111", "1101110001000100111110010",
        "0001001001101111101101011", "0101110001111110011101001", "1001001010011000110110111", "0100100111001101011101010",
        "1010001001011111111111000", "0000000011110110100011111", "1111111000000111101010011", "1000001000001111100011000",
        "1011101010111110111110000", "1011101000000011110010100", "1011101011101011110011001", "1000001001000110110011010",
        "1111111011100110111100011"]

    def test_an_address_is_encoded_module_for_module_as_a_reference_encoder_does(self):
        rows = ["".join("1" if v else "0" for v in row) for row in qr.encode("http://192.168.1.10:4392/", mask=0)]
        self.assertEqual(rows, self.ADDRESS)

    def test_the_version_grows_with_the_text_and_has_its_finders(self):
        for size, version in ((14, 1), (15, 2), (78, 5), (140, 8), (200, 10)):
            rows = qr.encode("x" * size)
            self.assertEqual(len(rows), 17 + 4 * version, size)
            for x, y in ((0, 0), (len(rows) - 7, 0), (0, len(rows) - 7)):  # the three finders' corners are dark
                self.assertTrue(rows[y][x] and rows[y + 6][x + 6] and not rows[y + 1][x + 1])
        with self.assertRaises(ValueError):
            qr.encode("x" * 300)

    def test_the_path_draws_the_dark_modules_inside_the_quiet_zone(self):
        code = qr.svg_path([[True, True, False], [False, False, True], [False, False, False]], quiet=4)
        self.assertEqual(code, {"size": 11, "path": "M4 4h2v1h-2zM6 5h1v1h-1z"})


class Built(unittest.TestCase):
    def test_the_icon_is_an_ico_of_pngs_with_the_usual_sizes(self):
        data = icon.ico(sizes=(16, 32))
        reserved, kind, count = struct.unpack("<HHH", data[:6])
        self.assertEqual((reserved, kind, count), (0, 1, 2))
        width, _, _, _, _, bits, size, offset = struct.unpack("<BBBBHHII", data[6:22])
        self.assertEqual((width, bits), (16, 32))
        self.assertEqual(data[offset:offset + 8], b"\x89PNG\r\n\x1a\n")
        self.assertEqual(icon.colour(14, 8), icon.WHITE)  # the waypoint
        self.assertEqual(icon.colour(16, 30), icon.GROUND)
        self.assertIsNone(icon.colour(0.2, 0.2))  # the rounded corner

    def test_the_release_holds_the_launcher_the_app_and_python_and_its_checksums(self):
        with tempfile.TemporaryDirectory() as tmp:
            py = os.path.join(tmp, "python.zip")
            with zipfile.ZipFile(py, "w") as z:
                for name in ("python.exe", "pythonw.exe", "python314._pth", "LICENSE.txt"):
                    z.writestr(name, "x")
            with mock.patch.object(build, "PYTHON_SHA256", core.sha256(py)), mock.patch.object(build.icon, "ico", lambda: b"ICO"), \
                    contextlib.redirect_stdout(io.StringIO()):
                full, app = build.build(os.path.join(tmp, "dist"), py)
            v = core.VERSION
            self.assertEqual(os.path.basename(full), f"sim-pilot-{v}-win-x64.zip")
            with zipfile.ZipFile(app) as z:
                names = set(z.namelist())
                self.assertTrue(set(core.NEEDED) <= names)
                self.assertIn("installer/sim-pilot.ico", names)
                self.assertFalse([n for n in names if n.startswith("tests/") or "__pycache__" in n or n.endswith("build.py")])
            with zipfile.ZipFile(full) as z:
                names = set(z.namelist())
                for n in ("Sim Pilot/Sim Pilot.cmd", "Sim Pilot/launch.py", "Sim Pilot/python/pythonw.exe", "Sim Pilot/python/VERSION.txt", "Sim Pilot/app/app.py"):
                    self.assertIn(n, names)
                self.assertIn(b"\r\n", z.read("Sim Pilot/Sim Pilot.cmd"))
                self.assertNotIn(b"\n\n", z.read("Sim Pilot/Sim Pilot.cmd").replace(b"\r\n", b""))
            with open(os.path.join(tmp, "dist", "SHA256SUMS"), encoding="utf-8") as f:
                sums = core.parse_sums(f.read())
            self.assertEqual(sums[os.path.basename(app)], core.sha256(app))
            # The launcher installs from what it unpacks
            dest = os.path.join(tmp, "v")
            core.unpack(app, dest)
            self.assertEqual(core.tree_version(dest), v)

    def test_a_python_that_is_not_the_pinned_one_stops_the_build(self):
        with tempfile.TemporaryDirectory() as tmp:
            py = os.path.join(tmp, "python.zip")
            with zipfile.ZipFile(py, "w") as z:
                z.writestr("python.exe", "other")
            with self.assertRaises(SystemExit):
                build.build(os.path.join(tmp, "dist"), py)


class Window(Isolated):
    """The launcher's page, served on this computer only, to its own window only."""

    def setUp(self):
        super().setUp()
        quiet = mock.patch.object(launcher, "log", lambda *a: None)
        quiet.start()
        self.addCleanup(quiet.stop)
        self.l = launcher.Launcher()
        threading.Thread(target=self.l.http.serve_forever, daemon=True).start()
        self.host = f"127.0.0.1:{self.l.port}"

    def tearDown(self):
        self.l.http.shutdown()
        self.l.http.server_close()
        super().tearDown()

    def ask(self, method, path, body=None, cookie=True, host=None, kind="application/json"):
        c = http.client.HTTPConnection("127.0.0.1", self.l.port, timeout=10)
        headers = {"Host": host or self.host}
        if cookie:
            headers["Cookie"] = f"launcher{self.l.port}={self.l.token}"
        if body is not None:
            headers["Content-Type"] = kind
        c.request(method, path, body=json.dumps(body) if body is not None else None, headers=headers)
        r = c.getresponse()
        data = r.read()
        c.close()
        return r, data

    def test_the_address_with_its_key_sets_the_cookie_and_nothing_works_without_it(self):
        r, _ = self.ask("GET", f"/?key={self.l.token}", cookie=False)
        self.assertEqual(r.status, 303)
        self.assertIn(f"launcher{self.l.port}={self.l.token}", r.getheader("Set-Cookie"))
        self.assertIn("SameSite=Strict", r.getheader("Set-Cookie"))
        self.assertEqual(self.ask("GET", "/?key=wrong", cookie=False)[0].status, 403)
        self.assertEqual(self.ask("GET", "/api/state", cookie=False)[0].status, 401)
        self.assertEqual(self.ask("GET", "/api/state", host="localhost.evil:80")[0].status, 403)
        self.assertEqual(self.ask("POST", "/api/quit", {}, kind="text/plain")[0].status, 415)

    def test_the_page_and_the_apps_styles_are_served_with_the_csp_and_nothing_beside_them(self):
        r, data = self.ask("GET", "/")
        self.assertEqual(r.status, 200)
        self.assertIn(b"launcher.mjs", data)
        self.assertIn("script-src 'self'", r.getheader("Content-Security-Policy"))
        self.assertEqual(self.ask("GET", "/app/vendor/preact-htm.mjs")[0].status, 200)
        self.assertEqual(self.ask("GET", "/app/app.css")[0].getheader("Content-Type"), "text/css; charset=utf-8")
        self.assertEqual(self.ask("GET", "/../launcher.py")[0].status, 404)
        self.assertEqual(self.ask("GET", "/app/../../app.py")[0].status, 404)

    def test_from_a_checkout_it_is_the_setup_and_says_it_cannot_install(self):
        r, data = self.ask("GET", "/api/state")
        view = json.loads(data)
        self.assertEqual((view["mode"], view["version"]), ("setup", core.VERSION))
        self.assertFalse(view["can_install"])
        r, data = self.ask("POST", "/api/install", {})
        self.assertEqual(r.status, 409)
        self.assertIn("release zip", json.loads(data)["error"])

    def test_setup_installs_the_bundled_python_and_app_then_hands_over(self):
        py = os.path.join(self.tmp.name, "bundle", "python")
        os.makedirs(py)
        for name in ("python.exe", "pythonw.exe", "VERSION.txt"):
            open(os.path.join(py, name), "w").close()
        self.l.bundle_python = py
        with mock.patch.object(launcher, "make_shortcuts") as links, mock.patch.object(launcher, "register") as entry:
            r, _ = self.ask("POST", "/api/install", {"desktop": False, "autostart": True})
            self.assertEqual(r.status, 200)
            for _ in range(200):
                job = json.loads(self.ask("GET", "/api/state")[1])["job"]
                if job["state"] != "running":
                    break
                time.sleep(0.05)
        self.assertEqual(job["state"], "done", job)
        state = core.read_state(self.home)
        self.assertEqual((state["current"], state["prefs"]), (core.VERSION, {"desktop": False, "autostart": True}))
        self.assertTrue(os.path.isfile(os.path.join(self.home, "versions", core.VERSION, "app.py")))
        self.assertTrue(os.path.isfile(os.path.join(self.home, "python", "pythonw.exe")))
        self.assertEqual(sorted(os.listdir(os.path.join(self.home, "versions", core.VERSION))), sorted(core.APP_FILES))
        if os.name == "nt":
            links.assert_called_once_with(self.home, False)
            entry.assert_called_once_with(self.home)
        view = json.loads(self.ask("POST", "/api/open-installed", {})[1])
        self.assertTrue(view["closing"])
        self.assertEqual(self.l.after[-1], os.path.join(self.home, "launch.py"))


class Pairing(Isolated):
    """Other devices, managed from the launcher: through the app's own API while it runs, in its file while it doesn't."""

    def setUp(self):
        super().setUp()
        quiet = mock.patch.object(launcher, "log", lambda *a: None)
        quiet.start()
        self.addCleanup(quiet.stop)
        self.l = launcher.Launcher()
        self.addCleanup(self.l.http.server_close)

    def running_app(self):
        from simpilot import server, takes
        repo = os.path.join(self.tmp.name, "repo")
        os.makedirs(repo)
        app = server.App(repo, os.environ["SIM_PILOT_DATA"], fetch=lambda points: [0.0] * len(points), find=lambda: ["127.0.0.1"],
                         library=takes.Library(os.environ["SIM_PILOT_DATA"], None, ([], [])))
        app.lan.state["port"] = 0  # any free port for the test
        threading.Thread(target=app.http.serve_forever, daemon=True).start()
        self.addCleanup(app.close)
        self.l.app = mock.Mock(poll=lambda: None)  # as if the launcher had started it
        self.l.app_url = app.url
        return app

    def test_while_the_app_runs_the_launcher_turns_it_on_shows_a_code_and_removes_a_device(self):
        app = self.running_app()
        self.assertFalse(self.l.lan_view()["on"])
        self.l.lan({"on": True})
        view = self.l.lan_view()
        self.assertTrue(view["on"] and view["running"] and view["app"])
        self.assertRegex(view["code"]["digits"], r"^\d{6}$")
        self.assertEqual(view["addresses"], [f"http://127.0.0.1:{app.lan_port}/"])
        self.assertEqual(view["qr"][view["addresses"][0]]["size"], 25 + 8)  # a QR code to scan, for each address
        first = view["code"]["digits"]
        self.l.lan({"code": True})
        _, device = app.lan.pair(self.l.lan_view()["code"]["digits"], "Mozilla/5.0 (iPad)", "192.168.1.20")
        self.assertEqual([d["id"] for d in self.l.lan_view()["devices"]], [device["id"]])
        self.l.lan({"remove": device["id"]})
        self.assertEqual(self.l.lan_view()["devices"], [])
        self.l.lan({"on": False})
        self.assertIsNone(app.lan_http)

    def test_while_it_is_stopped_the_switch_and_the_devices_are_kept_for_its_next_start(self):
        from simpilot import lan
        saved = lan.Lan(os.environ["SIM_PILOT_DATA"])
        saved.state["devices"] = [{"id": "abc123", "hash": "0" * 64, "name": "iPad", "ip": "192.168.1.20", "at": 1, "seen": 1}]
        saved.save()
        view = self.l.lan_view()
        self.assertEqual((view["on"], view["app"], [d["name"] for d in view["devices"]]), (False, False, ["iPad"]))
        self.l.lan({"on": True})
        self.assertTrue(lan.Lan(os.environ["SIM_PILOT_DATA"]).state["on"])
        with self.assertRaisesRegex(core.Problem, "Start Sim Pilot"):
            self.l.lan({"code": True})
        self.l.lan({"remove": "abc123"})
        self.assertEqual(lan.Lan(os.environ["SIM_PILOT_DATA"]).state["devices"], [])

    def test_the_apps_refusal_is_told_in_its_own_words(self):
        self.running_app()
        with self.assertRaisesRegex(core.Problem, "Turn on other devices first"):
            self.l.lan({"code": True})


if __name__ == "__main__":
    unittest.main()
