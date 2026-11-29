#!/usr/bin/env python3
"""Run one local collection + review cycle. Requires Python 3.9+ and its two sibling modules."""
from .language import cli_language, get_language, set_language, t

import argparse
import datetime as dt
import fcntl
import hashlib
import hmac
from html import escape
import json
import os
from pathlib import Path
import re
import secrets
import sqlite3
import subprocess
import sys
import tempfile
import time

from . import collect_mayhem as lcu
from .coach import render_report

ASSETS = {"champions": "champion-summary", "items": "items", "augments": "cherry-augments", "spells": "summoner-spells"}
EMPTY = {k: {} for k in ASSETS}
PUBLIC_KEYS = {"date", "startedAtLondon", "queueId", "gameMode", "version", "durationSeconds", "mapId",
               "dataSource", "selfParticipantId", "teams", "participants", "discoveredBy", "selfTimeline", "matchNumber"}
SCHEMA = """
CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY,value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS catalogs(catalog_key TEXT PRIMARY KEY,build TEXT,patch TEXT,catalog_json TEXT NOT NULL,
 complete INTEGER NOT NULL DEFAULT 0,retry_at INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS games(game_key TEXT PRIMARY KEY,start_minute TEXT NOT NULL,start_ts INTEGER NOT NULL,
 match_json TEXT NOT NULL,catalog_key TEXT NOT NULL REFERENCES catalogs(catalog_key),local_ref TEXT UNIQUE,
 report_path TEXT NOT NULL,dirty INTEGER NOT NULL DEFAULT 1,notify_pending INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS chronological ON games(start_ts,game_key);
CREATE TABLE IF NOT EXISTS seen_refs(local_ref TEXT PRIMARY KEY,result TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS pending(local_id INTEGER PRIMARY KEY,stage TEXT NOT NULL DEFAULT 'detail',
 attempts INTEGER NOT NULL DEFAULT 0,retry_at INTEGER NOT NULL DEFAULT 0,added_at INTEGER NOT NULL,
 listed INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS log_index(file_key TEXT PRIMARY KEY,processed INTEGER NOT NULL,mtime_ns INTEGER NOT NULL);
"""


def encoded(data):
    return json.dumps(data, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)


def digest(text):
    return hashlib.sha256(text.encode()).hexdigest()


def setting(db, key, default):
    db.execute("INSERT OR IGNORE INTO settings VALUES(?,?)", (key, str(default)))
    return db.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()[0]


def ref_digest(db, gid):
    salt = setting(db, "reference_salt", secrets.token_hex(32))
    return hmac.new(bytes.fromhex(salt), str(gid).encode(), hashlib.sha256).hexdigest()


def patch_of(build):
    value = lcu.version(build)
    return ".".join(value.split(".")[:2]) if value else None


def validated_game(game):
    if not isinstance(game, dict) or not lcu.mayhem(game, {}):
        return False
    players = game.get("participants")
    slot = game.get("selfParticipantId")
    return (isinstance(players, list) and len(players) == 10 and slot in range(1, 11)
            and all(isinstance(p, dict) for p in players)
            and {p.get("participantId") for p in players} == set(range(1, 11))
            and all(lcu.number(p.get("championId")) for p in players)
            and len({p.get("teamId") for p in players}) == 2
            and lcu.number(game.get("durationSeconds")) is not None)


def game_identity(game):
    start = dt.datetime.fromisoformat(game["startedAtLondon"])
    if start.tzinfo is None:
        raise ValueError(t('Match start time has no timezone'))
    start = start.astimezone(lcu.LONDON).replace(second=0, microsecond=0)
    lineup = sorted((p["participantId"], p["teamId"], p["championId"]) for p in game["participants"])
    key = digest(encoded([int(start.timestamp()), game["queueId"], game["durationSeconds"], lineup]))
    return key, start


