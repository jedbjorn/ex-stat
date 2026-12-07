"""The release files agree with each other. Nothing here builds anything."""
from __future__ import annotations

import re
import tomllib
import unittest
from pathlib import Path

import ex_stat

ROOT = Path(__file__).resolve().parent.parent
WORKFLOWS = sorted((ROOT / ".github" / "workflows").glob("*.yml"))


class Packaging(unittest.TestCase):
    def test_one_version_everywhere(self):
        with open(ROOT / "pyproject.toml", "rb") as f:
            version = tomllib.load(f)["project"]["version"]
        self.assertRegex(version, r"^\d+\.\d+\.\d+$")
        self.assertEqual(ex_stat.__version__, version)
        notes = ROOT / "docs" / "releases" / f"v{version}.md"
        self.assertTrue(notes.is_file(), f"write {notes.relative_to(ROOT)}")
        self.assertIn(f"ex-stat-setup-{version}.exe", notes.read_text(encoding="utf-8"))

    def test_actions_are_pinned_to_a_commit(self):
        self.assertTrue(WORKFLOWS)
        for path in WORKFLOWS:
            for line in path.read_text(encoding="utf-8").splitlines():
                used = re.match(r"\s*(?:- )?uses: (\S+)", line)
                if used and not used.group(1).startswith("./"):
                    self.assertRegex(used.group(1), r"@[0-9a-f]{40}$", f"{path.name}: {line.strip()}")

    def test_workflows_only_call_scripts_that_exist(self):
        for path in WORKFLOWS:
            for script in re.findall(r"\./(packaging/[\w/.-]+\.ps1)", path.read_text(encoding="utf-8")):
                self.assertTrue((ROOT / script).is_file(), f"{path.name} calls {script}")

    def test_only_a_tag_can_sign(self):
        release = (ROOT / ".github" / "workflows" / "release.yml").read_text(encoding="utf-8")
        signed = release[release.index("  build:"):release.index("  build-unsigned:")]
        unsigned = release[release.index("  build-unsigned:"):release.index("  publish:")]
        self.assertIn("startsWith(github.ref, 'refs/tags/v')", signed)
        self.assertIn("id-token: write", signed)
        self.assertIn("sign: true", signed)
        self.assertNotIn("id-token", unsigned)
        self.assertIn("sign: false", unsigned)

    def test_installer_ships_both_programs(self):
        windows = ROOT / "packaging" / "windows"
        spec = (windows / "ex-stat.spec").read_text(encoding="utf-8")
        self.assertIn('"ex-stat", "ex-stat command line", console=True', spec)
        self.assertIn('"ex-stat-ui", "ex-stat", console=False', spec)
        for entry in ("entry_cli.py", "entry_ui.py", "ex-stat.ico"):
            self.assertTrue((windows / entry).is_file())
        iss = (windows / "ex-stat.iss").read_text(encoding="utf-8")
        for must in (r"DefaultDirName={localappdata}\Programs\ex-stat", "PrivilegesRequired=lowest",
                     r'Name: "{userprograms}\ex-stat"; Filename: "{app}\ex-stat-ui.exe"', "ChangesEnvironment=yes"):
            self.assertIn(must, iss)


if __name__ == "__main__":
    unittest.main()
