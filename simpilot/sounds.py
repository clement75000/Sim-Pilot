"""The music and sound effects a flight asks for, and the files the user downloaded for it: in/media in the flights folder,
shared by every flight. What a file is and which request it may answer is the skill's own sounds.py."""
import os
import subprocess

from . import plan  # noqa: F401  puts the skill's scripts on the path
from .store import Refused

try:
    import sounds as skill_sounds
except ImportError:  # a skill from before it asked for sounds
    skill_sounds = None


def folder(repo):
    return skill_sounds.folder(repo) if skill_sounds else os.path.join(repo, "in", "media")


def view(repo, scenario):
    """The files there are, and for each request the likeliest ones."""
    if not skill_sounds:
        return {"supported": False, "folder": folder(repo), "files": [], "suggest": {}}
    where = folder(repo)
    files = skill_sounds.files(where)
    return {"supported": True, "folder": where, "files": files,
            "suggest": {str(s.get("id")): skill_sounds.suggest(s, files) for s in skill_sounds.requests(scenario)}}


def file(repo, name):
    """The path of one sound: only a file directly in the folder."""
    root = os.path.realpath(folder(repo))
    full = os.path.realpath(os.path.join(root, name))
    if not name or os.path.dirname(full) != root or not os.path.isfile(full):
        raise Refused(404, "Not found.")
    return full


def show(repo):
    """Opens the folder, made on first use, to drop files in."""
    where = folder(repo)
    os.makedirs(where, exist_ok=True)
    if os.name != "nt":
        raise Refused(404, "Opening the folder works on Windows only.")
    subprocess.Popen(["explorer", where])
    return {"ok": True}
