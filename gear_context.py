"""Interpret same-patch client catalog tags alongside the ten-player scorecard."""
from collections import Counter


def make_traits(item_rows, augment_rows, champion_rows):
    def tags(rows, key):
        found = {}
        for row in rows if isinstance(rows, list) else []:
            if not isinstance(row, dict) or not isinstance(row.get("id"), int):
                continue
            values = row.get(key)
            if isinstance(values, list):
                accepted = [v for v in values if isinstance(v, str) and v.isascii() and v.isalpha()]
                if accepted:
                    found[str(row["id"])] = accepted
        return found
    return {"items": tags(item_rows, "categories"), "augments": tags(augment_rows, "augmentDisplayTags"),
            "champions": tags(champion_rows, "roles")}


def build_notes(game, player, catalog):
    pieces = str(game.get("version") or "").split(".")
    if len(pieces) < 2 or not all(v.isdecimal() for v in pieces[:2]):
        return []
    patch = ".".join(pieces[:2])
    traits = catalog.get("_traits") if catalog.get("_patch") == patch else None
    if not isinstance(traits, dict):
        return []

    def name(section, value):
        return catalog.get(section, {}).get(str(value)) or f"#{value}"

    def tagged(section, key):
        return traits.get(section, {}).get(str(key), [])

    def slots(person):
        return [i for i in (person.get("items") or [])[:6] if type(i) is int and i > 0]

    def primary(person):
        roles = tagged("champions", person.get("championId"))
        return roles[0] if roles else None

    items = slots(player)
    if not items:
        return []
    def held(tag):
        return list(dict.fromkeys(i for i in items if tag in tagged("items", i)))
    def label(section, values):
        return "、".join(name(section, i) for i in list(values)[:2])

    team_id = player.get("teamId")
    foes = [p for p in game.get("participants", []) if isinstance(p, dict)
            and team_id and p.get("teamId") and p["teamId"] != team_id]
    front = [p for p in foes if primary(p) in ("tank", "fighter")]
    role = primary(player)
    notes = []
    # Penetration advice requires actual defenses on an opposing frontline champion.
    # The damage split is what the player dealt all game, not damage to that enemy.
    dmg_total = player.get("totalDamageDealtToChampions")
    if isinstance(dmg_total, (float, int)) and dmg_total > 0 and role in ("marksman","mage","fighter","assassin"):
        rules = (("magicDamageDealtToChampions", "MagicResist", "MagicPenetration", "魔法", "魔抗", "法穿"),
                 ("physicalDamageDealtToChampions", "Armor", "ArmorPenetration", "物理", "护甲", "穿甲"))
        for stat, resist, pen, dtype, resist_name, pen_name in rules:
            part = player.get(stat)
            if not isinstance(part, (float, int)) or part < dmg_total * 0.60 or held(pen):
                continue
            for foe in front:
                defenses = list(dict.fromkeys(i for i in slots(foe) if resist in tagged("items", i)))
                if len(defenses) >= 2:
                    notes.append(f"你对英雄的伤害中有 {part / dmg_total:.0%} 是{dtype}伤害。敌方"
                                 f"{name('champions', foe['championId'])}的终装有{label('items', defenses)}等{resist_name}件，"
                                 f"你的终装里没有标为{pen_name}的装备。如果团战中长时间只能打到这名英雄，下次可比较百分比{pen_name}与继续堆面板伤害的收益。")
                    break
            if notes:
                break
    on_hit = held("OnHit")
    if not notes and len(on_hit) >= 2 and role in ("marksman","fighter","assassin"):
        if front:
            target = name("champions",front[0]["championId"])
            notes.append(f"{label('items', on_hit)}都有攻击特效标签。对面有{target}这样的前排，"
                         "下一波先观察从哪侧能安全打到最近目标；若只能在远处碰一下，后续强化可优先考虑能从这个距离实际触发的选项。")
    if not notes and role in ("tank", "support"):
        health = held("Health")
        if health:
            notes.append(f"你的终装有提供生命值的{label('items', health)}。下次选防御强化前，先看上一波是自己先被打残，还是队友先倒；"
                         "前一种情况优先看自己能触发的护盾或回复，后一种情况优先看控制与保护队友的选项。")

    slots_data = player.get("augmentSlots")
    augment_ids = list(slots_data.values()) if isinstance(slots_data, dict) else (player.get("augments") or [])
    if not isinstance(augment_ids, list):
        return notes
    counts = Counter()
    examples = {}
    for i in dict.fromkeys(v for v in augment_ids if type(v) is int and v > 0):
        for tag in tagged("augments", i):
            counts[tag] += 1
            examples.setdefault(tag, []).append(i)
    if counts["kQuest"] or counts["kQuestline"]:
        qid = (examples.get("kQuest") or examples["kQuestline"])[0]
        notes.append(f"客户端把「{name('augments', qid)}」列为任务型强化。下次遇到它时先读完成条件，"
                     "用上一波能安全命中几次来估计兑现时间。结算记录没有这项任务的完成进度。")
    elif counts["kAlly"] and role in ("tank", "support", "mage"):
        aid = examples["kAlly"][0]
        notes.append(f"「{name('augments', aid)}」带有队友协作标签。下次读清触发条件后，开团前先找站在你作用范围内的队友；"
                     "复盘时同时看参团和控制，单靠伤害占比看不到这项选择的全部收益。")
    return notes[:2]