def put_game(db, game, catalog_key, ref=None, notify=False):
    key, start = game_identity(game)
    local = start.astimezone()
    day, clock = local.strftime("%Y-%m-%d"), local.strftime("%H%M")
    relative = f"逐局复盘/{day}/{clock}-{key[:10]}.html"
    previous = db.execute("SELECT local_ref FROM games WHERE game_key=?", (key,)).fetchone()
    if previous:
        if ref and previous[0] is None:
            db.execute("UPDATE games SET local_ref=? WHERE game_key=?", (ref, key))
        return key, False
    db.execute("""INSERT INTO games(game_key,start_minute,start_ts,match_json,catalog_key,local_ref,report_path,notify_pending)
                  VALUES(?,?,?,?,?,?,?,?)""",
               (key, start.isoformat(timespec="minutes"), int(start.timestamp()), encoded(game),
                catalog_key, ref, relative, int(notify)))
    # A late-arriving match becomes part of later reports' historical baseline.
    db.execute("UPDATE games SET dirty=1 WHERE start_ts>?", (int(start.timestamp()),))
    return key, True


def normalize_catalog(catalog):
    catalog = lcu.obj(catalog)
    return {kind: {str(i): label for i, label in lcu.obj(catalog.get(kind)).items()
                   if re.fullmatch(r"\d{1,9}", str(i)) and isinstance(label, str) and label.strip()}
            for kind in ASSETS}


def seed(db, path):
    doc = json.loads(path.read_text(encoding="utf-8"))
    verified = doc.get("currentAccountVerified") is True or doc.get("accountNameMatched") is True
    if not verified or not isinstance(doc.get("matches"), list):
        raise ValueError(t('Seed is missing account verification or match records'))
    catalog = normalize_catalog(doc.get("catalogAtExport"))
    build = lcu.version(doc.get("clientBuildAtExport"))
    patch = patch_of(build)
    if patch:
        catalog["_patch"] = patch
    labels = encoded(catalog)
    key = "seed/" + digest(encoded([build, labels]))
    added = 0
    with db:
        db.execute("INSERT OR IGNORE INTO catalogs(catalog_key,build,patch,catalog_json) VALUES(?,?,?,?)",
                   (key, build, patch, labels))
        for row in doc["matches"]:
            if not validated_game(row):
                continue
            # Seeds must be the allowlisted anonymous export from collect_mayhem.
            game = {k: v for k, v in row.items() if k in PUBLIC_KEYS}
            catalog_key = key if patch and patch_of(game.get("version")) == patch else "unknown"
            _, fresh = put_game(db, game, catalog_key)
            added += fresh
    return added


def queue_candidate(db, gid, listed=False):
    if not isinstance(gid, int) or not 0 < gid < 2**63:
        return
    ref = ref_digest(db, gid)
    if db.execute("SELECT 1 FROM seen_refs WHERE local_ref=?", (ref,)).fetchone():
        return
    db.execute("INSERT OR IGNORE INTO pending(local_id,added_at,listed) VALUES(?,?,?)", (gid, int(time.time()), int(listed)))
    if listed:
        # A log header can precede game end by 30 minutes. A new history entry
        # makes a previously unavailable detail worth retrying immediately.
        db.execute("UPDATE pending SET listed=1,retry_at=0,attempts=0 WHERE local_id=? AND listed=0 AND stage='detail'", (gid,))


