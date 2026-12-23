"""What the Sim Pilot launcher does, apart from its window: where it installs, which versions it keeps, updates and checks.

Layout of an installation (%LOCALAPPDATA%\\Programs\\Sim Pilot):

    python\\              the official embeddable Python, signed by the Python Software Foundation
    versions\\<version>\\  the app, its launcher included: the current one and the previous one
    launch.py            starts the launcher of the current version
    install.json         which version is current, which was before, the channel and the shortcuts

The app's own data (settings, paired devices, caches) stays where the app keeps it, in data_folder().

The launcher imports nothing of the app but simpilot.skill and its version: the rest finds the skill as it is
imported, and the launcher must work before the skill is installed, to install it.
"""
import hashlib
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
TREE = os.path.dirname(HERE)  # the app this launcher belongs to
sys.path.insert(0, TREE)
from simpilot import __version__ as VERSION, skill  # noqa: E402  (nothing else: see above)

NAME = "Sim Pilot"
REPO = "clement75000/Sim-Pilot"
API = "https://api.github.com/repos/" + REPO
PAGE = "https://github.com/" + REPO
APP_ZIP = "sim-pilot-app-{version}.zip"
SUMS = "SHA256SUMS"
CHANNELS = ("stable", "development")
# What every app tree has: a download or a copy without them is not the app.
# The app's files: what app.py needs, the launcher and the licence. Not the tests, nor the start scripts for another Python.
APP_FILES = ("app.py", "LICENSE", "README.md", "SECURITY.md", "simpilot", "web", "installer")
NEEDED = ("app.py", "simpilot/server.py", "simpilot/__init__.py", "web/index.html", "installer/launcher.py", "installer/launch.py")
# Tools the steps use. winget installs each one in its own window, where Windows may ask for permission.
WINGET = {"claude": "Anthropic.ClaudeCode", "ffmpeg": "Gyan.FFmpeg", "node": "OpenJS.NodeJS.LTS", "gh": "GitHub.cli"}


class Problem(RuntimeError):
    """Something the user is told, in words."""


# ---------- the app's own files, as simpilot.store and simpilot.lan keep them ----------

def data_folder():
    """Where the app keeps its data: the same place as simpilot.store.data_folder."""
    return os.environ.get("SIM_PILOT_DATA") or os.path.join(
        os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), ".local", "share"), "sim-pilot")


def write_file(path, data):
    """Whole or not at all, as the app writes its files: a reader never sees half a file."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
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


def lan_file():
    return os.path.join(data_folder(), "lan.json")


def read_lan():
    try:
        with open(lan_file(), encoding="utf-8") as f:
            got = json.load(f)
        return got if isinstance(got, dict) else {}
    except (OSError, ValueError):
        return {}


def saved_lan_view():
    """Other devices as the app will find them at its next start: on or off, and the paired devices."""
    got = read_lan()
    devices = [{k: d.get(k) for k in ("id", "name", "ip", "at", "seen")} for d in got.get("devices", []) if isinstance(d, dict)]
    return {"on": bool(got.get("on")), "running": False, "port": None, "error": None, "addresses": [], "code": None, "devices": devices}


def change_lan(on=None, remove=None):
    """Only while the app is stopped: running, it keeps this in memory and writes it itself. Other keys stay."""
    got = read_lan()
    if on is not None:
        got["on"] = bool(on)
    if remove:
        got["devices"] = [] if remove == "all" else [d for d in got.get("devices", []) if not (isinstance(d, dict) and d.get("id") == remove)]
    write_file(lan_file(), json.dumps(got, indent=1).encode("utf-8"))


def claude_program():
    """How to run Claude Code, as simpilot.claude.program finds it: npm's batch file is skipped for what it runs."""
    found = skill.find_claude()
    if not found:
        raise Problem("Claude Code was not found on this computer. Install it first.")
    if found.lower().endswith((".cmd", ".bat", ".ps1")):
        package = os.path.join(os.path.dirname(found), "node_modules", "@anthropic-ai", "claude-code")
        for path, start in ((os.path.join(package, "bin", "claude.exe"), []), (os.path.join(package, "cli.js"), [shutil.which("node") or "node"])):
            if os.path.isfile(path):
                return [*start, path]
    return [found]


