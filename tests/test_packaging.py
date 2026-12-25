"""The zip Hangar installs: python -B -m unittest discover -s tests. No network."""
import hashlib
import importlib.util
import json
import os
import re
import tempfile
import unittest
import zipfile
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# By path: installer/ has a build.py too.
spec = importlib.util.spec_from_file_location("packaging_build", os.path.join(ROOT, "packaging", "build.py"))
build = importlib.util.module_from_spec(spec)
spec.loader.exec_module(build)


class Package(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.python = os.path.join(self.tmp.name, "py.zip")
        with zipfile.ZipFile(self.python, "w") as z:
            z.writestr("python.exe", "signed")
        with open(self.python, "rb") as f:
            self.sha = hashlib.sha256(f.read()).hexdigest()

    def test_the_zip_holds_what_hangar_json_runs(self):
        with mock.patch.object(build, "PYTHON_SHA256", self.sha):
            path = build.build(self.tmp.name, given_python=self.python)
            again = build.build(os.path.join(self.tmp.name, "again"), given_python=self.python)
        self.assertEqual(build.read(path), build.read(again))
        with zipfile.ZipFile(path) as z:
            names = z.namelist()
            manifest = json.loads(z.read("hangar.json"))
        self.assertRegex(os.path.basename(path), "^" + re.escape(manifest["asset"]).replace(r"\*", ".+") + "$")
        run = manifest["run"]
        self.assertIn(run["command"], names)
        self.assertIn(f"{run['cwd']}/{run['args'][1]}", names)
        self.assertIn("app/web/index.html", names)
        self.assertFalse([n for n in names if "__pycache__" in n or n.startswith("app/installer")])

    def test_another_python_is_refused(self):
        with self.assertRaises(SystemExit):
            build.build(self.tmp.name, given_python=self.python)


if __name__ == "__main__":
    unittest.main()
