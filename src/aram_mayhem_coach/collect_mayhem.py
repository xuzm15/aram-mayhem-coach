#!/usr/bin/env python3
"""Export anonymous ARAM Mayhem history from the local League client (Python 3.9+).
Open League, log in, then run ./coach collect.
Only GETs to HTTPS 127.0.0.1. Passwords, player identifiers and game IDs stay in memory.
"""
from .language import cli_language, set_language, t

import argparse
import base64
import collections
import datetime as dt
import http.client
import json
import os
import re
import ssl
import sys
import tempfile
import time
from pathlib import Path
from urllib.parse import quote
from zoneinfo import ZoneInfo

LONDON = ZoneInfo("Europe/London")
PREFIX = "/lol-match-history/v1/"
ASSETS = "/lol-game-data/assets/v1/"
VERSION = re.compile(r"\d+\.\d+(?:\.\d+){0,4}")
STATS = """kills deaths assists champLevel goldEarned goldSpent totalDamageDealtToChampions
physicalDamageDealtToChampions magicDamageDealtToChampions trueDamageDealtToChampions
totalDamageTaken physicalDamageTaken magicalDamageTaken magicDamageTaken trueDamageTaken
damageSelfMitigated totalHeal totalHealsOnTeammates totalDamageShieldedOnTeammates
timeCCingOthers totalTimeCCDealt totalTimeCrowdControlDealt totalTimeSpentDead longestTimeSpentLiving totalMinionsKilled
neutralMinionsKilled damageDealtToTurrets damageDealtToObjectives largestKillingSpree
doubleKills tripleKills quadraKills pentaKills killsNearEnemyTurret damageDealtToBuildings
totalUnitsHealed turretKills inhibitorKills largestMultiKill killingSprees""".split()
AUGMENT_SLOT = re.compile(r"(?:playerAugment|augment)([1-9]\d?)", re.I)
TIMELINE_TYPES = frozenset("""ASCENDED_EVENT BUILDING_KILL CAPTURE_POINT CHAMPION_KILL
CHAMPION_SPECIAL_KILL CHAMPION_TRANSFORM DRAGON_SOUL_GIVEN ELITE_MONSTER_KILL FEAT_UPDATE
FEAT_COMPLETE FIRST_TURRET_PLATE_DESTROYED GAME_END ITEM_DESTROYED ITEM_PURCHASED
ITEM_SOLD ITEM_UNDO LEVEL_UP OBJECTIVE_BOUNTY_FINISH OBJECTIVE_BOUNTY_PRESTART
PAUSE_END PORO_KING_SUMMON SKILL_LEVEL_UP TURRET_PLATE_DESTROYED WARD_KILL WARD_PLACED""".split())


class ReadError(Exception):
    """Only fixed text/status codes, never a raw response body or request URL."""


def number(value):
    if isinstance(value, int) and not isinstance(value, bool):
        return value
    if isinstance(value, str) and re.fullmatch(r"\d{1,19}", value):
        return int(value)
    return None


def obj(value):
    return value if isinstance(value, dict) else {}


def objects(value):
    if not isinstance(value, list):
        return []
    return [x for x in value if isinstance(x, dict)]


def version(value):
    if isinstance(value, dict):
        for key in ("gameVersion", "version", "buildVersion"):
            parsed = version(value.get(key))
            if parsed:
                return parsed
        return None
    if isinstance(value, str):
        found = VERSION.search(value)
        if found:
            return found.group()


