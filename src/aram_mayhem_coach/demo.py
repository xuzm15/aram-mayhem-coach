#!/usr/bin/env python3
"""Render an offline sample. All dates, builds, augments and results are invented."""
from .language import t, get_language, use_language, cli_language, set_language

import argparse
from pathlib import Path
from .coach import render_report


# Champion/item IDs refer to public game content. Slots 1–10 are local to each
# fictional match. No account, match, or player identifiers are required.
ROSTER = [
    (427, 'Ivern'), (267, 'Nami'), (201, 'Braum'), (245, 'Ekko'), (202, 'Jhin'),
    (516, 'Ornn'), (497, 'Rakan'), (235, 'Senna'), (163, 'Taliyah'), (41, 'Gangplank'),
]
CATALOG = {
    "champions": {str(champion): name for champion, name in ROSTER},
    "items": {"3083": 'Warmog’s Armor', "3110": 'Frozen Heart', "3107": 'Redemption'},
    "augments": {"900001": 'Practice Shield (fictional)', "900002": 'Practice Echo (fictional)'},
    "spells": {"4": 'Flash', "21": 'Barrier'},
}


def sample_match(start, damage, item, augment):
    players = []
    for slot, (champion, _) in enumerate(ROSTER, start=1):
        own_side = slot <= 5
        taken = 20000 + slot * 1000
        players.append({
            "participantId": slot, "teamId": 100 if own_side else 200, "championId": champion,
            "kills": slot if own_side else slot - 5, "deaths": 3, "assists": 7,
            "totalDamageDealtToChampions": damage if slot == 3 else 10000 + slot * 1000,
            "totalDamageTaken": taken, "magicalDamageTaken": taken * 6 // 10,
            "physicalDamageTaken": taken * 3 // 10, "trueDamageTaken": taken // 10,
            "win": own_side, "items": [item, 3083] if slot == 3 else [],
            "augmentSlots": {"1": augment} if slot == 3 else {}, "spells": [4, 21],
        })
    return {
        "startedAtLondon": start, "version": "0.0.0", "queueId": 2400, "gameMode": "KIWI",
        "durationSeconds": 1200, "selfParticipantId": 3, "participants": players,
        "teams": [{"teamId": 100, "win": True}, {"teamId": 200, "win": False}],
    }


def example(language=None):
    prior = sample_match("2099-02-01T12:00:00+00:00", 18000, 3107, 900002)
    latest = sample_match("2099-02-03T12:00:00+00:00", 24000, 3110, 900001)
    with use_language(language or get_language()):
        catalog = {kind: {k: t(v) for k, v in labels.items()} for kind, labels in CATALOG.items()}
    return latest, [prior], catalog


def main(argv=None):
    set_language(cli_language(argv))
    parser = argparse.ArgumentParser(prog="coach demo", description=t('Generate an offline review from fictional matches. No League client or network is required.'))
    parser.add_argument("output", type=Path, help=t('New HTML output file'))
    parser.add_argument("--language", "--lang", choices=("en", "zh"), help=t("Report and interface language"))
    args = parser.parse_args(argv)
    out = args.output.expanduser()
    if out.suffix.lower() != ".html":
        parser.error(t('Choose an .html output file.'))
    out.parent.mkdir(parents=True, exist_ok=True)
    try:
        with out.open("x", encoding="utf-8") as f:
            f.write(render_report(*example(args.language), language=args.language))
    except FileExistsError:
        parser.error(t('The output already exists. Choose a new filename.'))
    print(t('Fictional demo saved to {0}', out.resolve()))


if __name__ == "__main__":
    main()
