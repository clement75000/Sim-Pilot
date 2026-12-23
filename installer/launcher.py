"""The Sim Pilot launcher: installs Sim Pilot, checks what it needs, starts it, keeps it up to date, and removes it.

    pythonw launch.py [--uninstall] [--start]

Its window is a page on this computer, shown in a window of its own by Microsoft Edge (or the default browser).
Run from the release zip, it installs Sim Pilot. Run from the installation, it starts it.
"""
import argparse
import collections
import functools
import http.server
import json
import os
import re
import secrets
import subprocess
import sys
import threading
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
import webbrowser

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.dont_write_bytecode = True
import core  # noqa: E402
import qr  # noqa: E402
import winapi  # noqa: E402

WEB = os.path.join(HERE, "web")
APP_WEB = os.path.join(core.TREE, "web")
APP_PORT = 4391
NO_WINDOW, NEW_CONSOLE, DETACHED = 0x08000000, 0x00000010, 0x00000008
TYPES = {".html": "text/html", ".mjs": "text/javascript", ".css": "text/css", ".svg": "image/svg+xml", ".woff2": "font/woff2", ".txt": "text/plain"}
CSP = ("default-src 'none'; script-src 'self'; style-src 'self'; font-src 'self'; connect-src 'self'; img-src 'self'; "
       "base-uri 'none'; form-action 'none'; frame-ancestors 'none'")


def log(*parts):
    print(time.strftime("%H:%M:%S"), *parts, file=sys.stderr, flush=True)


