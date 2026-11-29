"""Report language changes re-render local pages without re-importing matches."""
import contextlib
import io
import json
import os
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from aram_mayhem_coach import watcher
from aram_mayhem_coach.demo import example
from aram_mayhem_coach.language import use_language


class LanguageSettingsTests(unittest.TestCase):
    def test_saved_language_controls_history_empty_state_and_notifications(self):
        with tempfile.TemporaryDirectory() as tmp, contextlib.redirect_stdout(io.StringIO()), use_language("en"):
            folder = Path(tmp)
            args = ["--data-dir", tmp, "--offline", "--no-notify"]
            latest, archive = folder / "最新复盘.html", folder / "历史复盘.html"
            watcher.main(args + ["--language", "en"])
            self.assertIn("Waiting for your first review", latest.read_text(encoding="utf-8"))
            self.assertIn("Match archive", archive.read_text(encoding="utf-8"))
            watcher.main(args + ["--language", "zh"])
            self.assertIn("等待首局复盘", latest.read_text(encoding="utf-8"))
            game, _, catalog = example("en")
            source = folder / "fictional.json"
            source.write_text(json.dumps({"currentAccountVerified": True, "catalogAtExport": catalog,
                                          "clientBuildAtExport": "0.0.0", "matches": [game]}), encoding="utf-8")
            watcher.main(args + ["--seed", str(source), "--language", "en"])
            initial = latest.stat().st_mtime_ns
            with patch.dict(os.environ, {"LC_ALL": "zh_CN.UTF-8"}):
                watcher.main(args)
            self.assertEqual(initial, latest.stat().st_mtime_ns)
            self.assertIn("What to try next game", latest.read_text(encoding="utf-8"))
            with sqlite3.connect(folder / "matches.sqlite3") as db:
                db.execute("UPDATE games SET notify_pending=1")
                with patch.object(watcher, "notify", return_value=True) as notify:
                    watcher.flush_notification(db, False)
                title, body = notify.call_args.args
                self.assertIn("Win", title)
                self.assertIn("damage per minute", body)
            watcher.main(args + ["--language", "zh"])
            self.assertIn("下局可以试什么", latest.read_text(encoding="utf-8"))
            self.assertIn("按本机当地开局时间排列", archive.read_text(encoding="utf-8"))
            history = next((folder / "逐局复盘").rglob("*.html"))
            self.assertIn("下局可以试什么", history.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
