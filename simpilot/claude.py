"""Runs the skill through Claude Code, so nobody has to use the chat: each button in the app is one
request, and Claude's answer comes back as text, progress and at most one question with buttons.

Claude Code runs as its own process and writes to a file, so it goes on when the app is closed and
is found again afterwards. One request at a time: there is one simulator.
"""
import hashlib
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time

from . import skill, store
from .store import Refused

# What a request may do without asking. Anything else is refused, and shown with a button to allow it.
ALLOWED = ["Bash(python *)", "Bash(python3 *)", "Bash(py *)", "Bash(node *)", "Bash(ffmpeg *)", "Bash(ffprobe *)", "Bash(ls *)",
           "Bash(mkdir *)", "Bash(cp *)", "Bash(cat *)", "Skill", "Read", "Glob", "Grep", "Edit", "Write", "WebSearch"]
STEPS = {
    "invent": "Do step 1 and 2 of a run: invent a new scenario and make `scenario.py check` pass as far as it can here. {idea} "
              "Write its `sounds` too: the music and effects to find in the YouTube Audio Library. The app lists them in its Sounds tab, so "
              "only say how many there are. "
              "Don't load, fly or film anything yet.",
    "film": "The user approved the scenario as it is in the file. Do steps 3 to 6 of a run: back up the user's flight, set the scene, "
            "film and fly. Keep the scenario; if it can't be flown as it is, say why instead of rewriting the story.",
    "review": "Do step 7 of a run: review what was filmed, with contact sheets, and film the bad phases again, 3 tries at most.",
    "cut": "First settle the sounds, step 7b of a run: match what is in `in/media` to the scenario's `sounds`. If one is still missing, or its "
           "licence is not said, end your turn and ask: the user adds it in the Sounds tab, or does without it. Then do step 8 of a run with the "
           "studio skill: the 16:9 video, at least two Shorts, thumbnails and copy. In publish/, `source.app` of each video's "
           "`.json` is `sim-pilot`. The music and the effects are mixed in later.",
    "music": "Do step 9 of a run with the music skill. The music in the scenario's `sounds` that the user downloaded is their pick: fit it to every "
             "cut, make no samples, and mix the effects in. Ask first about any sound still missing. Only when the music is skipped or was never "
             "asked for: if no sample was approved yet, make the samples, name their files, and ask which one the user picks. Never pick for "
             "them. The effects are mixed in all the same. Then copy each new final into publish/ and bring its `.json` up to date "
             "as the studio skill's publish check asks. Keep the title and the picture it has: the user may have chosen them.",
    "finish": "Do steps 10 and 11 of a run: remember the scenario, restore the user's flight, write the lessons, and the take pack.",
}
# A cost limit ends Claude Code at once. That is never done while an aircraft may be flying.
CAPPED = {"invent", "cut", "music"}
RULES = """

---
The user is not in a chat: they use the Sim Pilot app, which sent this. It shows your last message, and buttons.
- This run's folder is `{folder}`; its scenario is `{folder}/scenario.json`. Keep it there, in valid JSON, with its `project` and `pilot`
  keys. The app shows and edits this file live: read it again before you change it, and keep what you don't mean to change.
- Put every file the user should see or hear in this folder; the app plays it from there.
- Your turn's background commands end with your turn. Never end it while the pilot or a recording runs: wait for them.
- If a command is refused, don't work around it: end your turn and say what it was for. The user can allow it in the app.
- Write for someone who sees no commands and no code: plain, short sentences.
- End your last message with this block and nothing after it. Leave `question` empty when you need nothing. At most 5 options, each of a
  few words; `files` are paths inside the run's folder that belong to the answer or the question; `done` says if the whole request is done.
  `steps` names the app's steps this request finished, if any: invent, film, review, cut, music, finish.
- Show things as cards rather than describing them: one card per shot reviewed, per music sample, per thumbnail, per video. `file` is the
  picture, sound or video of the card (a contact sheet for a shot), `mark` is "good", "bad" or "". `pick` is "one" when the user should
  choose a card, "many" when they may choose several (after a review: which shots to film again, the bad ones marked), otherwise "".
```sim-pilot
{{"question": "", "options": [], "cards": [{{"title": "", "text": "", "file": "", "mark": ""}}], "pick": "", "files": [], "done": true, "steps": []}}
```"""
MODELS = ["", "fable", "opus", "sonnet", "haiku"]  # "" is what Claude Code uses by itself
TOKENS = {"in": "inputTokens", "out": "outputTokens", "read": "cacheReadInputTokens", "write": "cacheCreationInputTokens"}
BLOCK = re.compile(r"```sim-pilot\s*\n(.*?)```", re.S)