# ---------- places ----------

def install_root():
    given = os.environ.get("SIM_PILOT_HOME")
    if given:
        return os.path.abspath(given)
    base = os.environ.get("LOCALAPPDATA") or os.path.join(os.path.expanduser("~"), ".local", "share")
    return os.path.join(base, "Programs", NAME)


def data_dir():
    """The launcher's own files, beside the app's data."""
    return os.path.join(data_folder(), "launcher")


def same_path(a, b):
    return os.path.normcase(os.path.abspath(a)) == os.path.normcase(os.path.abspath(b))


def inside(path, folder):
    path, folder = os.path.normcase(os.path.abspath(path)), os.path.normcase(os.path.abspath(folder))
    return path == folder or path.startswith(folder.rstrip(os.sep) + os.sep)


def running_installed(root=None):
    """True when this launcher is one of the installation's versions, not the copy in the release zip."""
    return inside(TREE, os.path.join(root or install_root(), "versions"))


# ---------- the installation's state ----------

def read_state(root):
    try:
        with open(os.path.join(root, "install.json"), encoding="utf-8") as f:
            s = json.load(f)
        return s if isinstance(s, dict) else {}
    except (OSError, ValueError):
        return {}


def write_state(root, state):
    os.makedirs(root, exist_ok=True)
    write_file(os.path.join(root, "install.json"), json.dumps(state, indent=2).encode("utf-8"))


def installed(root):
    s = read_state(root)
    return bool(s.get("current")) and os.path.isfile(os.path.join(root, "versions", s["current"], "app.py"))


def tree_version(folder):
    """The version an app tree says it is, from simpilot/__init__.py."""
    try:
        with open(os.path.join(folder, "simpilot", "__init__.py"), encoding="utf-8") as f:
            m = re.search(r"""__version__\s*=\s*["']([^"']+)""", f.read())
        return m.group(1) if m else None
    except OSError:
        return None


def is_tree(folder):
    return all(os.path.isfile(os.path.join(folder, *n.split("/"))) for n in NEEDED)


# ---------- versions ----------

def parse_version(v):
    """(1, 2, 3) for "1.2.3" or "v1.2.3"; None for a development build."""
    m = re.fullmatch(r"v?(\d+)\.(\d+)\.(\d+)", str(v or "").strip())
    return tuple(int(n) for n in m.groups()) if m else None


def newer(candidate, current):
    """Is the stable version `candidate` newer than what is installed? A development build is older than any release."""
    a, b = parse_version(candidate), parse_version(current)
    return a is not None and (b is None or a > b)


def dev_name(sha):
    return "dev-" + sha[:7]


def commit_title(message):
    """What a commit on master changed: the pull request's title for a merge, which GitHub puts after its first line."""
    lines = [l.strip() for l in str(message or "").splitlines() if l.strip()]
    if len(lines) > 1 and lines[0].startswith("Merge pull request"):
        return lines[1][:200]
    return (lines[0] if lines else "")[:200]


# ---------- files ----------

def unblock(path):
    """Takes off the mark Windows puts on files from the internet, so the installed copy is a local file."""
    if os.name == "nt":
        try:
            os.remove(path + ":Zone.Identifier")
        except OSError:
            pass


def copy_tree(src, dst, skip=("__pycache__",)):
    os.makedirs(dst, exist_ok=True)
    for name in os.listdir(src):
        if name in skip or name.endswith(".pyc"):
            continue
        a, b = os.path.join(src, name), os.path.join(dst, name)
        if os.path.isdir(a):
            copy_tree(a, b, skip)
        else:
            shutil.copyfile(a, b)
            unblock(b)


def remove_tree(path):
    """Deletes a folder, read-only files too. Returns False if something in it is in use."""
    def again(func, p, _):
        os.chmod(p, stat.S_IWRITE)
        func(p)
    for _ in range(3):
        if not os.path.exists(path):
            return True
        try:
            shutil.rmtree(path, onexc=again) if sys.version_info >= (3, 12) else shutil.rmtree(path, onerror=again)
        except OSError:
            time.sleep(0.5)
    return not os.path.exists(path)


