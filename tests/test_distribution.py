"""Exercise the release contents without relying on files outside the archives."""
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile


PROJECT = Path(__file__).resolve().parents[1]
NAME = "aram-mayhem-coach"


class DistributionTests(unittest.TestCase):
    def test_archives_run_in_isolation_and_build_reproducibly(self):
        with tempfile.TemporaryDirectory() as scratch:
            root = Path(scratch)
            def build():
                subprocess.run([sys.executable, str(PROJECT / "scripts/build_release.py"), "--out", str(root / "dist")],
                               check=True, capture_output=True)
                return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in (root / "dist").iterdir()}
            self.assertEqual(build(), build())
            for edition in ("macos", "skill", "plugin"):
                dest = root / edition
                with ZipFile(root / "dist" / f"{NAME}-{edition}.zip") as archive:
                    self.assertIsNone(archive.testzip())
                    archive.extractall(dest)
                    if edition == "macos":
                        runner = dest / NAME / "coach"
                        runner.chmod(archive.getinfo(f"{NAME}/coach").external_attr >> 16)
                        for language in ("en", "zh"):
                            html = dest / f"demo-{language}.html"
                            subprocess.run([str(runner), "demo", str(html), "--language", language],
                                           check=True, cwd=dest, capture_output=True)
                            self.assertIn('lang="' + language, html.read_text(encoding="utf-8"))
                        continue
                skill = dest / NAME if edition == "skill" else dest / "skills" / NAME
                self.assertTrue((skill / "SKILL.md").is_file())
                result = subprocess.run([sys.executable, "-I", str(skill / "scripts/review.py"),
                                         "--export", str(skill / "assets/example-export.json")],
                                        check=True, cwd=dest, capture_output=True, text=True)
                report = json.loads(result.stdout)
                self.assertEqual(1200, report["selected"]["metrics"]["damagePerMinute"])
                self.assertEqual(1, report["prior"]["used"])
                if edition == "plugin":
                    for path in ("plugin.json", ".claude-plugin/plugin.json", ".codex-plugin/plugin.json"):
                        self.assertEqual(NAME, json.loads((dest / path).read_text(encoding="utf-8"))["name"])


if __name__ == "__main__":
    unittest.main()