class Client:
    def __init__(self, custom):
        relative = Path("League of Legends.app/Contents/LoL/lockfile")
        places = [Path("/Applications") / relative, Path.home() / "Applications" / relative,
                  Path("/Users/Shared/Riot Games") / relative,
                  Path.home() / "Library/Application Support/Riot Games/League of Legends/lockfile"]
        if custom:
            places = [Path(custom).expanduser()]
        for path in places:
            if not path.is_file():
                continue
            try:
                with path.open("rb") as source:
                    service, pid, port, secret, proto = source.read(4097).strip().split(b":")
                if (service.lower() not in (b"leagueclient", b"leagueclientux")
                        or proto != b"https" or not pid.isdigit() or not secret
                        or not port.isdigit() or not 1 <= int(port) <= 65535):
                    continue
            except (ValueError, OSError):
                continue
            self.port = int(port)
            self.game_logs = path.parent / "Logs/GameLogs"
            self.auth = "Basic " + base64.b64encode(b"riot:" + secret).decode("ascii")
            # LCU presents its own local certificate. Trust is limited to this direct loopback socket.
            self.context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
            self.context.check_hostname = False
            self.context.verify_mode = ssl.CERT_NONE
            return
        raise ReadError(t('No active League lockfile found. Open League and sign in, or pass its path with --lockfile.'))

    def get(self, path):
        if not path.startswith("/") or path.startswith("//"):
            raise ValueError(t('Invalid local route'))
        for attempt in range(2):
            conn = http.client.HTTPSConnection("127.0.0.1", self.port, timeout=9, context=self.context)
            try:
                conn.request("GET", path, headers={"Authorization": self.auth, "Accept": "application/json"})
                response = conn.getresponse()
                if response.status in (429, 502, 503, 504) and attempt == 0:
                    time.sleep(0.4)
                    continue
                if response.status != 200:  # http.client never follows redirects or system proxies
                    raise ReadError("HTTP " + str(response.status))
                data = response.read(32 * 1024 * 1024 + 1)
                if len(data) > 32 * 1024 * 1024:
                    raise ReadError("response_too_large")
                try:
                    return json.loads(data)
                except (UnicodeDecodeError, ValueError):
                    raise ReadError("invalid_json") from None
            except (OSError, http.client.HTTPException):
                if attempt == 1:
                    raise ReadError("loopback_unavailable") from None
                time.sleep(0.25)
            finally:
                conn.close()


def try_get(client, path):
    try:
        return client.get(path), "ok"
    except ReadError as error:
        return None, str(error)


def date_of(game):
    for key in ("gameCreation", "gameStartTimestamp"):
        raw = number(game.get(key))
        if raw and raw > 0:
            seconds = raw / 1000 if raw >= 10**11 else raw
            try:
                stamp = dt.datetime.fromtimestamp(seconds, LONDON)
                if 2009 <= stamp.year <= 2100:
                    return stamp
            except (OSError, ValueError, OverflowError):
                pass
    raw = game.get("gameCreationDate")
    if isinstance(raw, str):
        try:
            stamp = dt.datetime.fromisoformat(raw.replace("Z", "+00:00"))
            if stamp.tzinfo:
                return stamp.astimezone(LONDON)
        except ValueError:
            pass


def rows(body):
    group = obj(body).get("games")
    if isinstance(group, dict):
        group = group.get("games")
    if not isinstance(group, list) or any(not isinstance(x, dict) for x in group):
        return None
    return group


def queue_table(raw):
    entries = raw.values() if isinstance(raw, dict) else objects(raw)
    return {number(q.get("id", q.get("queueId"))): q for q in entries if isinstance(q, dict)}


def mayhem(game, queues):
    mode = str(game.get("gameMode", "")).upper()
    qid = number(game.get("queueId"))
    if qid in (450, 1700, 1710) or mode == "CHERRY":
        return False
    if qid == 2400 or mode in ("KIWI", "KIWI_JADE"):
        return True
    desc = queues.get(qid, {})
    words = " ".join(str(desc.get(key, "")) for key in (
        "name", "gameMode", "description", "shortName", "detailedDescription")).lower()
    return (("mayhem" in words and "aram" in words) or "海克斯大乱斗" in words
            or "海克斯大亂鬥" in words or "kiwi" in words.split())