def unpack(archive, dest):
    """Extracts an app zip into `dest` (which must not exist), without its single top folder if it has one
    (GitHub's archives have one). Refuses anything that is not an app tree, or that would write outside `dest`."""
    work = dest + ".part"
    remove_tree(work)
    try:
        with zipfile.ZipFile(archive) as z:
            names = [n for n in z.namelist() if n and not n.endswith("/")]
            if not names:
                raise Problem("The download is empty.")
            tops = {n.split("/", 1)[0] for n in z.namelist()}
            strip = len(tops) == 1 and all("/" in n for n in names)
            for info in z.infolist():
                name = info.filename.replace("\\", "/")
                if strip:
                    name = name.split("/", 1)[1] if "/" in name else ""
                if not name or name.endswith("/"):
                    continue
                target = os.path.join(work, *name.split("/"))
                if not inside(target, work) or os.path.isabs(name) or ".." in name.split("/"):
                    raise Problem(f"The download has a file outside its folder: {info.filename}")
                os.makedirs(os.path.dirname(target), exist_ok=True)
                with z.open(info) as a, open(target, "wb") as b:
                    shutil.copyfileobj(a, b)
    except zipfile.BadZipFile:
        remove_tree(work)
        raise Problem("The download is not a zip file.") from None
    except BaseException:
        remove_tree(work)
        raise
    if not is_tree(work):
        remove_tree(work)
        raise Problem("The download is not Sim Pilot: files are missing from it.")
    remove_tree(dest)
    os.replace(work, dest)
    return dest


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def parse_sums(text):
    """{file name: sha256} from a SHA256SUMS file (`<hash>  <name>` or `<hash> *<name>`)."""
    out = {}
    for line in text.splitlines():
        m = re.fullmatch(r"([0-9a-fA-F]{64})\s+\*?(.+)", line.strip())
        if m:
            out[m.group(2).strip()] = m.group(1).lower()
    return out


# ---------- installing ----------

def python_version(folder):
    """"3.14.11" for an embeddable Python folder, from the file the build writes beside it."""
    try:
        with open(os.path.join(folder, "VERSION.txt"), encoding="utf-8") as f:
            return f.read().strip() or None
    except OSError:
        return None


def install_python(root, source):
    """Puts the bundled Python in place, unless the same one is there. Not while the app or launcher run from it."""
    target = os.path.join(root, "python")
    if same_path(source, target) or (python_version(target) and python_version(target) == python_version(source)):
        return False
    if os.path.isdir(target) and not remove_tree(target):
        raise Problem("Sim Pilot's Python is in use. Close Sim Pilot, then install again.")
    copy_tree(source, target)
    return True


def keep(root, state):
    """Deletes every version but the current and the previous."""
    wanted = {state.get("current"), state.get("previous")}
    folder = os.path.join(root, "versions")
    for name in os.listdir(folder) if os.path.isdir(folder) else []:
        if name not in wanted:
            remove_tree(os.path.join(folder, name))


