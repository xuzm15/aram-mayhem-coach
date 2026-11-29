#!/usr/bin/env python3
"""Render an offline sample. All dates, builds, augments and results are invented."""
import argparse
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from coach import render_report


# Champion/item IDs refer to public game content. Slots 1–10 are local to each
# fictional match. No account, match, or player identifiers are required.
ROSTER = [
    (427, "艾翁"), (267, "娜美"), (201, "布隆"), (245, "艾克"), (202, "烬"),
    (516, "奥恩"), (497, "洛"), (235, "赛娜"), (163, "塔莉垭"), (41, "普朗克"),
]
CATALOG = {
    "champions": {str(champion): name for champion, name in ROSTER},
    "items": {"3083": "狂徒铠甲", "3110": "冰霜之心", "3107": "救赎"},
    "augments": {"900001": "示例护盾（虚构）", "900002": "示例回声（虚构）"},
    "spells": {"4": "闪现", "21": "屏障"},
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


def example():
    prior = sample_match("2099-02-01T12:00:00+00:00", 18000, 3107, 900002)
    latest = sample_match("2099-02-03T12:00:00+00:00", 24000, 3110, 900001)
    return latest, [prior], CATALOG


def main():
    parser = argparse.ArgumentParser(description="用虚构对局生成离线中文复盘，无需游戏客户端或网络。")
    parser.add_argument("output", type=Path, help="保存 HTML 的新文件路径")
    args = parser.parse_args()
    out = args.output.expanduser()
    if out.suffix.lower() != ".html":
        parser.error("请指定 .html 文件")
    out.parent.mkdir(parents=True, exist_ok=True)
    try:
        with out.open("x", encoding="utf-8") as f:
            f.write(render_report(*example()))
    except FileExistsError:
        parser.error("目标文件已存在，请指定新文件名")
    print(f"已生成虚构示例：{out.resolve()}")


if __name__ == "__main__":
    main()