def history(client, me, start):
    games = {}
    audit = []
    paths = [("current-summoner", PREFIX + "products/lol/current-summoner/matches")]
    if me.get("puuid"):
        paths.append(("own-puuid", PREFIX + "products/lol/" + quote(str(me["puuid"]), safe="") + "/matches"))
    for label, path in paths:
        seen = set()
        offset = 0
        prior_date = None
        ordered = True
        run = {"route": label, "pages": []}
        audit.append(run)
        for _ in range(250):
            body, status = try_get(client, path + f"?begIndex={offset}&endIndex={offset + 19}")
            page = rows(body)
            entry = {"offset": offset, "status": status, "rows": len(page) if page is not None else None}
            group = obj(obj(body).get("games"))
            for key in ("gameIndexBegin", "gameIndexEnd", "gameCount"):
                if number(group.get(key)) is not None:
                    entry[key] = number(group[key])
            run["pages"].append(entry)
            if status != "ok" or page is None:
                run["stop"] = "request_or_schema_error"
                break
            if not page:
                run["stop"] = "empty_page"
                break
            valid = [(number(g.get("gameId")), g) for g in page if number(g.get("gameId"))]
            fresh = [(gid, g) for gid, g in valid if gid not in seen]
            entry["newIdsOnRoute"] = len({gid for gid, _ in fresh})
            entry["missingIds"] = len(page) - len(valid)
            if not fresh:
                run["stop"] = "repeated_page" if valid else "missing_game_ids"
                break
            dates = []
            for gid, game in fresh:
                seen.add(gid)
                games.setdefault(gid, game)
                stamp = date_of(game)
                if stamp:
                    dates.append(stamp.date())
                    if prior_date is not None and stamp.date() > prior_date:
                        ordered = False
                    prior_date = stamp.date()
                else:
                    ordered = False
            # Ignore overlapping entries when inspecting page order.
            if ordered and dates and dates[-1] < start and not entry["missingIds"]:
                run["stop"] = "crossed_start_date"
                break
            offset += len(page)  # short pages can still have successors
        else:
            run["stop"] = "page_safety_limit"
        if run["stop"] == "crossed_start_date":
            break
    return games, audit


def current_name(me):
    for key in ("gameName", "displayName", "internalName"):
        value = me.get(key)
        if isinstance(value, str) and value.strip():
            return value.split("#", 1)[0].strip().casefold()
    return ""


def verified_name(me, expected):
    return bool(expected.strip()) and current_name(me) == expected.strip().casefold()


def current_account_ready(me):
    value = obj(me).get("puuid")
    return (isinstance(value, str) and value.strip().casefold() not in ("", "none", "null", "unknown")
            and bool(value.strip().replace("-", "").strip("0")))


def matches_me(player, me):
    for field, candidates in (("puuid", ("puuid",)), ("summonerId", ("summonerId",)),
                              ("accountId", ("currentAccountId", "accountId"))):
        mine = me.get(field)
        if mine not in (0, "0", None, ""):
            for key in candidates:
                theirs = player.get(key)
                if theirs not in (0, "0", None, ""):
                    if str(theirs) == str(mine):
                        return True
                    if field == "puuid":
                        return False
    # Complete Riot ID, including tagline, is an additional exact match.
    for nk, tk in (("gameName", "tagLine"), ("riotIdGameName", "riotIdTagline"), ("gameName", "tagline")):
        name, tag = player.get(nk), player.get(tk)
        if name and tag and me.get("gameName") and me.get("tagLine"):
            if (str(name).casefold(), str(tag).casefold()) == (
                    str(me["gameName"]).casefold(), str(me["tagLine"]).casefold()):
                return True
    return False


def own_slot(game, me):
    slots = set()
    for row in objects(game.get("participantIdentities")):
        if matches_me(obj(row.get("player")), me):
            slots.add(number(row.get("participantId")))
    for row in objects(game.get("participants")):
        if matches_me(row, me):
            slots.add(number(row.get("participantId")))
    slots.discard(None)
    return next(iter(slots)) if len(slots) == 1 else None


def win(value):
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        word = value.casefold()
        if word in ("win", "true", "victory"):
            return True
        if word in ("fail", "loss", "lose", "false", "defeat"):
            return False
    return None


