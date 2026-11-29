#!/usr/bin/env python3
"""Read one anonymous ARAM Mayhem scorecard and comparable prior games. Python 3.9+."""
import argparse
import json
import re
import sqlite3
import sys
from collections import Counter
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from statistics import median

DEFAULT_ARCHIVE = Path.home() / "Library/Application Support/aram-mayhem-coach/data/matches.sqlite3"
MODES = {2400: "KIWI", 2450: "KIWI_JADE"}
DAMAGE = "totalDamageDealtToChampions"
METRICS = ("damagePerMinute", "teamDamagePct", "killParticipationPct", "deathsPer10Min")


def integer(v):
    return v if type(v) is int and 0 <= v <= 2**63 - 1 else None


def patch(value):
    match = re.fullmatch(r"(\d{1,3}\.\d{1,3})(?:\.\d{1,10}){0,4}", str(value))
    return match.group(1) if match else None


def stamp(game):
    try:
        value = datetime.fromisoformat(str(game.get("startedAtLondon", "")).replace("Z", "+00:00"))
        return value.astimezone(timezone.utc) if value.tzinfo else None
    except (ValueError, OverflowError):
        return None


def read_export(path):
    with path.open(encoding="utf-8") as handle:
        doc = json.load(handle)
    if not isinstance(doc, dict) or not isinstance(doc.get("matches"), list):
        raise ValueError("Expected an anonymized export object with a matches array.")
    if doc.get("currentAccountVerified") is False or doc.get("accountNameMatched") is False:
        raise ValueError("Export reports an account mismatch.")
    catalog = doc.get("catalogAtExport", {})
    return doc["matches"], lambda _: catalog, patch(doc.get("clientBuildAtExport"))


def read_archive(path):
    file = path.expanduser().resolve(strict=True)
    with closing(sqlite3.connect(file.as_uri() + "?mode=ro", uri=True, timeout=4)) as db:
        db.execute("PRAGMA query_only = ON")
        db.execute("PRAGMA trusted_schema = OFF")
        db.execute("BEGIN")
        tables = {r[0] for r in db.execute(
            "SELECT name FROM sqlite_schema WHERE type='table' AND name IN ('games','catalogs')")}
        if tables != {"games", "catalogs"}:
            raise ValueError("This file does not have the ARAM Mayhem Coach archive schema.")
        # Only anonymous match payloads and game catalogs. Settings and local references are never read.
        games = []
        keys = {}
        for raw, key in db.execute("SELECT match_json, catalog_key FROM games"):
            game = json.loads(raw)
            if isinstance(game, dict):
                games.append(game)
                keys[id(game)] = key
        catalogs = {key: json.loads(raw) for key, raw in db.execute("SELECT catalog_key,catalog_json FROM catalogs")}
    return games, lambda g: catalogs.get(keys[id(g)], {}), None


def numbers(seq):
    return [x for x in seq if integer(x) and x > 0] if isinstance(seq,list) else []


def selections(player):
    slots = player.get("augmentSlots")
    if isinstance(slots, dict):
        ordered = sorted((int(k), v) for k, v in slots.items() if re.fullmatch(r"[1-9]\d?", str(k)))
        augments = numbers([v for _,v in ordered])
    else:
        augments = numbers(player.get("augments"))
    return {"items":numbers(player.get("items")), "augments":augments, "spells":numbers(player.get("spells"))}


def label(catalog, kind, ident):
    entries = catalog.get(kind) if isinstance(catalog,dict) else None
    value = entries.get(str(ident)) if isinstance(entries,dict) else None
    return value if isinstance(value,str) and value.strip() and len(value) <= 100 and value.isprintable() else None


def named(catalog, kind, values):
    return [{"id":i,"name":label(catalog,kind,i)} for i in values]


def owner(game):
    players = game.get("participants")
    slot = integer(game.get("selfParticipantId"))
    if not isinstance(players,list) or slot not in range(1,11):
        return None
    hits = [p for p in players if isinstance(p,dict) and integer(p.get("participantId")) == slot]
    return hits[0] if len(hits)==1 and integer(hits[0].get("championId")) else None


def short(game):
    return (integer(game.get("durationSeconds")) or 0) < 300 or any(
        p.get("gameEndedInEarlySurrender") is True for p in game["participants"] if isinstance(p,dict))


def divided(n, d, factor=1):
    return round(n / d * factor, 2) if n is not None and d else None


def score(game, p):
    team = [x for x in game["participants"] if isinstance(x,dict) and x.get("teamId") == p.get("teamId")]
    def team_sum(field):
        vals = [integer(x.get(field)) for x in team]
        return sum(vals) if len(vals)==5 and None not in vals and integer(p.get("teamId")) else None
    dmg, deaths, kills, assists = (integer(p.get(k)) for k in (DAMAGE,"deaths","kills","assists"))
    seconds = integer(game.get("durationSeconds"))
    return {"damagePerMinute":divided(dmg,seconds,60), "teamDamagePct":divided(dmg,team_sum(DAMAGE),100),
            "killParticipationPct":divided(kills+assists if None not in (kills,assists) else None,team_sum("kills"),100),
            "deathsPer10Min":divided(deaths,seconds,600)}


