"""Interpret same-patch client catalog tags alongside the ten-player scorecard."""
from .language import t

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


def build_notes(game, player, catalog, include_on_hit=True):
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
        return t(", ").join(name(section, i) for i in list(values)[:2])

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
        rules = (("magicDamageDealtToChampions", "MagicResist", "MagicPenetration", t('magic'), t('magic resistance'), t('magic penetration')),
                 ("physicalDamageDealtToChampions", "Armor", "ArmorPenetration", t('physical'), t('armor'), t('armor penetration')))
        for stat, resist, pen, dtype, resist_name, pen_name in rules:
            part = player.get(stat)
            if not isinstance(part, (float, int)) or part < dmg_total * 0.60 or held(pen):
                continue
            for foe in front:
                defenses = list(dict.fromkeys(i for i in slots(foe) if resist in tagged("items", i)))
                if len(defenses) >= 2:
                    notes.append(t('{0:.0%} of your champion damage was {1}. Enemy {2} finished with {4} items including {3}. Your final inventory had no item tagged with {5}. If this opponent was the only target in reach, compare percentage {6} with another raw damage purchase.', part / dmg_total, dtype, name('champions', foe['championId']), label('items', defenses), resist_name, pen_name, pen_name))
                    break
            if notes:
                break
    on_hit = held("OnHit")
    if include_on_hit and not notes and len(on_hit) >= 2 and role in ("marksman","fighter","assassin"):
        if front:
            target = name("champions",front[0]["championId"])
            notes.append(t('{0} have on-hit effects. Against a frontline that includes {1}, find the angle that lets you keep hitting the nearest target. If you can only poke once from range, prioritize an augment you can trigger from there.', label('items', on_hit), target))
    if not notes and role in ("tank", "support"):
        health = held("Health")
        if health:
            notes.append(t('Your final build included health from {0}. Before taking a defensive augment, check who was forced out first last fight. If it was you, look for a shield or healing you can trigger. If an ally fell first, consider control or peel.', label('items', health)))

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
        notes.append(t('The client labels {0} as a quest augment. Read its completion condition and compare it with the number of safe hits you landed last fight. The scoreboard does not record quest progress.', name('augments', qid)))
    elif counts["kAlly"] and role in ("tank", "support", "mage"):
        aid = examples["kAlly"][0]
        notes.append(t('{0} has an ally-interaction tag. Check its trigger and identify a teammate in range before engaging. Review participation and crowd control alongside damage share when evaluating the pick.', name('augments', aid)))
    return notes[:2]