def pack_player(raw):
    stats = {**raw, **obj(raw.get("stats"))}
    record = {k: number(stats.get(k)) for k in STATS if number(stats.get(k)) is not None}
    record.update({"participantId": number(raw.get("participantId")), "teamId": number(raw.get("teamId")),
                   "championId": number(raw.get("championId")), "win": win(stats.get("win")),
                   "items": [number(stats.get("item" + str(i))) for i in range(7)],
                   "spells": [number(raw.get(k)) for k in ("spell1Id", "spell2Id")]})
    slots = {}
    for key, value in stats.items():
        match = AUGMENT_SLOT.fullmatch(key)
        if match:
            slots[str(int(match.group(1)))] = number(value)
    array = stats.get("augments")
    if isinstance(array, list) and all(number(x) is not None for x in array):
        record["augments"] = [number(x) for x in array]
    if slots:
        record["augmentSlots"] = slots
    for key in ("gameEndedInEarlySurrender", "gameEndedInSurrender"):
        if isinstance(stats.get(key), bool):
            record[key] = stats[key]
    return record


def pack_game(game, own, source):
    participants = [pack_player(p) for p in objects(game.get("participants"))]
    teams = []
    for team in objects(game.get("teams")):
        teams.append({"teamId": number(team.get("teamId")), "win": win(team.get("win"))})
    date = date_of(game)
    mode = game.get("gameMode")
    return {"date": date.date().isoformat() if date else None,
            "startedAtLondon": date.isoformat(timespec="minutes") if date else None,
            "queueId": number(game.get("queueId")), "gameMode": mode if mode in ("KIWI", "KIWI_JADE", "ARAM") else None,
            "version": version(game.get("gameVersion")), "durationSeconds": number(game.get("gameDuration")),
            "mapId": number(game.get("mapId")), "dataSource": source, "selfParticipantId": own,
            "teams": teams, "participants": participants}


def match_slot(value, minimum=1):
    value = number(value)
    return value if value is not None and minimum <= value <= 10 else None


def timeline(client, gid, slot):
    if slot is None:
        return None, "self_unresolved"
    body, status = try_get(client, PREFIX + f"game-timelines/{gid}")
    frames = obj(body).get("frames")
    if status != "ok" or not isinstance(frames, list):
        return None, status if status != "ok" else "schema_error"
    events, kills = [], []
    counts = collections.Counter()
    for frame in objects(frames):
        for event in objects(frame.get("events")):
            kind = event.get("type")
            if isinstance(kind, str) and kind in TIMELINE_TYPES:
                counts[kind] += 1
            timestamp = number(event.get("timestamp"))
            if timestamp is None:
                continue
            if kind == "CHAMPION_KILL":
                assists = event.get("assistingParticipantIds")
                kills.append({"timeMs": timestamp, "victimSlot": match_slot(event.get("victimId")),
                              "killerSlot": match_slot(event.get("killerId"), minimum=0),
                              "assistSlots": [valid for a in assists if (valid := match_slot(a)) is not None]
                              if isinstance(assists, list) else None})
            if kind in ("ITEM_PURCHASED", "ITEM_SOLD", "ITEM_DESTROYED", "ITEM_UNDO") and number(event.get("participantId")) == slot:
                row = {"timeMs": timestamp, "type": kind}
                for key in ("itemId", "beforeId", "afterId"):
                    if number(event.get(key)) is not None:
                        row[key] = number(event[key])
                events.append(row)
            elif kind == "CHAMPION_KILL" and number(event.get("victimId")) == slot:
                events.append({"timeMs": timestamp, "type": "SELF_DEATH", "killerSlot": kills[-1]["killerSlot"]})
    return {"framesReturned": len(frames), "events": events, "teamKills": kills, "eventCounts": counts}, "ok"