def split_answer(text):
    """Claude's last message → (what to show, its block). Without a usable block, the text alone."""
    found = list(BLOCK.finditer(text or ""))
    say, block = BLOCK.sub("", text or "").strip(), {}
    if found:
        try:
            block = json.loads(found[-1].group(1))
        except ValueError:
            block = {}
    block = block if isinstance(block, dict) else {}
    words = lambda k: [str(x)[:200] for x in block.get(k) or [] if isinstance(x, (str, int, float))] if isinstance(block.get(k), list) else []
    cards = [{k: str(c.get(k) or "")[:2000] for k in ("title", "text", "file", "mark")} for c in block.get("cards") or []
             if isinstance(c, dict) and (c.get("title") or c.get("file"))][:60] if isinstance(block.get("cards"), list) else []
    pick = block.get("pick") if block.get("pick") in ("one", "many") and cards else ""
    return say, {"cards": cards, "pick": pick, "question": str(block.get("question") or ""), "options": words("options")[:5], "files": words("files")[:30],
                 "done": block.get("done") is True, "finished": [s for s in STEPS if s in words("steps")]}


def done_steps(turns):
    """The steps a run has done. The user's own words and answers (`ask`) carry on the step whose button came before them,
    so an answer that ends it (a picked sample, then "perfect") finishes that step; a request may also name the steps it finished."""
    done, step = set(), None
    for t in turns:
        step = t["step"] if t["step"] != "ask" else step
        if t["done"]:
            done.update({t["step"], step} - {None})
        done.update(t.get("finished") or [])
    return sorted(done)


def rule_for(denial):
    """The narrowest useful permission for a refused call, and the call in words."""
    tool, given = str(denial.get("tool_name") or "?"), denial.get("tool_input") or {}
    command = given.get("command") if isinstance(given, dict) else None
    if command:
        first = re.match(r"\s*([\w./\\:-]+)", command)
        return {"rule": f"{tool}({first.group(1)} *)" if first else None, "what": command[:2000]}
    detail = next((str(given[k]) for k in ("file_path", "url", "query", "path") if isinstance(given, dict) and given.get(k)), "")
    return {"rule": tool if re.fullmatch(r"\w+", tool) else None, "what": f"{tool} {detail}".strip()}


def activity(block):
    """A tool call in a few plain words."""
    name, i = block.get("name", ""), block.get("input") or {}
    base = lambda k: os.path.basename(str(i.get(k, "")).replace("\\", "/"))
    if name in ("Bash", "PowerShell"):
        return str(i.get("description") or i.get("command") or "Runs a command")[:160]
    return {"Read": f"Reads {base('file_path')}", "Edit": f"Edits {base('file_path')}", "Write": f"Writes {base('file_path')}",
            "WebSearch": f"Searches the web for {i.get('query', '')}", "WebFetch": "Reads a web page", "Glob": "Looks for files", "Grep": "Searches in files",
            "Skill": f"Uses the {str(i.get('skill', '')).split(':')[-1]} skill", "Task": "Gives part of the work to a helper",
            "Agent": "Gives part of the work to a helper"}.get(name)


