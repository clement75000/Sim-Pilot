"""Builds the zip Hangar installs: the app, the official embeddable Python, and hangar.json, which says how to run them.

    python packaging/build.py [--out dist] [--name <version>] [--python-zip <python-embed-amd64.zip>]

dist/sim-pilot-<version>-hangar.zip   python/, app/, hangar.json

Nothing in it is a program of ours. Smart App Control blocks unsigned programs it doesn't know, so the zip carries the
embeddable Python, signed by the Python Software Foundation, and the rest is Python and web files.
"""
import argparse
import hashlib
import os
import re
import sys
import tempfile
import urllib.request
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PYTHON = "3.14.11"
PYTHON_URL = f"https://www.python.org/ftp/python/{PYTHON}/python-{PYTHON}-embed-amd64.zip"
PYTHON_SHA256 = "52b9775fe08eb7344068fb2ea161482cd78fdccbbe921603271cd60aaaec5964"
APP = ("app.py", "LICENSE", "README.md", "SECURITY.md", "simpilot", "web")


def app_version():
    with open(os.path.join(ROOT, "simpilot", "__init__.py"), encoding="utf-8") as f:
        return re.search(r'__version__ = "(\d+\.\d+\.\d+)"', f.read()).group(1)


def app_files():
    """(path in the app, full path) of every file, sorted so a rebuild gives the same zip."""
    out = []
    for name in APP:
        full = os.path.join(ROOT, name)
        if os.path.isfile(full):
            out.append((name, full))
        for base, dirs, files in os.walk(full):
            dirs[:] = [d for d in dirs if d != "__pycache__"]
            for f in files:
                path = os.path.join(base, f)
                out.append((os.path.relpath(path, ROOT).replace(os.sep, "/"), path))
    return sorted(out)


def python_zip(given, folder):
    path = given or os.path.join(folder, "python.zip")
    if not given:
        print(f"Downloading {PYTHON_URL}", flush=True)
        urllib.request.urlretrieve(PYTHON_URL, path)
    with open(path, "rb") as f:
        got = hashlib.sha256(f.read()).hexdigest()
    if got != PYTHON_SHA256:
        sys.exit(f"{path} is not the embeddable Python {PYTHON}: its sha256 is {got}.")
    return path


def put(z, name, data):
    """Adds a file with a fixed date, so a rebuild of the same commit gives the same zip."""
    info = zipfile.ZipInfo(name, date_time=(2026, 1, 1, 0, 0, 0))
    info.compress_type = zipfile.ZIP_DEFLATED
    info.external_attr = 0o644 << 16
    z.writestr(info, data, compresslevel=9)


def read(path):
    with open(path, "rb") as f:
        return f.read()


def build(out, name=None, given_python=None):
    os.makedirs(out, exist_ok=True)
    path = os.path.join(out, f"sim-pilot-{name or app_version()}-hangar.zip")
    with tempfile.TemporaryDirectory() as work, zipfile.ZipFile(python_zip(given_python, work)) as python, \
            zipfile.ZipFile(path, "w") as z:
        put(z, "hangar.json", read(os.path.join(ROOT, "hangar.json")))
        for file, full in app_files():
            put(z, f"app/{file}", read(full))
        for info in sorted(python.infolist(), key=lambda i: i.filename):
            if not info.is_dir():
                put(z, f"python/{info.filename}", python.read(info))
    print(path)
    return path


def main():
    a = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    a.add_argument("--out", default=os.path.join(ROOT, "dist"))
    a.add_argument("--name", help="what stands for the version in the file's name")
    a.add_argument("--python-zip", help="the embeddable Python zip, already downloaded")
    o = a.parse_args()
    build(os.path.abspath(o.out), o.name, o.python_zip)


if __name__ == "__main__":
    main()
