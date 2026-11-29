"""Offline tests with fabricated matches and placeholder identities."""
import copy
from html import escape
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from aram_mayhem_coach.demo import example
from aram_mayhem_coach.coach import baseline, metrics, owner, render_report
from aram_mayhem_coach.collect_mayhem import own_slot


class ReportTests(unittest.TestCase):
    def setUp(self):
        self.game, self.history, self.catalog = example()
        self.prior = self.history[0]

    def test_self_slot_is_not_the_first_row(self):
        self.game["participants"].reverse()
        player = owner(self.game)
        self.assertEqual(player["championId"], 201)
        self.assertEqual(metrics(self.game, player)["dpm"], 1200)

    def test_ambiguous_or_conflicting_owner_is_not_assigned(self):
        me = {"puuid": "fixture-only-owner", "gameName": "fixture-name", "tagLine": "demo"}
        other = dict(me, puuid="fixture-only-other")
        raw = {"participantIdentities": [
            {"participantId": 1, "player": other},
            {"participantId": 3, "player": dict(me)},
        ]}
        self.assertEqual(own_slot(raw, me), 3)
        raw["participants"] = [{"participantId": 6, **me}]
        self.assertIsNone(own_slot(raw, me))
        self.assertIsNone(own_slot({"participants": [dict(other, participantId=1)]}, me))

    def test_baseline_requires_earlier_same_champion_and_queue(self):
        prior = self.prior
        future = dict(prior, startedAtLondon="2099-02-22T12:00:00+00:00")
        earlier_patch = dict(prior, version="0.1.0", startedAtLondon="2099-01-12T12:00:00+00:00")
        other_hero = dict(prior, selfParticipantId=1)
        other_queue = dict(prior, queueId=450)
        short = dict(prior, durationSeconds=120)
        history = [future, self.game, other_hero, other_queue, short, prior, earlier_patch, prior]
        same_patch, all_past = baseline(self.game, owner(self.game), history)
        self.assertEqual([row[0] for row in same_patch], [prior])
        self.assertEqual([row[0] for row in all_past], [prior, earlier_patch])
        self.assertEqual(same_patch[0][2]["dpm"], 900)

    def test_untrusted_catalog_labels_are_escaped_and_unknown_ids_survive(self):
        catalog = copy.deepcopy(self.catalog)
        label = '<img src=x onerror="demo()">'
        catalog["champions"]["201"] = label
        del catalog["augments"]["900001"]
        page = render_report(self.game, self.history, catalog)
        self.assertNotIn(label, page)
        self.assertIn(escape(label, quote=True), page)
        self.assertIn("海克斯 #900001", page)

    def test_offline_demo_cli_in_both_languages(self):
        cases = {
            "en": ("Braum", "Practice Shield (fictional)", "What to try next game",
                   "Your previous median", "Teams and scoreboard"),
            "zh": ("布隆", "示例护盾（虚构）", "下局可以试什么", "本人历史中位数", "双方阵容与结算"),
        }
        with tempfile.TemporaryDirectory() as tmp:
            for language, expected in cases.items():
                with self.subTest(language=language):
                    output = Path(tmp) / (language + ".html")
                    subprocess.run([sys.executable, "-B", str(ROOT / "examples/demo.py"),
                                    str(output), "--language", language], check=True, capture_output=True)
                    document = output.read_text(encoding="utf-8")
                    self.assertIn("<!doctype html>", document.lower())
                    for phrase in expected:
                        self.assertIn(phrase, document)
                    if language == "en":
                        self.assertNotRegex(document, r"[\u3400-\u9fff]")

    def test_champion_specific_advice_uses_the_requested_language(self):
        player = owner(self.game)
        player.update(championId=145, items=[3124], augmentSlots={"1": 1113, "2": 2103})
        self.game["version"] = "16.23.0"
        for language, expected in (("en", "Rageblade needs repeated basic attacks"), ("zh", "羊刀需要连续普攻")):
            with self.subTest(language=language):
                document = render_report(self.game, self.history, self.catalog, language=language)
                self.assertIn(expected, document)


if __name__ == "__main__":
    unittest.main()