def index_logs(db, root):
    if not root.is_dir():
        return
    pattern = re.compile(rb'(?i)\bgame[ _-]?id["\s:=\\]*([1-9]\d{6,17})(?!\d)')
    today = dt.datetime.now(lcu.LONDON).date()
    for folder in root.iterdir():
        if folder.is_symlink() or not re.fullmatch(r"\d{4}-\d\d-\d\d[T_]\d\d[-_]\d\d[-_]\d\d", folder.name):
            continue
        try:
            date = dt.date.fromisoformat(folder.name[:10])
        except ValueError:
            continue
        if not dt.timedelta(days=-1) <= today - date <= dt.timedelta(days=45) or not folder.is_dir():
            continue
        for path in folder.glob("*r3dlog.txt"):
            if path.is_symlink() or not path.is_file():
                continue
            file_key = digest(str(path.relative_to(root)))
            prior = db.execute("SELECT processed,mtime_ns FROM log_index WHERE file_key=?", (file_key,)).fetchone()
            if prior and prior[0]:
                continue
            try:
                mtime = path.stat().st_mtime_ns
                if prior and prior[1] == mtime:
                    continue
                # The header carries the current game's identifier. Ignore unrelated diagnostics.
                with path.open("rb") as file:
                    ids = {int(x) for x in pattern.findall(file.read(64 * 1024))}
            except OSError:
                continue
            if len(ids) == 1:
                queue_candidate(db, ids.pop())
                processed = 1
            else:
                processed = 0
            db.execute("INSERT OR REPLACE INTO log_index VALUES(?,?,?)", (file_key, processed, mtime))


def mark_done(db, gid, reason):
    db.execute("INSERT OR REPLACE INTO seen_refs VALUES(?,?)", (ref_digest(db, gid), reason))
    db.execute("DELETE FROM pending WHERE local_id=?", (gid,))


def retry(db, gid, attempts, stage):
    delay = min(86400, 60 * 2 ** min(attempts, 11))
    db.execute("UPDATE pending SET attempts=?,stage=?,retry_at=? WHERE local_id=?",
               (attempts + 1, stage, int(time.time()) + delay, gid))


def choose_catalog(db, game_patch):
    if game_patch:
        choice = db.execute("""SELECT catalog_key FROM catalogs WHERE patch=?
                            ORDER BY complete DESC,catalog_key LIKE 'seed/%' DESC,rowid DESC LIMIT 1""",
                            (game_patch,)).fetchone()
        if choice:
            return choice[0]
    return "unknown"


def sync_catalog(db, client, build):
    patch = patch_of(build)
    if not patch:
        return
    key = "client/" + build
    row = db.execute("SELECT complete,retry_at,catalog_json FROM catalogs WHERE catalog_key=?", (key,)).fetchone()
    if row and (row[0] or row[1] > time.time()):
        return
    data = json.loads(row[2]) if row else {k: {} for k in ASSETS}
    raw = {}
    for kind, asset in ASSETS.items():
        body, status = lcu.try_get(client, lcu.ASSETS + asset + ".json")
        if status != "ok":
            continue
        records = list(body.values()) if isinstance(body, dict) else lcu.objects(body)
        raw[kind] = records
        for record in records:
            if not isinstance(record, dict):
                continue
            idx = lcu.number(record.get("id"))
            keys = ("nameTRA", "simpleNameTRA", "name") if kind == "augments" else ("name",)
            label = next((record[k].strip() for k in keys if isinstance(record.get(k), str) and record[k].strip()), "")
            if idx and idx > 0 and label:
                data[kind][str(idx)] = label
    if all(raw.get(kind) for kind in ("items", "augments", "champions")):
        from .gear_context import make_traits
        data["_traits"] = make_traits(raw["items"], raw["augments"], raw["champions"])
    data["_patch"] = patch
    complete = all(data.get(kind) for kind in ASSETS) and "_traits" in data
    with db:
        db.execute("""INSERT INTO catalogs VALUES(?,?,?,?,?,?) ON CONFLICT(catalog_key) DO UPDATE SET
                   catalog_json=excluded.catalog_json,complete=excluded.complete,retry_at=excluded.retry_at""",
                   (key, build, patch, encoded(data), int(complete), int(time.time()) + 900))
        if complete:
            for game_key, raw in db.execute("SELECT game_key,match_json FROM games WHERE catalog_key='unknown' OR catalog_key=?", (key,)):
                if patch_of(json.loads(raw).get("version")) == patch:
                    db.execute("UPDATE games SET catalog_key=?,dirty=1 WHERE game_key=?", (key, game_key))


