"""Exercise the portable skill without the Mac watcher or repository imports."""
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest


SKILL = Path(__file__).resolve().parents[1] / "plugins/aram-mayhem-coach/skills/aram-mayhem-coach"


class SkillReviewTests(unittest.TestCase):
    def test_export_matches_readonly_archive_in_isolated_python(self):
        sample = json.loads((SKILL / "assets/example-export.json").read_text(encoding="utf-8"))
        # Simulate additional sensitive fields that the report must never serialize.
        sample["matches"][0]["participants"][0]["puuid"] = "fixture-private-player"
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            script = root / "review.py"
            shutil.copyfile(SKILL / "scripts/review.py", script)
            export = root / "example.json"
            export.write_text(json.dumps(sample), encoding="utf-8")
            archive = root / "archive.sqlite3"
            with sqlite3.connect(archive) as db:
                db.executescript("""
                    CREATE TABLE games(match_json TEXT, catalog_key TEXT);
                    CREATE TABLE catalogs(catalog_key TEXT, catalog_json TEXT);
                    CREATE TABLE settings(key TEXT, value TEXT);
                    INSERT INTO settings VALUES('private', 'fixture-private-setting');
                """)
                db.execute("INSERT INTO catalogs VALUES('sample',?)", (json.dumps(sample["catalogAtExport"]),))
                db.executemany("INSERT INTO games VALUES(?,'sample')",
                               [(json.dumps(g),) for g in sample["matches"]])
            before = hashlib.sha256(archive.read_bytes()).digest()
            for selector, source in (("--export", export), ("--archive", archive)):
                cmd = [sys.executable, "-I", str(script), selector, str(source)]
                run = subprocess.run(cmd, cwd=root, check=True, capture_output=True, text=True)
                self.assertNotIn("fixture-private-", run.stdout)
                data = json.loads(run.stdout)
                self.assertEqual(data["selected"]["champion"]["id"], 201)
                self.assertEqual(data["selected"]["metrics"]["damagePerMinute"], 1200)
                self.assertEqual(data["prior"]["metrics"]["damagePerMinute"], {"n": 1, "median": 900})
                self.assertEqual(data["prior"]["alternativePicks"]["augments"]["id"], 900002)
                previous = json.loads(subprocess.check_output(cmd + ["--recent", "2", "--champion", "201"],
                                                              cwd=root, text=True))
                self.assertEqual(previous["prior"]["used"], 0)
            self.assertEqual(before, hashlib.sha256(archive.read_bytes()).digest())


if __name__ == "__main__":
    unittest.main()