def program(command=None):
    """How to start Claude Code. npm's launcher on Windows is a batch file, which would mangle quotes: the program behind it is used."""
    if command:
        return list(command)
    found = skill.find_claude()
    if not found:
        raise Refused(503, "Claude Code was not found on this computer. Install it, or its VS Code extension, sign in, then try again.")
    if found.lower().endswith((".cmd", ".bat", ".ps1")):
        package = os.path.join(os.path.dirname(found), "node_modules", "@anthropic-ai", "claude-code")
        for path, start in ((os.path.join(package, "bin", "claude.exe"), []), (os.path.join(package, "cli.js"), [shutil.which("node") or "node"])):
            if os.path.isfile(path):
                return [*start, path]
    return [found]


def start(args, text, log, cwd, more=None):
    """Starts Claude Code apart from the app, with its answer going to a file. Returns its process id."""
    env = {k: v for k, v in os.environ.items() if k not in ("CLAUDECODE", "CLAUDE_CODE_ENTRYPOINT")}
    env.update(more or {})
    apart = {"creationflags": 0x08000200} if os.name == "nt" else {"start_new_session": True}  # no window, own group
    with open(log, "wb") as out, open(log + ".err", "wb") as err:
        try:
            p = subprocess.Popen(args, cwd=cwd, stdin=subprocess.PIPE, stdout=out, stderr=err, env=env, **apart)
        except OSError as e:
            raise Refused(503, f"Claude Code could not start: {e}") from None
    try:
        p.stdin.write(text.encode("utf-8"))
        p.stdin.close()
    except OSError:
        pass  # it ended at once; its last words say why
    p.returncode = 0  # `alive` watches it, not Popen
    return p.pid


def last_words(log):
    try:
        with open(log + ".err", encoding="utf-8", errors="replace") as f:
            lines = [x.strip() for x in f if x.strip()]
    except OSError:
        lines = []
    return "Claude Code ended without an answer" + (f": {lines[-1][:400]}" if lines else ". Send the request again to go on.")


_logs = {}


def read_log(path):
    """What a request has done so far: progress, result, session, and what it used."""
    empty = {"steps": [], "result": None, "session": None, "live": dict.fromkeys(TOKENS, 0), "limits": {}}
    try:
        size = os.path.getsize(path)
        if _logs.get(path, (None,))[0] == size:
            return _logs[path][1]
        with open(path, encoding="utf-8", errors="replace") as f:
            lines = f.read().splitlines()
    except OSError:
        return empty
    out, used = empty, {}
    for line in lines:
        try:
            e = json.loads(line)
        except ValueError:
            continue  # half written, or a warning
        if not isinstance(e, dict):
            continue
        message = e.get("message") if isinstance(e.get("message"), dict) else {}
        if e.get("type") == "assistant" and isinstance(message.get("usage"), dict):
            used[message.get("id") or len(used)] = message["usage"]  # one message comes in several events
        if e.get("parent_tool_use_id"):
            continue
        out["session"] = e.get("session_id") or out["session"]
        if e.get("type") == "assistant":
            content = message.get("content")
            for b in content if isinstance(content, list) else []:
                text = split_answer(b.get("text"))[0] if b.get("type") == "text" else activity(b) if b.get("type") == "tool_use" else None
                if text:
                    out["steps"].append({"kind": "says" if b["type"] == "text" else "does", "text": text[:4000]})
        elif e.get("type") == "rate_limit_event" and isinstance(e.get("rate_limit_info"), dict):
            info = e["rate_limit_info"]
            out["limits"][str(info.get("rateLimitType") or "limit")] = info
        elif e.get("type") == "result":
            out["result"] = e
    for u in used.values():
        for k, name in (("in", "input_tokens"), ("out", "output_tokens"), ("read", "cache_read_input_tokens"), ("write", "cache_creation_input_tokens")):
            out["live"][k] += u.get(name) or 0
    _logs[path] = (size, out)
    return out


