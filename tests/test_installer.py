"""Exercise the legacy macOS upgrade without writing to a real user directory or running launchctl."""
from contextlib import redirect_stdout
import io
from pathlib import Path
import plistlib
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from aram_mayhem_coach import __version__, manage


class InstallerTests(unittest.TestCase):
    def setUp(self):
        area = tempfile.TemporaryDirectory()
        self.addCleanup(area.cleanup)
        base = Path(area.name)
        root = base / "Application Support" / "aram-mayhem-coach"
        agents = base / "LaunchAgents"
        self.paths = patch.multiple(manage, ROOT=root, APP=root / "app", DATA=root / "data",
                                    AGENTS=agents, PLIST=agents / (manage.LABEL + ".plist"))
        self.paths.start()
        self.addCleanup(self.paths.stop)
        manage.ensure_root()
        manage.APP.mkdir()
        (manage.APP / manage.TAG).write_text(manage.TAG_CONTENT)
        (manage.APP / "watcher.py").write_text("# legacy public watcher\n")
        (manage.APP / "mayhem_example.json").write_text("synthetic local export")
        manage.DATA.mkdir()
        (manage.DATA / "kept.txt").write_text("archive")
        manage.AGENTS.mkdir()
        self.legacy = plistlib.dumps({"Label": manage.LABEL,
            "ProgramArguments": [sys.executable, str(manage.APP / "watcher.py"), "--data-dir", str(manage.DATA)],
            "WorkingDirectory": str(manage.APP)})
        manage.PLIST.write_bytes(self.legacy)
        self.loaded = True
        self.fail_next_bootstrap = False
        ctl = patch.object(manage, "launchctl", self.launchctl)
        ctl.start()
        self.addCleanup(ctl.stop)

    def launchctl(self, command, *args, check=True):
        if command == "print":
            return subprocess.CompletedProcess([], 0 if self.loaded else 1,
                                               ("path = " + str(manage.PLIST)).encode(), b"")
        if command == "bootstrap":
            if self.fail_next_bootstrap:
                self.fail_next_bootstrap = False
                raise manage.ManagementError("Simulated startup failure.")
            self.loaded = True
        if command == "bootout":
            self.loaded = False
        return subprocess.CompletedProcess([], 0, b"", b"")

    def test_upgrade_runs_from_installed_package_and_keeps_history(self):
        with redirect_stdout(io.StringIO()):
            manage.install("en")
        job = plistlib.loads(manage.PLIST.read_bytes())
        self.assertEqual(job["WorkingDirectory"], str(manage.APP / "src"))
        self.assertEqual(job["StartInterval"], 60)
        self.assertNotIn("--language", job["ProgramArguments"])
        subprocess.run(job["ProgramArguments"] + ["--offline", "--no-notify"],
                       cwd=job["WorkingDirectory"], check=True, capture_output=True)
        with sqlite3.connect(manage.DATA / "matches.sqlite3") as db:
            self.assertEqual(db.execute("SELECT value FROM settings WHERE key='language'").fetchone(), ("en",))
        self.assertTrue((manage.DATA / "最新复盘.html").is_file())
        self.assertEqual((manage.APP / "mayhem_example.json").read_text(), "synthetic local export")
        self.assertTrue((manage.APP / "watcher.py").is_file())
        installer = manage.APP / "macos/Install.command"
        self.assertTrue(installer.is_file())
        self.assertTrue((manage.APP / "打开最新复盘.command").is_file())
        version = subprocess.check_output([str(manage.APP / "coach"), "--version"], cwd=manage.ROOT, text=True)
        self.assertIn(__version__, version)
        with redirect_stdout(io.StringIO()):
            manage.stop("en")
        self.assertFalse(self.loaded)
        self.assertEqual((manage.DATA / "kept.txt").read_text(), "archive")

    def test_failed_upgrade_restores_the_legacy_job_and_program(self):
        self.fail_next_bootstrap = True
        with redirect_stdout(io.StringIO()), self.assertRaises(manage.ManagementError):
            manage.install("zh")
        self.assertTrue(self.loaded)
        self.assertEqual(manage.PLIST.read_bytes(), self.legacy)
        self.assertTrue((manage.APP / "watcher.py").is_file())
        self.assertFalse((manage.APP / "src").exists())
        self.assertEqual((manage.DATA / "kept.txt").read_text(), "archive")

    def test_other_configuration_is_never_replaced(self):
        foreign = plistlib.dumps({"Label": manage.LABEL, "ProgramArguments": ["/bin/false"]})
        manage.PLIST.write_bytes(foreign)
        with self.assertRaises(manage.ManagementError):
            manage.install()
        self.assertEqual(manage.PLIST.read_bytes(), foreign)
        self.assertTrue(self.loaded)


if __name__ == "__main__":
    unittest.main()
