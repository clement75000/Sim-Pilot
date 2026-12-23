"""Starts the Sim Pilot launcher: the current version's, else the previous one's, else the one beside this file
(in the release zip). The shortcuts run it with pythonw.exe, so no console window opens."""
import json
import os
import runpy
import sys

HERE = os.path.dirname(os.path.abspath(__file__))


def launcher():
    try:
        with open(os.path.join(HERE, "install.json"), encoding="utf-8") as f:
            state = json.load(f)
    except (OSError, ValueError):
        state = {}
    names = [state.get("current"), state.get("previous")] if isinstance(state, dict) else []
    places = [os.path.join(HERE, "versions", n) for n in names if isinstance(n, str) and n]
    for folder in places + [os.path.join(HERE, "app")]:
        path = os.path.join(folder, "installer", "launcher.py")
        if os.path.isfile(path):
            return path
    sys.exit("Sim Pilot is incomplete here: reinstall it from the release zip.")


if __name__ == "__main__":
    path = launcher()
    sys.argv[0] = path
    sys.dont_write_bytecode = True
    runpy.run_path(path, run_name="__main__")