def eligible(games):
    valid, seen = [], set()
    for game in games:
        if not isinstance(game,dict) or integer(game.get("queueId")) not in MODES:
            continue
        player, when = owner(game), stamp(game)
        if player is None or when is None:
            continue
        key = (when,game["queueId"],player["championId"])
        if key not in seen:
            valid.append((when,game,player))
            seen.add(key)
    return sorted(valid,key=lambda row:row[0],reverse=True)


def review(games, get_catalog, export_patch, recent, champion):
    rows = eligible(games)
    selected_pool = [row for row in rows if not champion or row[2]["championId"] == champion]
    if recent < 1 or len(selected_pool) < recent:
        raise ValueError("Requested match unavailable among identifiable Mayhem matches in this file.")
    when, game, p = selected_pool[recent-1]
    catalog = get_catalog(game)
    date_patch, queue = patch(game.get("version")), game["queueId"]
    comparable = [row for row in rows if row[0] < when and row[2]["championId"] == p["championId"]
                  and row[1]["queueId"] == queue and not short(row[1])]
    same = [row for row in comparable if date_patch and patch(row[1].get("version")) == date_patch]
    use = [] if short(game) else (same or comparable)
    observations = [score(g,person) for _,g,person in use]
    ref = {}
    for metric in METRICS:
        vals = [entry[metric] for entry in observations if entry[metric] is not None]
        ref[metric] = {"n":len(vals), "median":round(median(vals),2) if vals else None}
    picks = selections(p)
    equipment = {kind:named(catalog,kind,ids) for kind,ids in picks.items()}
    # Compare alternative selections by frequency, not by cherry-picking highest-DPM games.
    alternates = {}
    for kind in ("items","augments"):
        choices = [set(selections(person)[kind]) for _,_,person in use]
        other = Counter(i for ids in choices for i in ids if i not in picks[kind] and i != 220013)
        if not other:
            continue
        opt = min(other,key=lambda i:(-other[i],i))
        with_opt, without_opt = [], []
        for ids, metrics in zip(choices, observations):
            if ids and metrics["damagePerMinute"] is not None:
                (with_opt if opt in ids else without_opt).append(metrics["damagePerMinute"])
        # Resolve each historical ID using the catalog associated with a game where it occurred.
        previous_catalog = next(get_catalog(g) for (_,g,_), ids in zip(use,choices) if opt in ids)
        alternates[kind] = {**named(previous_catalog,kind,[opt])[0],"withCount":len(with_opt),
                            "withMedianDpm":median(with_opt) if with_opt else None,"withoutCount":len(without_opt),
                            "withoutMedianDpm":median(without_opt) if without_opt else None}
    lineup = {"allies":[],"enemies":[]}
    for q in game["participants"]:
        if isinstance(q,dict) and integer(q.get("championId")) and integer(q.get("teamId")) and integer(p.get("teamId")):
            side = "allies" if q["teamId"] == p["teamId"] else "enemies"
            lineup[side].append({**named(catalog,"champions",[q["championId"]])[0],
                                 "damageToChampions":integer(q.get(DAMAGE))})
    fields = ("kills","deaths","assists",DAMAGE,"totalDamageTaken","physicalDamageTaken","magicalDamageTaken",
              "trueDamageTaken","timeCCingOthers","damageSelfMitigated")
    return {"available":{"identifiedMayhemGames":len(rows),"firstUtc":rows[-1][0].isoformat(),"lastUtc":rows[0][0].isoformat()},
            "selected":{"startUtc":when.isoformat(),"queueId":queue,"patch":date_patch,
                        "catalogPatch":patch(catalog.get("_patch")) if isinstance(catalog,dict) and catalog.get("_patch") else export_patch,
                        "champion":named(catalog,"champions",[p["championId"]])[0],"durationSeconds":integer(game.get("durationSeconds")),
                        "shortOrEarlySurrender":short(game),"win":p.get("win") if isinstance(p.get("win"),bool) else None,
                        "stats":{key:integer(p.get(key)) for key in fields},"metrics":score(game,p),
                        "selections":equipment,"lineup":lineup},
            "prior":{"eligible":len(comparable),"samePatch":len(same),"used":len(use),
                     "basis":"short-match" if short(game) else "same-patch" if same else "other-or-unknown-patch" if use else "none",
                     "metrics":ref,"alternativePicks":alternates}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    src = parser.add_mutually_exclusive_group(required=True)
    src.add_argument("--export",type=Path,help="user-provided anonymized JSON export")
    src.add_argument("--archive",type=Path,help="existing local watcher SQLite file, opened read-only")
    src.add_argument("--local-archive",action="store_true",help="existing archive at the macOS installer's default path")
    parser.add_argument("--recent",type=int,default=1,help="1 for newest, 2 for previous, after champion filter")
    parser.add_argument("--champion",type=int,help="optional numeric champion ID")
    args = parser.parse_args()
    try:
        records = read_export(args.export.expanduser()) if args.export else read_archive(args.archive or DEFAULT_ARCHIVE)
        result = review(*records,args.recent,args.champion)
    except (OSError, sqlite3.Error, UnicodeError):
        parser.exit(2,"Cannot read the specified file as an existing coach export/archive.\n")
    except (json.JSONDecodeError, RecursionError):
        parser.exit(2,"Unreadable JSON in the specified file.\n")
    except ValueError as exc:
        parser.exit(2,f"{exc}\n")
    print(json.dumps(result,ensure_ascii=False,indent=2,allow_nan=False))


if __name__ == "__main__":
    main()