def add_version(root, name, source_tree=None, archive=None, channel=None, **more):
    """Installs an app tree as version `name` and makes it the current one; the one before becomes the previous.
    Give a folder (the release zip's own app) or a downloaded zip."""
    state = read_state(root)
    target = os.path.join(root, "versions", name)
    if state.get("current") == name and os.path.isdir(target):
        return state  # already there
    os.makedirs(os.path.dirname(target), exist_ok=True)
    if archive:
        unpack(archive, target)
    else:
        if not is_tree(source_tree):
            raise Problem(f"{source_tree} is not Sim Pilot: files are missing from it.")
        work = target + ".part"
        remove_tree(work)
        os.makedirs(work)
        for part in APP_FILES:
            a, b = os.path.join(source_tree, part), os.path.join(work, part)
            if os.path.isdir(a):
                copy_tree(a, b)
            elif os.path.isfile(a):
                shutil.copyfile(a, b)
                unblock(b)
        remove_tree(target)
        os.replace(work, target)
    # The way in follows the version, and its icon too.
    for part in ("launch.py", "sim-pilot.ico"):
        src = os.path.join(target, "installer", part)
        if os.path.isfile(src):
            shutil.copyfile(src, os.path.join(root, part))
    if state.get("current") and state.get("current") != name:
        state["previous"] = state["current"]
    state.update(current=name, channel=channel or state.get("channel") or "stable")
    # What it is, for the window: a development build's commit, its title and date.
    state.setdefault("versions", {})[name] = {"installed": time.strftime("%Y-%m-%dT%H:%M:%S"), "channel": state["channel"], **more}
    for old in list(state["versions"]):
        if old not in (state.get("current"), state.get("previous")):
            del state["versions"][old]
    write_state(root, state)
    keep(root, state)
    return state


def go_back(root):
    """Makes the previous version the current one, and the current one the previous."""
    state = read_state(root)
    before = state.get("previous")
    if not before or not os.path.isdir(os.path.join(root, "versions", before)):
        raise Problem("There is no previous version to go back to.")
    state["previous"], state["current"] = state["current"], before
    write_state(root, state)
    return state


def size_kb(folder):
    total = 0
    for base, _, files in os.walk(folder):
        for f in files:
            try:
                total += os.path.getsize(os.path.join(base, f))
            except OSError:
                pass
    return total // 1024


# ---------- updates ----------

