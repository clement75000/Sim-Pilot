"""Finds the sim-pilot skill, whose scripts do the work (the app never carries a copy of them), and Claude Code."""
import glob
import os
import re
import shutil
import subprocess

_chosen = None


class NoSkill(RuntimeError):
    pass


def is_skill(folder):
    return all(os.path.isfile(os.path.join(folder, "scripts", n)) for n in ("scenario.py", "pilot.py", "stage.py", "sim.py"))


def candidates():
    """Installed plugin copies, then a Claude-Skills checkout beside this repository. Newest first."""
    config = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude")
    tail = os.path.join("skills", "sim-pilot", "scripts", "scenario.py")
    found = glob.glob(os.path.join(config, "plugins", "**", tail), recursive=True)
    beside = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    found.sort(key=os.path.getmtime, reverse=True)
    found += glob.glob(os.path.join(beside, "*", "plugins", "media", tail))
    return [os.path.dirname(os.path.dirname(p)) for p in found]


def choose(folder):
    global _chosen
    if not is_skill(folder):
        raise NoSkill(f"{folder} is not the sim-pilot skill: it has no scripts/scenario.py")
    _chosen = os.path.abspath(folder)


def find():
    if _chosen is None:
        given = os.environ.get("SIM_PILOT_SKILL")
        for folder in [given] if given else candidates():
            if is_skill(folder):
                choose(folder)
                break
        else:
            raise NoSkill("The sim-pilot skill was not found. Install the media plugin in Claude Code "
                          "(/plugin install media@claude-skills), or give its folder with --skill.")
    return _chosen


def from_editor(home=None):
    """The copy inside the Claude Code extension of VS Code or an editor like it, the newest first. It shares the sign-in."""
    name, found = "claude.exe" if os.name == "nt" else "claude", []
    for editor in (".vscode", ".vscode-insiders", ".cursor", ".windsurf"):
        folder = os.path.join(home or os.path.expanduser("~"), editor, "extensions", "anthropic.claude-code-*")
        found += [p for p in glob.glob(os.path.join(folder, "**", name), recursive=True) if os.path.isfile(p) and os.access(p, os.X_OK)]
    version = lambda p: [int(n) for n in re.search(r"anthropic\.claude-code-([\d.]*)", p).group(1).split(".") if n]
    return max(found, key=version, default=None)


def find_claude():
    return shutil.which("claude") or from_editor()


def install(claude, folder):
    """Installs the media plugin, which holds the skill, for `folder` as its .claude/settings.json asks. Returns what went wrong, or None."""
    for what in (["marketplace", "add", "clement75000/Claude-Skills", "--scope", "project"], ["install", "media@claude-skills", "--scope", "project"]):
        try:
            r = subprocess.run([claude, "plugin", *what], cwd=folder, stdin=subprocess.DEVNULL, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300)
        except (OSError, subprocess.TimeoutExpired) as e:
            return str(e)
        if r.returncode:
            return (r.stderr or r.stdout).strip()[-600:]
    return None if any(is_skill(c) for c in candidates()) else "It was installed, but the skill is not where it was expected."
