"""Builds the release: the zip people download, and the app zip the launcher updates from.

    python installer/build.py [--out dist] [--python-zip <python-embed-amd64.zip>]

dist/sim-pilot-<version>-win-x64.zip   unzip, double-click "Sim Pilot.cmd": the launcher installs Sim Pilot
dist/sim-pilot-app-<version>.zip       the app alone, with its launcher: what an update downloads
dist/SHA256SUMS                        the checksums of both, which the launcher checks

Nothing in it is a program of ours. Smart App Control blocks unsigned programs it doesn't know, so the zip carries the
official embeddable Python, signed by the Python Software Foundation, and the rest is Python, HTML and one .cmd.
"""
import argparse
import os
import sys
import tempfile
import urllib.request
import zipfile

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import core  # noqa: E402
import icon  # noqa: E402

PYTHON = "3.14.11"
PYTHON_URL = f"https://www.python.org/ftp/python/{PYTHON}/python-{PYTHON}-embed-amd64.zip"
PYTHON_SHA256 = "52b9775fe08eb7344068fb2ea161482cd78fdccbbe921603271cd60aaaec5964"
APP = core.APP_FILES
SKIP_DIRS = {"__pycache__"}
SKIP_FILES = {"build.py"}
TOP = "Sim Pilot"
README = """Sim Pilot {version}

1. Unzip this whole folder (right-click the zip, Extract All).
2. Double-click "Sim Pilot.cmd". The Sim Pilot launcher opens and installs Sim Pilot for you only,
   in %LOCALAPPDATA%\\Programs\\Sim Pilot, with a Start menu shortcut. No administrator rights needed.
3. You can then delete this folder and the zip.

The launcher checks what Sim Pilot needs (Claude Code, the sim-pilot skill, a folder for the flights, ffmpeg...),
starts it, updates it, and removes it (also from Settings, Apps).

python\\ is the official embeddable Python {python} from python.org, unchanged (licence in python\\LICENSE.txt).
Sim Pilot is free software under the GNU GPL v3.0 (app\\LICENSE). https://github.com/clement75000/Sim-Pilot
"""


def app_files():
    """(path in the tree, full path) of every file of the app, sorted so the zips are the same each time."""
    out = []
    for name in APP:
        full = os.path.join(ROOT, name)
        if os.path.isfile(full):
            out.append((name, full))
            continue
        for base, dirs, files in os.walk(full):
            dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS)
            for f in sorted(files):
                if f.endswith(".pyc") or f in SKIP_FILES:
                    continue
                path = os.path.join(base, f)
                out.append((os.path.relpath(path, ROOT).replace(os.sep, "/"), path))
    return sorted(out)


def python_zip(given, folder):
    path = given or os.path.join(folder, os.path.basename(PYTHON_URL))
    if not given:
        print(f"Downloading {PYTHON_URL}", flush=True)
        urllib.request.urlretrieve(PYTHON_URL, path)
    got = core.sha256(path)
    if got != PYTHON_SHA256:
        sys.exit(f"{path} is not the embeddable Python {PYTHON}: its sha256 is {got}.")
    return path


def put(z, name, data=None, path=None):
    """Adds a file with a fixed date, so a rebuild of the same commit gives the same zip."""
    info = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
    info.compress_type = zipfile.ZIP_DEFLATED
    info.external_attr = 0o644 << 16
    if data is None:
        with open(path, "rb") as f:
            data = f.read()
    z.writestr(info, data, compresslevel=9)


def build(out, given_python=None):
    version = core.tree_version(ROOT)
    if not core.parse_version(version):
        sys.exit(f"simpilot/__init__.py has no release version: {version!r}")
    os.makedirs(out, exist_ok=True)
    files, ico = app_files(), icon.ico()
    names = {n for n, _ in files}
    missing = [n for n in core.NEEDED if n not in names]
    if missing:
        sys.exit(f"The app is missing {missing}")
    with open(os.path.join(HERE, "Sim Pilot.cmd"), "rb") as f:
        cmd = f.read().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n")
    with tempfile.TemporaryDirectory() as work:
        py = python_zip(given_python, work)
        app_zip = os.path.join(out, core.APP_ZIP.format(version=version))
        with zipfile.ZipFile(app_zip, "w") as z:
            for name, path in files:
                put(z, name, path=path)
            put(z, "installer/sim-pilot.ico", ico)
        full_zip = os.path.join(out, f"sim-pilot-{version}-win-x64.zip")
        with zipfile.ZipFile(full_zip, "w") as z, zipfile.ZipFile(py) as p:
            put(z, f"{TOP}/Sim Pilot.cmd", cmd)
            put(z, f"{TOP}/launch.py", path=os.path.join(HERE, "launch.py"))
            put(z, f"{TOP}/README.txt", README.format(version=version, python=PYTHON).replace("\n", "\r\n").encode("utf-8"))
            for info in sorted(p.infolist(), key=lambda i: i.filename):
                if not info.is_dir():
                    put(z, f"{TOP}/python/{info.filename}", p.read(info))
            put(z, f"{TOP}/python/VERSION.txt", PYTHON.encode())
            for name, path in files:
                put(z, f"{TOP}/app/{name}", path=path)
            put(z, f"{TOP}/app/installer/sim-pilot.ico", ico)
    sums = "".join(f"{core.sha256(p)}  {os.path.basename(p)}\n" for p in (full_zip, app_zip))
    with open(os.path.join(out, core.SUMS), "w", encoding="utf-8", newline="\n") as f:
        f.write(sums)
    print(sums, end="")
    return full_zip, app_zip


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("--out", default=os.path.join(ROOT, "dist"))
    a.add_argument("--python-zip", help="the embeddable Python zip, already downloaded")
    o = a.parse_args()
    build(os.path.abspath(o.out), o.python_zip)


if __name__ == "__main__":
    main()