def fetch(url, accept="application/vnd.github+json", timeout=20):
    req = urllib.request.Request(url, headers={"Accept": accept, "User-Agent": "sim-pilot-launcher"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def gh_program():
    return shutil.which("gh")


def gh(*args, timeout=120):
    """Runs the GitHub CLI, signed in as the user: how a private repository is read. Returns stdout as bytes."""
    program = gh_program()
    if not program:
        raise Problem("NO_GH")
    r = subprocess.run([program, *args], capture_output=True, stdin=subprocess.DEVNULL, timeout=timeout,
                       creationflags=0x08000000 if os.name == "nt" else 0)
    if r.returncode:
        raise Problem((r.stderr or r.stdout).decode("utf-8", "replace").strip()[-400:] or "gh failed.")
    return r.stdout


class GitHub:
    """Reads the repository anonymously while it is public, and through `gh` when it is not."""

    def __init__(self, fetch=fetch, gh=gh):
        self.fetch, self.gh = fetch, gh

    def get(self, path, accept="application/vnd.github+json"):
        try:
            return self.fetch(API + path, accept)
        except urllib.error.HTTPError as e:
            e.close()
            if e.code not in (401, 403, 404):  # GitHub answers 404 for a private repository
                raise Problem(f"GitHub answered {e.code}.") from None
        except (urllib.error.URLError, OSError, TimeoutError) as e:
            raise Problem(f"GitHub can't be reached: {getattr(e, 'reason', e)}") from None
        try:
            return self.gh("api", "-H", f"Accept: {accept}", f"repos/{REPO}{path}")
        except Problem as e:
            if str(e) == "NO_GH":
                raise Problem("The repository is private: install the GitHub CLI (gh) and sign in with `gh auth login` "
                              "to get updates, or download the new zip from the release page.") from None
            raise

    def json(self, path):
        try:
            return json.loads(self.get(path))
        except ValueError:
            raise Problem("GitHub's answer can't be read.") from None

    def latest(self, channel):
        """What the channel offers now: {"version", "notes", "page", ...}."""
        if channel == "development":
            c = self.json("/commits/master")
            sha = c["sha"]
            title = commit_title(c.get("commit", {}).get("message"))
            return {"version": dev_name(sha), "sha": sha, "channel": channel, "page": f"{PAGE}/commit/{sha}", "title": title, "notes": title,
                    "date": c.get("commit", {}).get("committer", {}).get("date")}
        try:
            r = self.json("/releases/latest")
        except Problem as e:
            if "404" in str(e) or "Not Found" in str(e):
                raise Problem("No release has been published yet.") from None
            raise
        version = str(r.get("tag_name", "")).lstrip("v")
        if not parse_version(version):
            raise Problem(f"The latest release, {r.get('tag_name')}, has no version number.")
        assets = {a["name"]: a for a in r.get("assets", [])}
        app = APP_ZIP.format(version=version)
        if app not in assets or SUMS not in assets:
            raise Problem(f"The release {r.get('tag_name')} has no {app} with its {SUMS}.")
        return {"version": version, "channel": channel, "tag": r["tag_name"], "page": r.get("html_url") or f"{PAGE}/releases",
                "notes": (r.get("body") or "")[:2000], "date": r.get("published_at"),
                "asset": assets[app]["id"], "sums": assets[SUMS]["id"], "file": app}

    def download(self, offer, folder):
        """Downloads what `latest` offered into `folder`, checks it, and returns the zip's path."""
        path = os.path.join(folder, "download.zip")
        if offer["channel"] == "development":
            data = self.get(f"/zipball/{offer['sha']}", "application/vnd.github+json")
        else:
            sums = parse_sums(self.get(f"/releases/assets/{offer['sums']}", "application/octet-stream").decode("utf-8", "replace"))
            data = self.get(f"/releases/assets/{offer['asset']}", "application/octet-stream")
            want = sums.get(offer["file"])
            if not want:
                raise Problem(f"{SUMS} has no line for {offer['file']}.")
            if hashlib.sha256(data).hexdigest() != want:
                raise Problem("The download is damaged: its checksum is not the one in the release. Try again.")
        with open(path, "wb") as f:
            f.write(data)
        return path


def about(offer):
    """What is kept of an offer once it is installed."""
    return {k: offer[k] for k in ("sha", "title", "date") if offer.get(k)}


def update(root, offer, github=None):
    """Downloads and installs what `latest` offered, as the current version."""
    folder = tempfile.mkdtemp(prefix="sim-pilot-")
    try:
        archive = (github or GitHub()).download(offer, folder)
        return add_version(root, offer["version"], archive=archive, channel=offer["channel"], **about(offer))
    finally:
        remove_tree(folder)


# ---------- what the app needs ----------

def fresh_path():
    """PATH as Windows has it now, so a tool installed after this launcher started is found."""
    if os.name != "nt":
        return os.environ.get("PATH", "")
    import winreg
    parts = []
    for hive, key in ((winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"), (winreg.HKEY_CURRENT_USER, "Environment")):
        try:
            with winreg.OpenKey(hive, key) as k:
                parts.append(winreg.ExpandEnvironmentStrings(winreg.QueryValueEx(k, "Path")[0]))
        except OSError:
            pass
    seen, out = set(), []
    for p in ";".join(parts + [os.environ.get("PATH", "")]).split(";"):
        if p and os.path.normcase(p) not in seen:
            seen.add(os.path.normcase(p))
            out.append(p)
    return ";".join(out)


def real_python(path):
    """A Python 3.10 or later on PATH that really runs (Windows has a "python" that only opens the Store)."""
    for name in ("python", "python3"):
        found = shutil.which(name, path=path)
        if not found or "WindowsApps" in found:
            continue
        try:
            r = subprocess.run([found, "-c", "import sys; sys.exit(sys.version_info < (3, 10))"], capture_output=True, timeout=15,
                               stdin=subprocess.DEVNULL, creationflags=0x08000000 if os.name == "nt" else 0)
        except (OSError, subprocess.TimeoutExpired):
            continue
        if r.returncode == 0:
            return found
    return None


def flight_simulator():
    """Which Microsoft Flight Simulator is installed, from the settings file each edition writes."""
    appdata, local = os.environ.get("APPDATA", ""), os.environ.get("LOCALAPPDATA", "")
    for name, path in (("Microsoft Flight Simulator 2024", os.path.join(appdata, "Microsoft Flight Simulator 2024", "UserCfg.opt")),
                       ("Microsoft Flight Simulator 2024", os.path.join(local, "Packages", "Microsoft.Limitless_8wekyb3d8bbwe", "LocalCache", "UserCfg.opt")),
                       ("Microsoft Flight Simulator 2020", os.path.join(appdata, "Microsoft Flight Simulator", "UserCfg.opt")),
                       ("Microsoft Flight Simulator 2020", os.path.join(local, "Packages", "Microsoft.FlightSimulator_8wekyb3d8bbwe", "LocalCache", "UserCfg.opt"))):
        if appdata and os.path.isfile(path):
            return name
    return None


def remembered_repo():
    try:
        with open(os.path.join(data_folder(), "settings.json"), encoding="utf-8") as f:
            repo = json.load(f).get("repo")
        return repo if isinstance(repo, str) else None
    except (OSError, ValueError, AttributeError):
        return None


def remember_repo(repo):
    """The app's own memory of the repository, as app.py keeps it."""
    path = os.path.join(data_folder(), "settings.json")
    try:
        with open(path, encoding="utf-8") as f:
            settings = json.load(f)
        settings = settings if isinstance(settings, dict) else {}
    except (OSError, ValueError):
        settings = {}
    settings["repo"] = os.path.abspath(repo)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    write_file(path, json.dumps(settings).encode("utf-8"))


def default_repo():
    return os.path.join(os.path.expanduser("~"), "Documents", "Sim Pilot flights")


def find_skill():
    try:
        skill._chosen = None
        return skill.find()
    except skill.NoSkill:
        return None


def checks(path=None, which=shutil.which, python=real_python, find_claude=None, find_skill=find_skill, msfs=flight_simulator, repo=remembered_repo):
    """What Sim Pilot needs, each with its state: ok, missing (needed to start), or optional."""
    path = path if path is not None else fresh_path()
    find = lambda n: which(n, path=path)
    claude = find_claude() if find_claude else (find("claude") or skill.from_editor())
    folder = repo()
    sk = find_skill()
    py = python(path)
    sim = msfs()
    out = [
        {"id": "claude", "name": "Claude Code", "need": True, "ok": bool(claude),
         "detail": claude or "Does the work behind the steps and the ideas, with your own Claude account.",
         "fix": "winget" if not claude else "signin", "fix_label": "Install" if not claude else "Sign in"},
        {"id": "skill", "name": "The sim-pilot skill", "need": True, "ok": bool(sk),
         "detail": sk or "In the media plugin of clement75000/Claude-Skills. Installed through Claude Code.",
         "fix": None if sk else ("plugin" if claude else None), "fix_label": "Install"},
        {"id": "repo", "name": "Flights folder", "need": True, "ok": bool(folder and os.path.isdir(folder)),
         "detail": folder if folder and os.path.isdir(folder) else "Where the flights are kept, in out/media. Claude Code works there.",
         "fix": "repo", "fix_label": "Change" if folder and os.path.isdir(folder) else "Choose"},
        {"id": "python", "name": "Python for the steps", "need": False, "ok": True,
         "detail": py or "Sim Pilot's own Python. The steps use it, since no other Python was found.", "fix": None},
        {"id": "ffmpeg", "name": "ffmpeg", "need": False, "ok": bool(find("ffmpeg")),
         "detail": find("ffmpeg") or "Needed to review, cut and finish the videos.", "fix": None if find("ffmpeg") else "winget", "fix_label": "Install"},
        {"id": "node", "name": "Node.js", "need": False, "ok": bool(find("node")),
         "detail": find("node") or "Some steps of the studio skill use it.", "fix": None if find("node") else "winget", "fix_label": "Install"},
        {"id": "msfs", "name": "Microsoft Flight Simulator", "need": False, "ok": bool(sim),
         "detail": sim or "Needed to fly and film. Planning works without it.", "fix": None},
        {"id": "gh", "name": "GitHub CLI", "need": False, "ok": bool(find("gh")),
         "detail": find("gh") or "Gets updates while the repository is private (sign in with gh auth login).",
         "fix": None if find("gh") else "winget", "fix_label": "Install"},
    ]
    return out


def ready(found):
    return all(c["ok"] for c in found if c["need"])