class Launcher:
    def __init__(self, root=None):
        self.root = root or core.install_root()
        self.mode = "installed" if core.running_installed(self.root) else "setup"
        bundle = os.path.dirname(core.TREE)
        self.bundle_python = os.path.join(bundle, "python") if os.path.isfile(os.path.join(bundle, "python", "python.exe")) else None
        self.token = secrets.token_urlsafe(24)
        self.lock = threading.RLock()
        self.app = None
        self.app_url = None
        self.app_lines = collections.deque(maxlen=200)
        self.app_error = None
        self.open_when_ready = False
        self.job = None
        self.offer = None
        self.offer_error = None
        self.found = None
        self.found_at = 0
        self.fixing = {}
        self.window = None
        self.seen = time.time()
        self.closing = False
        self.after = None  # what to start once this launcher has stopped: a new version, or the installed one
        self.done = threading.Event()
        self.http = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.http.daemon_threads = True
        self.http.launcher = self
        self.port = self.http.server_address[1]
        self.url = f"http://127.0.0.1:{self.port}/"

    # ---------- state ----------

    @property
    def state(self):
        return core.read_state(self.root)

    def prefs(self, **change):
        state = self.state
        if change:
            state.setdefault("prefs", {}).update(change)
            core.write_state(self.root, state)
        return {"autostart": True, "desktop": True, **state.get("prefs", {})}

    def checks(self, fresh=False):
        with self.lock:
            if fresh or not self.found or time.time() - self.found_at > 30:
                self.found, self.found_at = core.checks(), time.time()
            return self.found

    def view(self):
        self.seen = time.time()
        state = self.state
        app = self.app
        with self.lock:
            job = dict(self.job, lines=list(self.job["lines"])) if self.job else None
        return {
            "mode": self.mode, "version": core.VERSION, "root": self.root, "closing": self.closing,
            "installed": {"current": state.get("current"), "previous": state.get("previous"), "channel": state.get("channel", "stable"),
                          "about": {k: state.get("versions", {}).get(state.get(k)) or {} for k in ("current", "previous")}} if core.installed(self.root) else None,
            "can_install": bool(self.bundle_python), "prefs": self.prefs(), "checks": self.checks(), "ready": core.ready(self.checks()),
            "app": {"running": bool(app and app.poll() is None), "url": self.app_url, "lines": list(self.app_lines)[-40:], "error": self.app_error},
            "job": job, "offer": self.offer, "offer_error": self.offer_error, "fixing": sorted(k for k, p in self.fixing.items() if p.poll() is None),
            "data": core.data_folder(), "page": core.PAGE, "lan": self.lan_view() if self.mode == "installed" else None,
        }

    # ---------- jobs: one at a time, shown with their steps ----------

    def run_job(self, what, work):
        with self.lock:
            if self.job and self.job["state"] == "running":
                raise core.Problem("Wait until the current task has finished.")
            self.job = {"what": what, "state": "running", "lines": [], "error": None}

        def go():
            try:
                work(self.say)
                with self.lock:
                    self.job["state"] = "done"
            except core.Problem as e:
                with self.lock:
                    self.job.update(state="failed", error=str(e))
            except Exception as e:  # shown, and kept in the log
                log(traceback.format_exc())
                with self.lock:
                    self.job.update(state="failed", error=f"{type(e).__name__}: {e}")
            self.found_at = 0
        threading.Thread(target=go, daemon=True).start()

    def say(self, line):
        log(line)
        with self.lock:
            self.job["lines"].append(line)

    # ---------- the app ----------

    def python(self):
        return os.path.join(self.root, "python", "python.exe")

    def start_app(self, open_it=True):
        if self.mode != "installed":
            raise core.Problem("Install Sim Pilot first.")
        if self.app and self.app.poll() is None:
            if open_it and self.app_url:
                webbrowser.open(self.app_url)
            return
        repo = core.remembered_repo()
        if not repo or not os.path.isdir(repo):
            raise core.Problem("Choose the flights folder first.")
        tree = os.path.join(self.root, "versions", self.state["current"])
        env = {k: v for k, v in os.environ.items() if k not in ("PYTHONHOME", "PYTHONPATH")}
        path = core.fresh_path()
        if not core.real_python(path):  # the steps run `python`: then it is Sim Pilot's own
            path = os.path.dirname(self.python()) + os.pathsep + path
        env.update(PATH=path, PYTHONUNBUFFERED="1", PYTHONIOENCODING="utf-8")
        self.app_lines.clear()
        self.app_url, self.app_error, self.open_when_ready = None, None, open_it
        args = [self.python(), "-B", os.path.join(tree, "app.py"), "--repo", repo, "--port", str(APP_PORT), "--no-open"]
        log("start", args)
        try:
            self.app = subprocess.Popen(args, cwd=tree, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                        creationflags=NO_WINDOW if os.name == "nt" else 0)
        except OSError as e:
            raise core.Problem(f"Sim Pilot could not start: {e}") from None
        threading.Thread(target=self.read_app, args=(self.app,), daemon=True).start()

    def read_app(self, p):
        path = os.path.join(core.data_dir(), "app.log")
        with open(path, "a", encoding="utf-8") as out:
            for raw in p.stdout:
                line = raw.decode("utf-8", "replace").rstrip()
                out.write(line + "\n")
                out.flush()
                self.app_lines.append(line)
                m = re.match(r"Open:\s+(http\S+)", line)
                if m:
                    self.app_url = m.group(1)
                    if self.open_when_ready:
                        webbrowser.open(self.app_url)
        code = p.wait()
        if self.app is p and code and not getattr(p, "stopped", False):
            self.app_error = (list(self.app_lines)[-1:] or [f"Sim Pilot stopped ({code})."])[0]
        if self.app is p:
            self.app_url = None

    def stop_app(self):
        """Ends the app's server only. Claude Code's steps run apart from it, so a flight being flown carries on,
        and the app shows it again when it starts."""
        p = self.app
        if p and p.poll() is None:
            p.stopped = True
            p.terminate()
            try:
                p.wait(10)
            except subprocess.TimeoutExpired:
                pass
        self.app_url = None

    # ---------- other devices: pairing, managed here as on the computer's Settings ----------

    def running(self):
        return bool(self.app and self.app.poll() is None)

    def ask_app(self, method, body=None):
        """The app's own API for other devices, as the computer: with its key, from its own address."""
        u = urllib.parse.urlsplit(self.app_url or "")
        key = urllib.parse.parse_qs(u.query).get("key", [""])[0]
        if not key:
            raise core.Problem("Sim Pilot is still starting.")
        origin = f"http://{u.netloc}"
        req = urllib.request.Request(f"{origin}/api/lan", data=None if body is None else json.dumps(body).encode("utf-8"), method=method,
                                     headers={"Cookie": f"simpilot{u.port}={key}", "Origin": origin, "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=5) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            try:
                why = json.loads(e.read()).get("error")
            except ValueError:
                why = None
            finally:
                e.close()
            raise core.Problem(why or f"Sim Pilot answered {e.code}.") from None
        except OSError as e:
            raise core.Problem(f"Sim Pilot is not answering: {e}") from None

    def lan_view(self):
        if self.running():
            if not self.app_url:
                return {"on": None, "starting": True, "devices": []}
            try:
                view = self.ask_app("GET")
                view["qr"] = {a: qr_code(a) for a in view.get("addresses") or []}
                return {**view, "app": True}
            except core.Problem as e:
                return {"on": None, "error": str(e), "devices": []}
        return {**core.saved_lan_view(), "app": False}

    def lan(self, body):
        """Turns other devices on or off, shows a new pairing code, or removes a paired device."""
        if self.running():
            if "on" in body:
                self.ask_app("PUT", {"on": bool(body["on"])})
            if body.get("code"):
                self.ask_app("POST", {"code": True})
            if body.get("remove"):
                self.ask_app("POST", {"remove": str(body["remove"])})
            return
        if body.get("code"):
            raise core.Problem("Start Sim Pilot to show a pairing code: the code works while it runs.")
        core.change_lan(on=bool(body["on"]) if "on" in body else None, remove=str(body["remove"]) if body.get("remove") else None)

    # ---------- installing (from the release zip) ----------

    def install(self, desktop=True, autostart=True):
        if self.mode != "setup" or not self.bundle_python:
            raise core.Problem("Run Sim Pilot.cmd from the release zip to install it.")

        def work(say):
            root = self.root
            say(f"Installing Sim Pilot {core.VERSION} in {root}")
            if quit_running(root):
                say("Closed the Sim Pilot that was open.")
            say("Python 3 (Python Software Foundation)")
            core.install_python(root, self.bundle_python)
            say(f"Sim Pilot {core.VERSION}")
            core.add_version(root, core.VERSION, source_tree=core.TREE, channel=core.read_state(root).get("channel", "stable"))
            state = core.read_state(root)
            state.setdefault("prefs", {}).update(desktop=bool(desktop), autostart=bool(autostart))
            core.write_state(root, state)
            if os.name == "nt":
                say("Shortcuts and the entry in Settings, Apps")
                make_shortcuts(root, desktop)
                register(root)
            say("Done.")
        self.run_job("install", work)

    def open_installed(self):
        """Hands over to the installed launcher, then closes this one."""
        if not core.installed(self.root):
            raise core.Problem("Sim Pilot is not installed yet.")
        self.after = [os.path.join(self.root, "python", "pythonw.exe"), "-B", os.path.join(self.root, "launch.py")]
        self.close_soon()

    # ---------- updates ----------

    def check_update(self, channel):
        if channel not in core.CHANNELS:
            raise core.Problem("No such channel.")
        try:
            self.offer, self.offer_error = core.GitHub().latest(channel), None
        except core.Problem as e:
            self.offer, self.offer_error = None, str(e)
        return self.offer

    def update(self, channel):
        if self.mode != "installed":
            raise core.Problem("Install Sim Pilot first.")

        def work(say):
            say("Looking for the latest version")
            offer = core.GitHub().latest(channel)
            if offer["version"] == self.state.get("current"):
                say(f"{offer['version']} is installed already.")
                return
            was_running = bool(self.app and self.app.poll() is None)
            say(f"Downloading {offer['version']}")
            folder = core.tempfile.mkdtemp(prefix="sim-pilot-")
            try:
                archive = core.GitHub().download(offer, folder)
                if was_running:
                    say("Stopping Sim Pilot")
                    self.stop_app()
                say(f"Installing {offer['version']}")
                core.add_version(self.root, offer["version"], archive=archive, channel=channel, **core.about(offer))
            finally:
                core.remove_tree(folder)
            if os.name == "nt":
                register(self.root)
            say("Done. The launcher opens again with the new version.")
            self.restart(was_running)
        self.run_job("update", work)

    def go_back(self):
        if self.mode != "installed":
            raise core.Problem("Install Sim Pilot first.")

        def work(say):
            was_running = bool(self.app and self.app.poll() is None)
            if was_running:
                say("Stopping Sim Pilot")
                self.stop_app()
            state = core.go_back(self.root)
            say(f"Back to {state['current']}.")
            if os.name == "nt":
                register(self.root)
            self.restart(was_running)
        self.run_job("back", work)

    def restart(self, start):
        self.after = [os.path.join(self.root, "python", "pythonw.exe"), "-B", os.path.join(self.root, "launch.py")] + (["--start"] if start else [])
        self.close_soon(delay=2)

    # ---------- uninstalling ----------

    def uninstall(self, data=False):
        if self.mode != "installed":
            raise core.Problem("Only the installed Sim Pilot can remove itself.")

        def work(say):
            self.stop_app()
            say("Shortcuts and the entry in Settings, Apps")
            if os.name == "nt":
                for link in (winapi.start_menu(), winapi.desktop()):
                    try:
                        os.remove(link)
                    except OSError:
                        pass
                winapi.unregister()
            folders = [self.root] + ([core.data_folder()] if data else [])
            say("Sim Pilot's files are deleted once this window closes." + ("" if data else " Your settings and paired devices stay."))
            say(f"Your flights stay in {core.remembered_repo() or 'their folder'}.")
            self.after = folders  # deleted by cmd once nothing runs from them
            self.close_soon(delay=4)
        self.run_job("uninstall", work)

    # ---------- what the app needs ----------

    def fix(self, what):
        found = {c["id"]: c for c in self.checks(fresh=True)}
        if what not in found:
            raise core.Problem("Nothing to fix there.")
        kind = found[what]["fix"]
        if kind == "winget":
            if not core.shutil.which("winget", path=core.fresh_path()):
                webbrowser.open("https://aka.ms/getwinget")
                raise core.Problem("winget, Windows' own installer, is missing: get App Installer from the Microsoft Store, then try again.")
            command = f"winget install -e --id {core.WINGET[what]} --accept-package-agreements --accept-source-agreements || pause"
            self.fixing[what] = subprocess.Popen(["cmd.exe", "/d", "/c", command], creationflags=NEW_CONSOLE)
        elif kind == "signin":
            claude = found["claude"]["detail"]
            self.fixing[what] = subprocess.Popen(["cmd.exe", "/d", "/k", claude], cwd=core.remembered_repo() or os.path.expanduser("~"), creationflags=NEW_CONSOLE)
        elif kind == "plugin":
            self.run_job("skill", install_skill)
        else:
            raise core.Problem("This one has no fix here.")

    def set_repo(self, path=None, pick=False, default=False):
        if pick:
            path = winapi.pick_folder("Folder to keep the flights in", core.remembered_repo() or os.path.expanduser("~"))
            if not path:
                return None
        elif default:
            path = core.default_repo()
            os.makedirs(path, exist_ok=True)
        path = os.path.abspath(str(path or ""))
        if not os.path.isdir(path):
            raise core.Problem(f"There is no folder {path}.")
        core.remember_repo(path)
        self.found_at = 0
        if self.app and self.app.poll() is None:
            self.stop_app()
            self.start_app(open_it=False)
        return path

    # ---------- the window ----------

    def show(self):
        if self.window and self.window.poll() is None:
            return
        url = f"{self.url}?key={self.token}" + ("#uninstall" if getattr(self, "first_hash", None) == "uninstall" else "")
        browser = winapi.edge() if os.name == "nt" else None
        self.seen = time.time()
        if browser:
            profile = os.path.join(core.data_dir(), "window")
            self.window = subprocess.Popen([browser, f"--app={url}", f"--user-data-dir={profile}", "--no-first-run", "--no-default-browser-check",
                                            "--window-size=1040,820"], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        else:
            self.window = None
            webbrowser.open(url)

    def close_soon(self, delay=1.0):
        """The page sees `closing`, closes itself, and this launcher ends."""
        self.closing = True
        threading.Timer(delay, self.done.set).start()

    def watch(self):
        """Ends the launcher when its window is gone, unless the app runs: then it stays, and opening Sim Pilot again shows it."""
        while not self.done.wait(1):
            open_window = self.window and self.window.poll() is None
            quiet = time.time() - self.seen > (20 if self.window else 150)
            busy = (self.app and self.app.poll() is None) or (self.job and self.job["state"] == "running")
            if not open_window and quiet and not busy:
                self.done.set()

    def finish(self):
        if self.window and self.window.poll() is None:
            time.sleep(1.5)  # time for the page to close itself
            if self.window.poll() is None:
                self.window.terminate()
        if self.app and self.app.poll() is None:
            self.stop_app()
        self.http.shutdown()
        self.http.server_close()
        forget_instance(self)
        after = self.after
        if after and after[0].lower().endswith("pythonw.exe"):
            subprocess.Popen(after, cwd=self.root, creationflags=DETACHED if os.name == "nt" else 0, close_fds=True)
        elif after:
            delete_later(after)


@functools.lru_cache(maxsize=16)
def qr_code(address):
    """The address as a QR code to scan with the device's camera: an SVG path the page draws."""
    return qr.svg_path(qr.encode(address))


# ---------- helpers that need Windows ----------

def make_shortcuts(root, desktop):
    target, icon = os.path.join(root, "python", "pythonw.exe"), os.path.join(root, "sim-pilot.ico")
    args = f'-B "{os.path.join(root, "launch.py")}"'
    words = "Plan, fly and film flights in Microsoft Flight Simulator with Claude"
    winapi.shortcut(winapi.start_menu(), target, args, root, icon, words)
    if desktop:
        winapi.shortcut(winapi.desktop(), target, args, root, icon, words)
    else:
        try:
            os.remove(winapi.desktop())
        except OSError:
            pass


def register(root):
    state = core.read_state(root)
    pythonw = os.path.join(root, "python", "pythonw.exe")
    winapi.register(root, state.get("current", core.VERSION), core.size_kb(root),
                    f'"{pythonw}" -B "{os.path.join(root, "launch.py")}" --uninstall', os.path.join(root, "sim-pilot.ico"))


def install_skill(say):
    """The media plugin for this user, from the Claude-Skills marketplace: Claude Code installs it, the launcher copies nothing."""
    program = core.claude_program()
    runs = [("Adding the claude-skills marketplace", ["plugin", "marketplace", "add", "clement75000/Claude-Skills", "--scope", "user"], False),
            ("Installing the media plugin", ["plugin", "install", "media@claude-skills", "--scope", "user"], True)]
    for words, args, must in runs:
        say(words)
        try:
            r = subprocess.run([*program, *args], cwd=os.path.expanduser("~"), stdin=subprocess.DEVNULL, capture_output=True, timeout=300,
                               creationflags=NO_WINDOW if os.name == "nt" else 0)
        except (OSError, subprocess.TimeoutExpired) as e:
            raise core.Problem(f"Claude Code could not run: {e}") from None
        if r.returncode and must:
            raise core.Problem((r.stderr or r.stdout).decode("utf-8", "replace").strip()[-500:] or "Claude Code could not install it.")
    if not core.find_skill():
        raise core.Problem("Claude Code installed the plugin, but the skill is not where Sim Pilot looks for it.")
    say("The sim-pilot skill is installed.")


def delete_later(folders):
    """Deletes folders once this process has ended, which cmd can do while Python can't delete itself."""
    quoted = " & ".join(f'rmdir /s /q "{f}"' for f in folders)
    command = f'cmd.exe /d /c "ping -n 3 127.0.0.1 >nul & {quoted} & ping -n 4 127.0.0.1 >nul & {quoted}"'
    subprocess.Popen(command, cwd=os.environ.get("TEMP") or os.path.expanduser("~"), creationflags=NO_WINDOW | DETACHED, close_fds=True)


# ---------- one launcher at a time ----------

def instance_file():
    return os.path.join(core.data_dir(), "instance.json")


def other_instance():
    try:
        with open(instance_file(), encoding="utf-8") as f:
            i = json.load(f)
        return i if isinstance(i, dict) and i.get("port") and i.get("token") else None
    except (OSError, ValueError):
        return None


def tell(instance, what):
    """Asks the launcher that is open to do something. True if it answered."""
    req = urllib.request.Request(f"http://127.0.0.1:{instance['port']}/api/{what}", data=b"{}", method="POST",
                                 headers={"Content-Type": "application/json", "X-Launcher-Key": instance["token"]})
    try:
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status == 200
    except OSError:
        return False


def quit_running(root):
    """Closes an installed launcher that is open, and its app with it. True if there was one."""
    i = other_instance()
    if not i or not tell(i, "quit"):
        return False
    for _ in range(40):
        time.sleep(0.5)
        if not other_instance():
            break
    time.sleep(1)
    return True


def remember_instance(launcher):
    core.write_file(instance_file(), json.dumps({"port": launcher.port, "token": launcher.token, "pid": os.getpid()}).encode("utf-8"))


def forget_instance(launcher):
    i = other_instance()
    if i and i.get("token") == launcher.token:
        try:
            os.remove(instance_file())
        except OSError:
            pass


# ---------- the page's server ----------

class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "SimPilotLauncher"

    def log_message(self, *args):
        pass

    @property
    def launcher(self):
        return self.server.launcher

    def reply(self, status, body=b"", kind="application/json", **headers):
        if status >= 400:
            self.close_connection = True
        if not isinstance(body, bytes):
            body = json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", kind + ("; charset=utf-8" if kind.startswith(("text", "application/json")) else ""))
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Content-Security-Policy", CSP)
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cache-Control", "no-store")
        for k, v in headers.items():
            self.send_header(k.replace("_", "-"), v)
        self.end_headers()
        self.wfile.write(body)

    def allowed(self):
        cookie = self.headers.get("Cookie") or ""
        given = dict(p.strip().split("=", 1) for p in cookie.split(";") if "=" in p).get(f"launcher{self.launcher.port}", "")
        key = self.headers.get("X-Launcher-Key") or given
        return secrets.compare_digest(key.encode(), self.launcher.token.encode())

    def handle_any(self):
        l = self.launcher
        try:
            n = int(self.headers.get("Content-Length") or 0)
            if not 0 <= n <= 1 << 20:
                self.close_connection = True
                return self.reply(413, {"error": "Too big."})
            raw = self.rfile.read(n) if n else b""  # read first, so an answer that refuses leaves no bytes behind
            if self.headers.get("Host") != f"127.0.0.1:{l.port}":
                return self.reply(403, {"error": "Wrong address."})
            url = urllib.parse.urlsplit(self.path)
            query = dict(urllib.parse.parse_qsl(url.query))
            if self.command == "GET" and url.path == "/" and "key" in query:
                if not secrets.compare_digest(query["key"].encode(), l.token.encode()):
                    return self.reply(403, {"error": "This address is from an earlier start."})
                return self.reply(303, b"", "text/plain", Location="/", Set_Cookie=f"launcher{l.port}={l.token}; HttpOnly; SameSite=Strict; Path=/")
            if not self.allowed():
                return self.reply(401, {"error": "Open Sim Pilot from its shortcut."})
            if url.path.startswith("/api/"):
                if self.command == "POST" and self.headers.get("Content-Type", "").split(";")[0] != "application/json":
                    return self.reply(415, {"error": "JSON only."})
                body = json.loads(raw or b"{}")
                return self.reply(200, self.api(url.path[5:], body if isinstance(body, dict) else {}))
            if self.command == "GET":
                return self.page(url.path)
            self.reply(405, {"error": "Not here."})
        except core.Problem as e:
            self.reply(409, {"error": str(e)})
        except (ValueError, UnicodeDecodeError):
            self.reply(400, {"error": "The request can't be read."})
        except (ConnectionError, TimeoutError):
            self.close_connection = True
        except Exception as e:
            log(traceback.format_exc())
            self.reply(500, {"error": f"The launcher hit an error: {type(e).__name__}: {e}"})

    do_GET = do_POST = handle_any

    def api(self, name, body):
        l = self.launcher
        match (self.command, name):
            case ("GET", "state"):
                return l.view()
            case ("POST", "checks"):
                l.checks(fresh=True)
                return l.view()
            case ("POST", "install"):
                l.install(body.get("desktop", True), body.get("autostart", True))
            case ("POST", "open-installed"):
                l.open_installed()
            case ("POST", "start"):
                l.start_app(open_it=True)
            case ("POST", "stop"):
                l.stop_app()
            case ("POST", "open"):
                if l.app_url:
                    webbrowser.open(l.app_url)
            case ("POST", "repo"):
                return {"repo": l.set_repo(body.get("path"), bool(body.get("pick")), bool(body.get("default"))), **l.view()}
            case ("POST", "lan"):
                l.lan(body)
            case ("POST", "fix"):
                l.fix(str(body.get("id")))
            case ("POST", "prefs"):
                l.prefs(**{k: bool(v) for k, v in body.items() if k in ("autostart", "desktop")})
                if "desktop" in body and l.mode == "installed" and os.name == "nt":
                    make_shortcuts(l.root, bool(body["desktop"]))
            case ("POST", "check-update"):
                l.check_update(str(body.get("channel") or l.state.get("channel", "stable")))
            case ("POST", "update"):
                l.update(str(body.get("channel") or l.state.get("channel", "stable")))
            case ("POST", "back"):
                l.go_back()
            case ("POST", "uninstall"):
                l.uninstall(bool(body.get("data")))
            case ("POST", "folder"):
                where = {"data": core.data_folder(), "install": l.root, "repo": core.remembered_repo()}.get(body.get("which"))
                if where and os.path.isdir(where):
                    os.startfile(where) if os.name == "nt" else webbrowser.open(where)
            case ("POST", "show"):
                l.show()
            case ("POST", "quit"):
                l.close_soon()
            case _:
                raise core.Problem("No such request.")
        return l.view()

    def page(self, path):
        if path == "/":
            path = "/index.html"
        base, name = (APP_WEB, path[5:]) if path.startswith("/app/") else (WEB, path[1:])
        full = os.path.realpath(os.path.join(base, urllib.parse.unquote(name)))
        if not full.startswith(os.path.realpath(base) + os.sep) or not os.path.isfile(full):
            return self.reply(404, {"error": "Not found."})
        with open(full, "rb") as f:
            self.reply(200, f.read(), TYPES.get(os.path.splitext(full)[1], "application/octet-stream"))


def main(argv=None):
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("--uninstall", action="store_true", help="open the launcher on removing Sim Pilot")
    a.add_argument("--start", action="store_true", help="start Sim Pilot as soon as the launcher opens")
    a.add_argument("--no-window", action="store_true", help="print the address instead of opening a window")
    o = a.parse_args(argv)
    os.makedirs(core.data_dir(), exist_ok=True)
    if sys.stderr is None or sys.stdout is None:  # pythonw: no console, so a log
        sys.stdout = sys.stderr = open(os.path.join(core.data_dir(), "launcher.log"), "a", encoding="utf-8", buffering=1)
    launcher = Launcher()
    if launcher.mode == "installed":
        other = other_instance()
        if other and tell(other, "show"):
            return 0
        remember_instance(launcher)
    launcher.first_hash = "uninstall" if o.uninstall else None
    log(f"launcher {core.VERSION} ({launcher.mode}) at {launcher.url} from {core.TREE}")
    threading.Thread(target=launcher.http.serve_forever, daemon=True).start()
    if launcher.mode == "installed" and not o.uninstall:
        try:
            if (o.start or launcher.prefs()["autostart"]) and core.ready(launcher.checks(fresh=True)):
                launcher.start_app(open_it=True)
        except core.Problem as e:
            launcher.app_error = str(e)
        threading.Thread(target=launcher.check_update, args=(launcher.state.get("channel", "stable"),), daemon=True).start()
    if o.no_window:
        print(f"Open: {launcher.url}?key={launcher.token}", flush=True)
        launcher.window = None
    else:
        launcher.show()
    try:
        launcher.watch()
    except KeyboardInterrupt:
        pass
    launcher.finish()
    return 0


if __name__ == "__main__":
    sys.exit(main())
