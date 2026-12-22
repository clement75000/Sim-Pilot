"""Finds the sim-pilot skill, whose scripts do the work: the app never carries a copy of them."""
import glob
import os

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