def labels(client, name, ids, audit):
    body, status = try_get(client, ASSETS + name + ".json")
    entries = body.values() if isinstance(body, dict) else objects(body)
    result = {}
    for row in entries:
        if not isinstance(row, dict):
            continue
        key = number(row.get("id"))
        value = (row.get("nameTRA") or row.get("simpleNameTRA") or row.get("name")) if name == "cherry-augments" else row.get("name")
        if key in ids and isinstance(value, str) and value.strip():
            result[str(key)] = value
    audit[name] = {"status": status, "requestedIds": len(ids), "namesResolved": len(result)}
    return result


def read_extra_ids(path):
    if path is None:
        return set()
    try:
        rows = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise ReadError(t('Could not read --ids-file. Provide a JSON array of game IDs.')) from None
    if not isinstance(rows, list) or any(number(v) is None or number(v) <= 0 for v in rows):
        raise ReadError(t('--ids-file accepts only a JSON array of positive game IDs.'))
    return {number(v) for v in rows}


def read_game_logs(root, start, end):
    # Folder names are local machine time. Pad the scan by a day at each end,
    # then apply the exact London-date filter to the server's match timestamp.
    low, high = start - dt.timedelta(days=1), end + dt.timedelta(days=1)
    counts = collections.Counter()
    ids = set()
    days = []
    pattern = re.compile(rb'(?i)\bgame[ _-]?id["\s:=\\]*([1-9]\d{6,17})(?!\d)')
    if not root.is_dir():
        return ids, {"status": "directory_unavailable"}
    for folder in root.iterdir():
        if not folder.is_dir() or folder.is_symlink() or not re.fullmatch(r"\d{4}-\d\d-\d\d[T_]\d\d[-_]\d\d[-_]\d\d", folder.name):
            continue
        try:
            day = dt.date.fromisoformat(folder.name[:10])
        except ValueError:
            continue
        days.append(day)
        if not low <= day <= high:
            continue
        for path in folder.glob("*r3dlog.txt"):
            if not path.is_file() or path.is_symlink():
                continue
            counts["logFilesExamined"] += 1
            try:
                with path.open("rb") as handle:
                    found = {int(gid) for line in handle for gid in pattern.findall(line)}
            except OSError:
                counts["unreadable"] += 1
                continue
            if len(found) == 1:
                ids.update(found)
                counts["singleIdFiles"] += 1
            else:
                counts["ambiguousOrMissingIdFiles"] += 1
    return ids, {"status": "ok", "firstFolderDate": str(min(days)) if days else None,
                 "lastFolderDate": str(max(days)) if days else None, "distinctIds": len(ids), **counts}