def process_game(db, client, me, gid, stage, attempts, installed):
    ref = ref_digest(db, gid)
    stored = db.execute("SELECT game_key,match_json FROM games WHERE local_ref=?", (ref,)).fetchone()
    if stored and stage == "timeline":
        game = json.loads(stored[1])
        events, status = lcu.timeline(client, gid, game["selfParticipantId"])
        with db:
            if status == "ok" and events and events.get("framesReturned", 0) > 0:
                game["selfTimeline"] = events
                db.execute("UPDATE games SET match_json=?,dirty=1 WHERE game_key=?", (encoded(game), stored[0]))
                mark_done(db, gid, "saved")
            else:
                retry(db, gid, attempts, "timeline")
        return False
    detail, status = lcu.try_get(client, lcu.PREFIX + f"games/{gid}")
    if status != "ok" or lcu.number(lcu.obj(detail).get("gameId")) != gid:
        with db:
            retry(db, gid, attempts, "detail")
        return False
    if not lcu.mayhem(detail, {}):
        with db:
            mark_done(db, gid, "other_queue")
        return False
    slot = lcu.own_slot(detail, me)
    start = lcu.date_of(detail)
    if slot is None or start is None:
        # A loading response can be incomplete. Allow it to settle before excluding foreign records.
        with db:
            if slot is None and attempts >= 3 and len(lcu.objects(detail.get("participantIdentities"))) == 10:
                mark_done(db, gid, "identity_unverified")
            else:
                retry(db, gid, attempts, "detail")
        return False
    game = lcu.pack_game(detail, slot, "detail")
    if not validated_game(game) or not game["durationSeconds"]:
        with db:
            retry(db, gid, attempts, "detail")
        return False
    existing, _ = game_identity(game)
    previous = db.execute("SELECT match_json FROM games WHERE game_key=?", (existing,)).fetchone()
    timeline = json.loads(previous[0]).get("selfTimeline") if previous else None
    if not timeline or not timeline.get("framesReturned"):
        timeline, _ = lcu.timeline(client, gid, slot)
    if timeline and timeline.get("framesReturned"):
        game["selfTimeline"] = timeline
    with db:
        key, fresh = put_game(db, game, choose_catalog(db, patch_of(game.get("version"))), ref,
                              notify=start.timestamp() + game["durationSeconds"] >= installed)
        if previous and "selfTimeline" in game:
            prior = json.loads(previous[0])
            if not (prior.get("selfTimeline") or {}).get("framesReturned"):
                prior["selfTimeline"] = game["selfTimeline"]
                db.execute("UPDATE games SET match_json=?,dirty=1 WHERE game_key=?", (encoded(prior), key))
        if "selfTimeline" in game:
            mark_done(db, gid, "saved")
        else:
            retry(db, gid, 0, "timeline")
    return fresh