def usage(log, before=None):
    """What one request used → (usage, running totals). A continued session reports the total of all its requests so far,
    so the totals `before` this request are taken off."""
    r = log["result"]
    if not r or not isinstance(r.get("modelUsage"), dict) or not r["modelUsage"]:
        return {"tokens": log["live"], "cost": None, "models": {}, "final": False}, before
    now = {m: {**{k: v.get(n) or 0 for k, n in TOKENS.items()}, "cost": v.get("costUSD") or 0} for m, v in r["modelUsage"].items()}
    old = before or {}
    if any(old[m][k] > now.get(m, {}).get(k, 0) for m in old for k in ("out", "cost")):
        old = {}  # the count started again
    each = {m: {k: v - old.get(m, {}).get(k, 0) for k, v in row.items()} for m, row in now.items()}
    each = {m: v for m, v in each.items() if any(v.values())}
    return {"tokens": {k: sum(v[k] for v in each.values()) for k in TOKENS}, "cost": sum(v["cost"] for v in each.values()),
            "models": each, "final": True}, now


def alive(pid):
    if os.name != "nt":
        try:
            if os.waitpid(pid, os.WNOHANG)[0] == pid:
                return False
        except ChildProcessError:
            pass  # started by an earlier run of the app
        try:
            os.kill(pid, 0)
            return True
        except OSError:
            return False
    import ctypes
    k, code = ctypes.windll.kernel32, ctypes.c_ulong()
    k.OpenProcess.restype = ctypes.c_void_p
    h = k.OpenProcess(0x1000, False, pid)
    if not h:
        return False
    k.GetExitCodeProcess(ctypes.c_void_p(h), ctypes.byref(code))
    k.CloseHandle(ctypes.c_void_p(h))
    return code.value == 259


def kill_tree(pid):
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True)
        return
    for sig, wait in ((signal.SIGTERM, 5), (signal.SIGKILL, 1)):
        try:
            os.killpg(pid, sig)
        except OSError:
            return
        end = time.time() + wait
        while alive(pid) and time.time() < end:
            time.sleep(0.1)