def collect(client, args):
    me, status = try_get(client, "/lol-summoner/v1/current-summoner")
    if status != "ok" or not current_account_ready(me):
        raise ReadError(t('Could not read the signed-in account (') + status + t('). Open the League client and wait until it reaches the home screen.'))
    if args.expected_name is not None and not verified_name(me, args.expected_name):
        raise ReadError(t('The signed-in account does not match the expected game name. Check your Riot ID in the client.'))
    build, build_status = try_get(client, "/lol-patch/v1/game-version")
    qraw, queue_status = try_get(client, "/lol-game-queues/v1/queues")
    if not queue_table(qraw):
        qraw, queue_status = try_get(client, ASSETS + "queues.json")
    queues = queue_table(qraw)
    games, attempts = history(client, me, args.start)
    extra_ids = read_extra_ids(args.ids_file)
    log_audit = {"status": "not_requested"}
    if args.game_logs:
        root = client.game_logs if args.game_logs == "auto" else Path(args.game_logs).expanduser()
        discovered, log_audit = read_game_logs(root, args.start, args.end)
        extra_ids.update(discovered)
    list_count = len(games)
    additional = extra_ids - games.keys()
    if not extra_ids and all(a["pages"][0]["rows"] is None for a in attempts):
        raise ReadError(t('No supported match list returned (') +
                        " / ".join(a["pages"][0]["status"] for a in attempts) + t(")."))
    games.update((gid, {}) for gid in sorted(additional, reverse=True))
    matches, all_dates = [], []
    counts, scopes, detail_status, timeline_status = (collections.Counter() for _ in range(4))
    schema = collections.Counter()
    for index, (gid, basic) in enumerate(games.items(), 1):
        if index % 25 == 0:
            print(t('Processed {0} / {1} candidate records…', index - 1, len(games)), file=sys.stderr, flush=True)
        stamp = date_of(basic)
        if stamp:
            all_dates.append(stamp.date())
            if not args.start <= stamp.date() <= args.end:
                continue
        if basic.get("queueId") is not None and not mayhem(basic, queues):
            counts["otherQueuesInWindow" if stamp else "otherQueuesUndated"] += 1
            continue
        detail, status = try_get(client, PREFIX + f"games/{gid}")
        detail_status[status] += 1
        if isinstance(detail, dict) and number(detail.get("gameId")) == gid and objects(detail.get("participants")):
            game = {**basic, **detail}
            source = "detail"
        else:
            game, source = basic, "history_list"
        stamp = date_of(game)
        if not stamp:
            counts["undatedCandidates"] += 1
            continue
        if not args.start <= stamp.date() <= args.end:
            continue
        if not mayhem(game, queues):
            counts["otherOrUnclassifiedDetail"] += 1
            continue
        slot = own_slot(game, me)
        if slot is None and source == "detail":
            # Transfer a verified list identity only if its participantId AND champion agree in detail.
            list_slot = own_slot(basic, me)
            short = [p for p in objects(basic.get("participants")) if number(p.get("participantId")) == list_slot]
            full = [p for p in objects(game.get("participants")) if number(p.get("participantId")) == list_slot]
            if len(short) == len(full) == 1 and number(short[0].get("championId")) and short[0]["championId"] == full[0].get("championId"):
                slot = list_slot
        if slot is None:
            counts["extraIdentityUnverifiedSkipped" if gid in additional else "listIdentityUnverifiedSkipped"] += 1
            continue
        packed = pack_game(game, slot, source)
        players = packed["participants"]
        own = [p for p in players if p["participantId"] == slot and slot is not None]
        if len(own) != 1:
            counts["extraIdentityUnverifiedSkipped" if gid in additional else "listIdentityUnverifiedSkipped"] += 1
            continue
        else:
            for key, value in own[0].items():
                if key == "augmentSlots":
                    for n, v in value.items():
                        if v is not None:
                            schema["augmentSlot" + n] += 1
                elif key == "items":
                    if any(v is not None for v in value):
                        schema[key] += 1
                elif value is not None:
                    schema[key] += 1
        counts["selfVerified" if slot is not None else "selfUnresolved"] += 1
        packed["discoveredBy"] = "local_ids" if gid in additional else "history_list"
        if gid in additional:
            counts["extraMatchesReturned"] += 1
        counts["tenPlayers" if len(players) == 10 else "partialRoster"] += 1
        scopes[source] += 1
        if not args.no_timeline:
            events, status = timeline(client, gid, slot)
            timeline_status[status] += 1
            if events is not None:
                packed["selfTimeline"] = events
        matches.append((stamp.timestamp(), gid, packed))
    matches = [packed for _, _, packed in sorted(matches, key=lambda row: row[:2], reverse=True)]
    for i, g in enumerate(matches, 1):
        g["matchNumber"] = i
    used = {k: set() for k in ("champions", "items", "augments", "spells")}
    for g in matches:
        for p in g["participants"]:
            used["champions"].add(p["championId"])
            used["items"].update(p["items"])
            used["spells"].update(p["spells"])
            used["augments"].update(p.get("augmentSlots", {}).values())
            used["augments"].update(p.get("augments", []))
        for event in g.get("selfTimeline", {}).get("events", []):
            used["items"].update(event.get(k) for k in ("itemId", "beforeId", "afterId"))
    label_audit = {}
    catalog = {}
    for key, name in (("champions", "champion-summary"), ("items", "items"),
                      ("augments", "cherry-augments"), ("spells", "summoner-spells")):
        catalog[key] = labels(client, name, {v for v in used[key] if v and v > 0}, label_audit)
    return {"schemaVersion": 1, "source": "League local client; direct loopback GET",
            "requestedWindow": {"start": str(args.start), "endInclusive": str(args.end), "timezone": str(LONDON)},
            "asOf": dt.datetime.now(LONDON).isoformat(timespec="seconds"),
            "clientBuildAtExport": version(build), "clientBuildStatus": build_status,
            "currentAccountVerified": True,
            "accountNameMatched": True if args.expected_name is not None else None,
            "history": {"routes": attempts, "uniqueAllModeRowsScanned": list_count,
                        "extraLocalIdsSupplied": len(extra_ids), "extraLocalIdsBeyondList": len(additional),
                        "gameLogs": log_audit,
                        "oldestListDateSeen": str(min(all_dates)) if all_dates else None,
                        "newestListDateSeen": str(max(all_dates)) if all_dates else None,
                        "lowerBoundaryCrossed": any(a["stop"] == "crossed_start_date" for a in attempts),
                        "queueCatalogStatus": queue_status, "matchDetailStatuses": detail_status,
                        "timelineStatuses": timeline_status, "dataSources": scopes, "counts": counts,
                        "mayhemMatchesReturned": len(matches)},
            "selfFieldCoverageMatches": dict(schema), "catalogAtExport": catalog, "catalogAudit": label_audit,
            "matches": matches}


