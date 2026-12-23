"""Adds a camera move to Shot Director's take pack: a commit on a branch of its repository, and a pull request into `dev`.

It works in a worktree of its own, so the user's checkout, branch and unsaved work are never touched. Only a take that
passed its test in the simulator goes (tryout.py): that is checked here, not only on the page.
"""
import json
import os
import re
import shutil
import subprocess
import threading
import time

from . import store, takes
from .store import Refused

NAME = "cinematic-flight"
BRANCH = "feat/sim-pilot-takes"
FILE = f"packs/{NAME}/{NAME}.sdpack"


class Pack:
    def __init__(self, app, tools=None):
        self.app, self.lock, self.busy = app, threading.RLock(), None
        self.path = os.path.join(app.moves.data, "takes-packed.json")  # {take id: {"digest", "url", "error", "at"}}
        self.tools = tools or {}  # tests put stand-ins here: {"gh": [program, ...]}

    def load(self):
        got = {}
        try:
            with open(self.path, encoding="utf-8") as f:
                got = json.load(f)
        except (OSError, ValueError):
            pass
        return got if isinstance(got, dict) else {}

    def note(self, name, **what):
        with self.lock:
            rows = self.load()
            rows[name] = {"at": time.time(), "url": None, "error": None, **what}
            os.makedirs(os.path.dirname(self.path), exist_ok=True)
            store.write_file(self.path, json.dumps(rows, ensure_ascii=False).encode("utf-8"))

    def missing(self):
        """What this computer lacks to add a take, in words, or None."""
        if not self.app.moves.checkout:
            return "Adding to the pack needs Shot Director's repository, in a Shot-Director folder beside Sim Pilot's."
        lacks = [n for n, there in (("git", shutil.which("git")), ("the GitHub CLI (gh)", self.tools.get("gh") or shutil.which("gh")), ("Node.js", self.app.moves.node or shutil.which("node"))) if not there]
        return f"Adding to the pack needs {' and '.join(lacks)}." if lacks else None

    def view(self, run):
        rows = self.load()
        out = {k: rows[k] for k, t in self.app.takes(run).items() if k in rows and (rows[k]["error"] or rows[k]["digest"] == takes.digest(t["take"]))}
        return {"missing": self.missing(), "busy": self.busy, "packed": out}

    def there(self):
        """The takes already sent: {id: address of the pull request}."""
        return {k: r["url"] for k, r in self.load().items() if r["url"]}

    def start(self, run, name):
        t = self.app.takes(run).get(str(name or ""))
        if not t or t["source"] not in ("made", "run"):
            raise Refused(422, "Only a camera move made here can be added.")
        if not self.app.tryouts.passed(t["take"]):
            raise Refused(409, "Test this camera move in the simulator first, watch it, and say that it looks right.")
        why = self.missing()
        if why:
            raise Refused(503, why)
        with self.lock:
            if self.busy:
                raise Refused(409, "Another camera move is being added. Wait until it is done.")
            self.busy = str(name)
        threading.Thread(target=self.work, args=(str(name), t["take"]), daemon=True).start()

    def work(self, name, take):
        try:
            self.note(name, digest=takes.digest(take), url=self.add(take))
        except (Refused, OSError, ValueError, KeyError, subprocess.TimeoutExpired) as e:
            self.note(name, digest=takes.digest(take), error=str(e)[:600])
        finally:
            self.busy = None

    # The work ------------------------------------------------------------------------------------------------------
    def run(self, *args, cwd=None, text=None):
        args = [*self.tools.get(args[0], [args[0]]), *args[1:]]
        env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GH_PROMPT_DISABLED": "1"}
        r = subprocess.run(args, cwd=cwd or self.app.moves.checkout, input=text, stdin=None if text is not None else subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8",
                           errors="replace", env=env, timeout=120, creationflags=0x08000000 if os.name == "nt" else 0)
        if r.returncode:
            raise Refused(502, f"{os.path.basename(args[0])} {next((a for a in args[1:] if not a.startswith('-')), '')} failed: {(r.stderr or r.stdout).strip()[-400:]}")
        return r.stdout

    def released(self):
        """The take format the latest Shot Director release reads."""
        tags = [t for t in self.run("git", "tag", "--list", "v*", "--sort=-v:refname").split() if re.fullmatch(r"v\d+\.\d+\.\d+", t)]
        if not tags:
            return takes.VERSION
        m = re.search(r"\bFORMAT_VERSION = (\d+)", self.run("git", "show", f"{tags[0]}:packages/take-format/src/schema.ts"))
        if not m:
            raise Refused(502, f"The take format of Shot Director {tags[0]} could not be read.")
        return int(m.group(1))

    def add(self, take):
        """Returns the pull request's address."""
        self.run("git", "fetch", "origin", "+refs/heads/dev:refs/remotes/origin/dev")
        reads, need = self.released(), takes.oldest_version(take)
        if need > reads:
            raise Refused(422, f"It follows the landing gear, which the released Shot Director can't read yet (it reads format {reads}). Add it after the next release.")
        # A second take joins the pull request that is still open: two of them would conflict in the same file.
        waiting = json.loads(self.run("gh", "pr", "list", "--state", "open", "--base", "dev", "--limit", "100", "--json", "headRefName,url") or "[]")
        pr = next((p for p in waiting if p["headRefName"].startswith(BRANCH)), None)
        branch = pr["headRefName"] if pr else f"{BRANCH}-{time.strftime('%Y%m%d-%H%M%S')}"
        if pr:
            self.run("git", "fetch", "origin", f"+refs/heads/{branch}:refs/remotes/origin/{branch}")
        tree = os.path.join(self.app.moves.data, f"pack-{int(time.time() * 1000)}")
        self.run("git", "worktree", "add", "--detach", tree, f"origin/{branch if pr else 'dev'}")
        try:
            if self.write(tree, take):
                self.run("git", "add", "--", FILE, "packs/README.md", cwd=tree)
                self.run("git", "commit", "-F", "-", cwd=tree, text=f"feat(packs): {take['title']} take\n\nMade in Sim Pilot, played in the simulator and checked by eye before it was added.\n")
                self.run("git", "push", "origin", f"HEAD:refs/heads/{branch}", cwd=tree)
            elif not pr:
                raise Refused(409, "The pack already has this camera move.")
        finally:
            try:
                self.run("git", "worktree", "remove", "--force", tree)
            except (Refused, OSError, subprocess.TimeoutExpired):
                pass  # git forgets it at its next clean-up
        if pr:
            return pr["url"]
        test = self.app.tryouts.load()["tests"].get(takes.digest(take)) or {}
        body = (f"Adds camera moves made in Sim Pilot to the `{NAME}` pack, one commit each.\n\nEach one was played to its end in the simulator, recorded, and confirmed by eye before it was added."
                + (f" {take['title']} was tested on: {test['aircraft']}." if test.get("aircraft") else "")
                + "\n\nThe pack was checked with this repository's own take format code. Later camera moves from Sim Pilot join this pull request while it is open.")
        out = self.run("gh", "pr", "create", "--base", "dev", "--head", branch, "--title", "feat(packs): camera moves made in Sim Pilot", "--body", body)
        m = re.search(r"https://\S+/pull/\d+", out)
        if not m:
            raise Refused(502, "The branch was pushed, but the pull request's address did not come back. Look on GitHub.")
        return m.group(0)

    def write(self, tree, take):
        """The take into the pack, by the rules of Shot Director's scripts/packs.test.ts. False when it is already there."""
        path = os.path.join(tree, *FILE.split("/"))
        with open(path, encoding="utf-8") as f:
            pack = json.load(f)
        same = next((t for t in pack["takes"] if t["id"] == take["id"]), None)
        if same and takes.digest(same) == takes.digest(take):
            return False
        own = [e["take"] for e in self.app.moves.all().values() if e["source"] == takes.OWN]
        for t in [*own, *pack["takes"]]:
            if t["id"] == take["id"] or t["title"] == take["title"]:
                raise Refused(409, f"Shot Director already has another camera move called {t['title']}. Make a variant with another name.")
        version = max(pack["version"], takes.oldest_version(take))
        made = {k: take[k] for k in ("id", "title", "description") if k in take}
        made.update(author=pack["author"], license="CC0-1.0", **{k: take[k] for k in ("tags", "when", "fit", "holds", "shots") if k in take})
        pack["version"] = version
        pack["takes"] = [{**t, "version": version} for t in pack["takes"]] + [{"format": "shot-director/take", "version": version, **made}]
        wrong = [w for w in self.app.moves.job("check", given=json.dumps([pack])) if w]
        if wrong:
            raise Refused(422, f"Shot Director's own check refused it: {wrong[0]}")
        with open(path, "w", encoding="utf-8", newline="\n") as f:
            f.write(json.dumps(pack, ensure_ascii=False, indent=2) + "\n")
        readme = os.path.join(tree, "packs", "README.md")
        with open(readme, encoding="utf-8") as f:
            text = f.read()
        count = lambda m: m.group(1) + str(len(pack["takes"])).ljust(len(m.group(2))) + m.group(3)
        with open(readme, "w", encoding="utf-8", newline="\n") as f:
            f.write(re.sub(rf"(\| \[{NAME}\]\([^)]*\) *\| )(\d+ *)( \|)", count, text, count=1))
        return True