class Claude:
    def __init__(self, runs, folder, command=None, checkout=None):
        self.runs, self.checkout = runs, checkout  # Shot Director's folder, for the skill's presets.mjs
        self.data = folder
        self.command = command or ([os.environ["SIM_PILOT_CLAUDE"]] if os.environ.get("SIM_PILOT_CLAUDE") else None)
        self.lock = threading.RLock()

    @property
    def folder(self):
        """Where the conversations are kept: apart for each flights folder."""
        name = hashlib.sha256(os.path.normcase(self.runs.repo).encode()).hexdigest()[:12]
        return os.path.join(self.data, "work", name)

    # A run's work: {"session", "allowed", "turns": [{"step", "say", "log", "pid", "at", "stopped"}]} ------------
    def path(self, run):
        self.runs.folder(run)
        return os.path.join(self.folder, run + ".json")

    def load(self, run):
        try:
            with open(self.path(run), encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return {"session": None, "allowed": [], "turns": []}

    def keep(self, run, work):
        os.makedirs(self.folder, exist_ok=True)
        store.write_file(self.path(run), json.dumps(work, ensure_ascii=False).encode("utf-8"))

    def read_log(self, turn):
        return read_log(os.path.join(self.folder, turn["log"]))

    def kept(self, run):
        """The files the app keeps of a run's conversation, outside the repository."""
        self.runs.folder(run)
        try:
            names = [n for n in os.listdir(self.folder) if n == run + ".json" or re.fullmatch(re.escape(run) + r"\.\d{3}\.jsonl(\.err)?", n)]
        except OSError:
            names = []
        return [os.path.join(self.folder, n) for n in names]

    def forget(self, run):
        """The conversation and what it cost: the next request starts a new one. Returns (files, bytes, paths that stayed)."""
        with self.lock:
            if self.running() == run:
                raise Refused(409, "Claude is working on this flight. Stop it first.")
            files = size = 0
            stayed = []
            for path in self.kept(run):
                n = os.path.getsize(path) if os.path.isfile(path) else 0
                _logs.pop(path, None)
                if store.remove_file(path):
                    files, size = files + 1, size + n
                else:
                    stayed.append(os.path.basename(path))
            return files, size, stayed

    # Choices for every request: which model, and the most one may cost ------------------------------------
    def prefs(self, new=None):
        path, out = os.path.join(self.data, "claude.json"), {"model": "", "quick": "sonnet", "cap": None, "quick_cap": 0.5}
        try:
            with open(path, encoding="utf-8") as f:
                out.update({k: v for k, v in json.load(f).items() if k in out})
        except (OSError, ValueError, AttributeError):
            pass
        if new is not None:
            for k in ("model", "quick"):
                if k in new:
                    if new[k] not in MODELS:
                        raise Refused(422, "The app doesn't know this model.")
                    out[k] = new[k]
            for k in ("cap", "quick_cap"):
                if k in new:
                    v = new[k]
                    if v is not None and not (isinstance(v, (int, float)) and not isinstance(v, bool) and 0.05 <= v <= 1000):
                        raise Refused(422, "A limit is from $0.05 to $1,000.")
                    out[k] = v
            os.makedirs(self.data, exist_ok=True)
            store.write_file(path, json.dumps(out).encode("utf-8"))
        return out

    def spent(self, run):
        """Each request of a run with what it used, in order."""
        total, out = None, []
        for t in self.load(run)["turns"]:
            u, total = usage(self.read_log(t), total)
            out.append({**u, "step": t["step"], "at": t["at"], "run": run})
        return out

    def running(self):
        """The run Claude is working on now, or None."""
        try:
            names = [n[:-5] for n in os.listdir(self.folder) if n.endswith(".json")]
        except OSError:
            return None
        for run in names:
            try:
                turns = self.load(run)["turns"]
            except Refused:
                continue  # its folder was removed
            if turns and self.busy(turns[-1]):
                return run
        return None

    def busy(self, turn):
        return bool(turn.get("pid")) and not turn.get("stopped") and not self.read_log(turn)["result"] and alive(turn["pid"])

    def view(self, run):
        work, turns, spent = self.load(run), [], self.spent(run)
        for n, t in enumerate(work["turns"]):
            log, busy = self.read_log(t), self.busy(t)
            r, row = log["result"], {"step": t["step"], "asked": t["say"], "at": t["at"], "busy": busy, "error": None, "text": "", "refused": [],
                                     "question": "", "options": [], "files": [], "done": False, "stopped": bool(t.get("stopped")),
                                     "cards": [], "pick": "", "finished": [], "used": spent[n]}
            if r:
                text, block = split_answer(r.get("result") if isinstance(r.get("result"), str) else "")
                row.update(block, text=text, refused=[x for x in map(rule_for, r.get("permission_denials") or []) if x["rule"]])
                if r.get("subtype") == "error_max_budget_usd":
                    row.update(error="It reached the cost limit you set for one request, and stopped there. Raise the limit under Settings, or send the request again to go on.", done=False, finished=[])
                elif r.get("is_error") or r.get("subtype") not in (None, "success"):
                    row.update(error=text or "Claude Code stopped with an error.", text="", done=False, finished=[])
            elif not busy and not t.get("stopped"):
                row["error"] = last_words(os.path.join(self.folder, t["log"]))
            row["steps"] = log["steps"][-200:] if n == len(work["turns"]) - 1 else []
            turns.append(row)
        other = self.running()
        return {"turns": turns, "done": done_steps(turns), "elsewhere": other if other != run else None,
                "allowed": ALLOWED, "stopping": bool(work["turns"] and work["turns"][-1].get("stopping") and turns[-1]["busy"])}

    def program(self):
        return program(self.command)

    def ask(self, run, step, say, allow=(), note=""):
        """Starts a request. `step` is one of STEPS, or "ask" for the user's own words or an answer; `note` is what the app adds."""
        if step not in STEPS and step != "ask":
            raise Refused(422, "The app doesn't know this step.")
        say = str(say or "").strip()[:8000]
        if step == "ask" and not say:
            raise Refused(422, "Write what you want.")
        with self.lock:
            other = self.running()
            if other:
                raise Refused(409, "Claude is still working on " + ("this flight." if other == run else f"another flight, {other}."))
            work = self.load(run)
            offered = {d["rule"] for t in work["turns"][-1:] for d in map(rule_for, (self.read_log(t)["result"] or {}).get("permission_denials") or [])}
            work["allowed"] += [r for r in allow if r in offered and r not in work["allowed"]]  # only what was really refused
            text = say
            if step in STEPS:
                idea = f"The user's idea: {say}" if say else "The user left the idea to you."
                text = STEPS[step].format(idea=idea) if step == "invent" else STEPS[step] + (f" The user adds: {say}" if say else "")
            if not work["session"]:
                text = "/media:sim-pilot " + text
            text += (f"\n\n{note}" if note else "") + RULES.format(folder=f"out/media/{run}")
            os.makedirs(self.folder, exist_ok=True)
            log = f"{run}.{len(work['turns']) + 1:03d}.jsonl"
            args = [*self.program(), "-p", "--output-format", "stream-json", "--verbose", "--permission-mode", "acceptEdits",
                    "--plugin-dir", os.path.dirname(os.path.dirname(skill.find())), "--allowedTools", ",".join(ALLOWED + work["allowed"])]
            if work["session"]:
                args += ["--resume", work["session"]]
            prefs = self.prefs()
            if prefs["model"]:
                args += ["--model", prefs["model"]]
            if prefs["cap"] and step in CAPPED:
                args += ["--max-budget-usd", str(prefs["cap"])]
            pid = start(args, text, os.path.join(self.folder, log), self.runs.repo, {"SD_REPO": self.checkout} if self.checkout else None)
            work["turns"].append({"step": step, "say": say, "log": log, "pid": pid, "at": time.time()})
            self.keep(run, work)
            threading.Thread(target=self.follow, args=(run, len(work["turns"]) - 1), daemon=True).start()

    def follow(self, run, n):
        """Keeps the session as soon as it is known, so the next request continues it."""
        while True:
            time.sleep(0.5)
            with self.lock:
                try:
                    work = self.load(run)
                except Refused:
                    return
                if n >= len(work["turns"]):
                    return  # the conversation was forgotten
                turn = work["turns"][n]
                session = self.read_log(turn)["session"]
                if session and session != work["session"]:
                    work["session"] = session
                    self.keep(run, work)
                if not self.busy(turn):
                    return

    # Stopping ---------------------------------------------------------------------------------------------
    def flown(self):
        """The folder of a pilot that is flying now: its heartbeat file says so, and where it writes."""
        from sim import FLYING, being_flown
        if not being_flown():
            return None
        try:
            with open(FLYING, encoding="utf-8", errors="replace") as f:
                return os.path.join(self.runs.repo, f.read().strip())
        except OSError:
            return None

    def stop(self, run):
        with self.lock:
            work = self.load(run)
            if not work["turns"] or not self.busy(work["turns"][-1]):
                raise Refused(409, "Nothing is running.")
            if work["turns"][-1].get("stopping"):
                return
            work["turns"][-1]["stopping"] = True
            self.keep(run, work)
        threading.Thread(target=self.end, args=(run, len(work["turns"]) - 1), daemon=True).start()

    def end(self, run, n, patience=60, settle=6):
        """The pilot first: killed, it would leave the aircraft flying with nobody at the controls.
        Claude is ended only once the pilot has handed the aircraft back."""
        until, flew, calm = time.time() + patience, False, time.time()
        while time.time() < until:
            folder = self.flown()
            if folder and os.path.isdir(folder):
                flew, calm = True, time.time()
                with open(os.path.join(folder, "STOP"), "w"):
                    pass
            elif time.time() - calm > (settle if flew else 0):  # the recorder closes its file after the pilot
                break
            time.sleep(0.5)
        with self.lock:
            work = self.load(run)
            turn = work["turns"][n]
            if self.flown():  # it did not let go: leave everything running
                turn["stopping"] = False
            else:
                if self.busy(turn):
                    kill_tree(turn["pid"])
                    turn["stopped"] = True
                turn["stopping"] = False
            self.keep(run, work)