def main(argv=None):
    set_language(cli_language(argv))
    parser = argparse.ArgumentParser(prog="coach collect", description=t('Export anonymous ARAM Mayhem history from the local League client (Python 3.9+).'))
    parser.add_argument("--start", type=dt.date.fromisoformat, help=t('First date, defaults to 30 days before the end date.'))
    parser.add_argument("--end", type=dt.date.fromisoformat, help=t('Last date, inclusive. Defaults to today in London.'))
    parser.add_argument("--expected-name", help=t('Optional Riot game name to verify, without the tag. Defaults to the current local account.'))
    parser.add_argument("-o", "--output", type=Path, help=t('Output JSON path. Defaults to the current directory.'))
    parser.add_argument("--lockfile", help=t('Path to a custom League lockfile.'))
    parser.add_argument("--ids-file", type=Path, help=t('Local JSON array of additional game IDs. Exports only verified matches for this account, mode and date range.'))
    parser.add_argument("--game-logs", nargs="?", const="auto", metavar="DIR",
                        help=t('Read additional game IDs from local GameLogs. Optionally specify its directory.'))
    parser.add_argument("--no-timeline", action="store_true", help=t('Skip purchase and death timeline data.'))
    parser.add_argument("--language", "--lang", choices=("en", "zh"), help=t("Report and interface language"))
    args = parser.parse_args(argv)
    args.end = args.end or dt.datetime.now(LONDON).date()
    args.start = args.start or args.end - dt.timedelta(days=30)
    if args.start > args.end:
        parser.error(t('End date must be on or after the start date.'))
    path = args.output or Path.cwd() / f"mayhem_{args.start}_{args.end}.json"
    if path.suffix.casefold() != ".json":
        parser.error(t('Use a .json output file.'))
    try:
        print(t('Reading the signed-in account and available local match history…'), flush=True)
        result = collect(Client(args.lockfile), args)
        # Create privately, then replace atomically so a failed run preserves prior results.
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent,
                                         prefix=".mayhem-", delete=False) as target:
            temp = Path(target.name)
            try:
                json.dump(result, target, ensure_ascii=False, indent=2, allow_nan=False)
                target.write("\n")
            except BaseException:
                temp.unlink(missing_ok=True)
                raise
        try:
            os.replace(temp, path)
        finally:
            temp.unlink(missing_ok=True)
        print(t('Scanned {0} records and exported {1} games.', result['history']['uniqueAllModeRowsScanned'], len(result['matches'])))
        print(t('Anonymous JSON: {0}', path.resolve()))
    except ReadError as err:
        parser.exit(1, str(err) + "\n")
    except OSError:
        parser.exit(1, t('Cannot write to the output location. Use --output with a writable JSON path.\n'))


if __name__ == "__main__":
    main()