def poll(db):
    try:
        client = lcu.Client(None)
    except lcu.ReadError:
        return t('Client closed'), 0
    me, status = lcu.try_get(client, "/lol-summoner/v1/current-summoner")
    if status != "ok" or not lcu.current_account_ready(me):
        return t('Waiting for a signed-in League client'), 0
    fingerprint = ref_digest(db, str(me["puuid"]))
    with db:
        bound = db.execute("SELECT value FROM settings WHERE key='account_fingerprint'").fetchone()
        if bound:
            if not hmac.compare_digest(bound[0], fingerprint):
                return t('The signed-in account differs from the account bound to this archive'), 0
        else:
            expected = db.execute("SELECT value FROM settings WHERE key='first_name_check'").fetchone()
            if expected:
                name = lcu.current_name(me)
                if not name or not hmac.compare_digest(expected[0], ref_digest(db, "initial-name/" + name)):
                    return t('Waiting for the requested account before binding'), 0
            db.execute("INSERT INTO settings VALUES('account_fingerprint',?)", (fingerprint,))
            db.execute("DELETE FROM settings WHERE key='first_name_check'")
    routes = [lcu.PREFIX + "products/lol/current-summoner/matches",
              lcu.PREFIX + "products/lol/" + lcu.quote(str(me["puuid"]), safe="") + "/matches"]
    for route in routes:
        body, _ = lcu.try_get(client, route + "?begIndex=0&endIndex=19")
        page = lcu.rows(body)
        if page is not None:
            with db:
                for row in page:
                    queue_candidate(db, lcu.number(row.get("gameId")), listed=True)
            break
    with db:
        index_logs(db, client.game_logs)
    build, _ = lcu.try_get(client, "/lol-patch/v1/game-version")
    sync_catalog(db, client, lcu.version(build))
    installed = float(setting(db, "installed_at", time.time()))
    added = 0
    # Prioritize fresh records so a slow historical retry cannot delay new reviews.
    jobs = list(db.execute("""SELECT local_id,stage,attempts FROM pending WHERE retry_at<=?
                           ORDER BY attempts,local_id DESC LIMIT 24""", (int(time.time()),)))
    for gid, stage, attempts in jobs:
        added += process_game(db, client, me, gid, stage, attempts, installed)
    return t('Connected'), added


def atomic_write(path, text):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", dir=path.parent, delete=False, encoding="utf-8") as file:
        temp = Path(file.name)
        try:
            file.write(text)
            file.flush()
            os.fsync(file.fileno())
        except BaseException:
            temp.unlink(missing_ok=True)
            raise
    try:
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def self_player(game):
    return next(p for p in game["participants"] if p["participantId"] == game["selfParticipantId"])


def title_for(game, catalog):
    p = self_player(game)
    hero = catalog.get("champions", {}).get(str(p["championId"]), t('Champion #') + str(p["championId"]))
    outcome = {True: t('Win'), False: t('Loss')}.get(p.get("win"), t('Unconfirmed'))
    kda = "/".join(str(p.get(k, "—")) for k in ("kills", "deaths", "assists"))
    return f"{hero} · {outcome} · {kda}"


def archive_index(entries):
    rows = "".join(f'<li><time>{escape(when)}</time><a href="{escape(path)}">{escape(title)}</a></li>'
                   for when, path, title in reversed(entries))
    return (t('<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">\n<title>Match archive</title><style>body{font:16px/1.6 system-ui,-apple-system,sans-serif;background:#fbfaf6;color:#15384a;margin:0}\nmain{max-width:780px;margin:auto;padding:2em 1em}ol{padding:0;list-style:none}li{display:flex;flex-wrap:wrap;gap:1.2em;\nborder-bottom:1px solid #d5dcd9;padding:.65em 0}a{color:#17605d}time{font-variant-numeric:tabular-nums}</style>\n<main><a href="最新复盘.html">Latest review</a><h1>Match archive</h1>')
            + t('<p>{0} games, sorted by start time on this Mac.</p><ol>{1}</ol></main></html>', len(entries), rows))


def linked_report(html, prefix):
    link = t('<nav aria-label="Review navigation"><a href="{0}历史复盘.html">All match reviews</a></nav>', prefix)
    return html.replace("</header>", "</header>" + link, 1) if "</header>" in html else html + link


def flush_notification(db, no_notify):
    rows = list(db.execute("""SELECT g.match_json,c.catalog_json FROM games g JOIN catalogs c USING(catalog_key)
                            WHERE g.notify_pending=1 AND g.dirty=0 ORDER BY g.start_ts DESC"""))
    if not rows:
        return
    game, catalog = (json.loads(v) for v in rows[0])
    title = title_for(game, catalog)
    if len(rows) > 1:
        title = t('{0} matches added · ', len(rows)) + title
    deaths = [e for e in game.get("selfTimeline", {}).get("events", [])
              if e.get("type") == "SELF_DEATH" and isinstance(e.get("timeMs"), int)]
    if deaths:
        first = min(e["timeMs"] for e in deaths) // 1000
        note = t('First death at {0}:{1:02d}. Review the ten seconds leading up to it.', first//60, first%60)
    else:
        p = self_player(game)
        note = t('Compare this game with your earlier games on this champion.')
        if isinstance(p.get("totalDamageDealtToChampions"), int) and game.get("durationSeconds"):
            note = t('Champion damage per minute: {0:.0f}. ', p['totalDamageDealtToChampions']*60/game['durationSeconds'])+note
    if no_notify or notify(title, note):
        with db:
            db.execute("UPDATE games SET notify_pending=0 WHERE dirty=0")


def reports(db, root, no_notify, verify_files=False):
    latest = root / "最新复盘.html"
    archive = root / "历史复盘.html"
    count = db.execute("SELECT COUNT(*) FROM games").fetchone()[0]
    indexed = db.execute("SELECT value FROM settings WHERE key='indexed_count'").fetchone()
    current = get_language()
    applied = db.execute("SELECT value FROM settings WHERE key='rendered_language'").fetchone()
    language_changed = not applied or applied[0] != current
    if language_changed:
        with db:
            db.execute("UPDATE games SET dirty=1")
    index_stale = language_changed or not indexed or indexed[0] != str(count)
    if (not verify_files and not index_stale and latest.is_file() and archive.is_file()
            and not db.execute("SELECT 1 FROM games WHERE dirty=1 LIMIT 1").fetchone()):
        flush_notification(db, no_notify)
        return 0
    records = list(db.execute("""SELECT game_key,start_ts,match_json,catalog_key,report_path,dirty
                              FROM games ORDER BY start_ts,game_key"""))
    if not records:
        if language_changed or not latest.is_file():
            atomic_write(latest, t('<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">\n<title>Waiting for your first review</title><main style="max-width:640px;margin:12vh auto;padding:1.5em;font:16px/1.7 system-ui,sans-serif">\n<h1>Waiting for your first review</h1><p>Open League on this Mac and sign in. Your latest review will appear here after the watcher finds a verified ARAM Mayhem game.</p>\n<a href="历史复盘.html">All match reviews</a></main></html>'))
        if language_changed or not archive.is_file():
            atomic_write(archive, archive_index([]))
        with db:
            db.execute("INSERT OR REPLACE INTO settings VALUES('indexed_count','0')")
            db.execute("INSERT OR REPLACE INTO settings VALUES('rendered_language',?)", (current,))
        return 0
    history, catalogs, entries = [], {}, []
    written = 0
    latest_changed = False
    for key, start_ts, raw, cat, relative, dirty in records:
        game = json.loads(raw)
        if cat not in catalogs:
            catalogs[cat] = json.loads(db.execute("SELECT catalog_json FROM catalogs WHERE catalog_key=?", (cat,)).fetchone()[0])
        local = dt.datetime.fromtimestamp(start_ts, dt.timezone.utc).astimezone()
        entries.append((local.strftime("%Y-%m-%d %H:%M %Z"), relative, title_for(game, catalogs[cat])))
        if dirty or not (root / relative).is_file():
            older = [g for t, g in reversed(history) if t < start_ts]
            html = render_report(game=game, history=older, catalog=catalogs[cat])
            atomic_write(root / relative, linked_report(html, "../../"))
            if key == records[-1][0]:
                atomic_write(latest, linked_report(html, ""))
                latest_changed = True
            with db:
                db.execute("UPDATE games SET dirty=0 WHERE game_key=?", (key,))
            written += 1
        history.append((start_ts, game))
    pointer = db.execute("SELECT value FROM settings WHERE key='latest_game_key'").fetchone()
    if not latest_changed and (not pointer or pointer[0] != records[-1][0] or not latest.is_file()):
        copy = (root / records[-1][4]).read_text(encoding="utf-8")
        atomic_write(latest, copy.replace('href="../../历史复盘.html"', 'href="历史复盘.html"'))
    if written or index_stale or not archive.is_file() or not pointer or pointer[0] != records[-1][0]:
        atomic_write(archive, archive_index(entries))
    with db:
        db.execute("INSERT OR REPLACE INTO settings VALUES('latest_game_key',?)", (records[-1][0],))
        db.execute("INSERT OR REPLACE INTO settings VALUES('indexed_count',?)", (str(len(records)),))
        db.execute("INSERT OR REPLACE INTO settings VALUES('rendered_language',?)", (current,))
    flush_notification(db, no_notify)
    return written


def notify(title, body):
    if sys.platform != "darwin":
        return True
    script = 'on run argv\n display notification (item 2 of argv) with title (item 1 of argv)\nend run'
    try:
        result = subprocess.run(["/usr/bin/osascript", "-e", script, title, body], capture_output=True, timeout=7)
        return result.returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def main(argv=None):
    set_language(cli_language(argv))
    parser = argparse.ArgumentParser(prog="coach watch", description=t('Bind to the currently signed-in local account and run one ARAM Mayhem collection and review cycle.'))
    parser.add_argument("--data-dir", type=Path, default=Path.home() / "Library/Application Support/aram-mayhem-coach/data", help=t('Local records directory'))
    parser.add_argument("--seed", type=Path, help=t('Optional: import your own anonymous export from collect_mayhem.'))
    parser.add_argument("--expected-name", help=t('Check the game name before first binding (without the tag). Renames work after binding.'))
    parser.add_argument("--offline", action="store_true", help=t('Process only the local database and optional seed.'))
    parser.add_argument("--no-notify", action="store_true")
    parser.add_argument("--language", "--lang", choices=("en", "zh"), help=t("Report and interface language"))
    args = parser.parse_args(argv)
    if args.expected_name is not None and not args.expected_name.strip():
        parser.error(t('--expected-name requires a nonempty game name.'))
    os.umask(0o077)
    root = args.data_dir.expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    with (root / ".watcher.lock").open("a+") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print(t('Another collection cycle is already running.'))
            return
        db = sqlite3.connect(root / "matches.sqlite3", timeout=8)
        try:
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("PRAGMA secure_delete=ON")
            db.executescript(SCHEMA)
            with db:
                if "listed" not in {row[1] for row in db.execute("PRAGMA table_info(pending)")}:
                    db.execute("ALTER TABLE pending ADD COLUMN listed INTEGER NOT NULL DEFAULT 0")
                if args.language:
                    db.execute("INSERT OR REPLACE INTO settings VALUES('language',?)", (args.language,))
                set_language(setting(db, "language", get_language()))
                setting(db, "installed_at", time.time())
                setting(db, "reference_salt", secrets.token_hex(32))
                if args.expected_name is not None and not db.execute("SELECT 1 FROM settings WHERE key='account_fingerprint'").fetchone():
                    check = ref_digest(db, "initial-name/" + args.expected_name.strip().casefold())
                    db.execute("INSERT OR REPLACE INTO settings VALUES('first_name_check',?)", (check,))
                db.execute("INSERT OR IGNORE INTO catalogs(catalog_key,catalog_json) VALUES('unknown',?)", (encoded(EMPTY),))
            imported = seed(db, args.seed) if args.seed else 0
            status, added = (t('Offline'), 0) if args.offline else poll(db)
            written = reports(db, root, args.no_notify, verify_files=args.offline)
            print(t('{0}. Imported {1} games, collected {2} new games, wrote {3} match reports.', status, imported, added, written))
        finally:
            db.close()


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, sqlite3.Error, KeyError, lcu.ReadError) as error:
        # Diagnostics contain only the exception class; no IDs, auth, or raw client text.
        sys.exit(t('Cycle incomplete ({0}). Check the data directory and seed file. The next cycle will retry.', type(error).__name__))
