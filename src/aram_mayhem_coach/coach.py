"""Build a private, self-contained post-game report from a local match export."""
from .language import get_language, t, use_language

from collections import Counter
from datetime import datetime, timezone
from html import escape
from math import isfinite
from statistics import median


LABELS = {"champions": 'Champion', "items": 'Item', "augments": 'Augment', "spells": 'Summoner spells'}
DAMAGE = "totalDamageDealtToChampions"
TAKEN = "totalDamageTaken"
TYPES = (("physicalDamageTaken", 'physical'), ("magicalDamageTaken", 'magic'), ("trueDamageTaken", 'true'))
# Exclude trinkets, consumables, starting items and basic components from build comparisons.
COMPONENTS = {1001, 1004, 1006, 1011, 1018, 1026, 1027, 1028, 1029, 1031, 1033, 1036,
              1037, 1038, 1042, 1043, 1052, 1053, 1054, 1055, 1056, 1057, 1058, 1082,
              1083, 2003, 2010, 2031, 2033, 2055, 2138, 2139, 2140, 3070,
              3177, 3184, 3185, 3186, 3340, 3363, 3364, 220013}


def text(value):
    return escape(str(value), quote=True)


def num(value):
    return value if type(value) in (int, float) and isfinite(value) and value >= 0 else None


def positive(value):
    try:
        return int(value) if int(value) > 0 else None
    except (TypeError, ValueError, OverflowError):
        return None


def fmt(value, places=0):
    return "—" if value is None else f"{value:,.{places}f}"


def pct(value):
    return "—" if value is None else f"{value * 100:.1f}%"


def clock(value):
    if value is None:
        return "—"
    minutes, sec = divmod(int(value), 60)
    return f"{minutes}:{sec:02d}"


def divide(a, b):
    return a / b if a is not None and b else None


def centered(items):
    vals = [x for x in items if x is not None]
    return median(vals) if vals else None


def ident(p, key):
    return positive(p.get(key))


def people(g):
    rows = g.get("participants")
    return [p for p in rows if isinstance(p, dict)] if isinstance(rows, list) else []


def owner(g):
    slot = ident(g, "selfParticipantId")
    return next((p for p in people(g) if slot is not None and ident(p, "participantId") == slot), None)


def earned_win(g, p):
    if isinstance(p.get("win"), bool):
        return p["win"]
    tid = ident(p, "teamId")
    for team in g.get("teams") or []:
        if isinstance(team, dict) and tid is not None and ident(team, "teamId") == tid and isinstance(team.get("win"), bool):
            return team["win"]
    return None


def display(catalog, group, value):
    key = positive(value)
    if key is None:
        return t('Unknown')
    mapping = catalog.get(group, {})
    raw = mapping.get(str(key), mapping.get(key)) if isinstance(mapping, dict) else None
    return raw.strip() if isinstance(raw, str) and raw.strip() else f"{t(LABELS[group])} #{key}"


def gear(p, group):
    if group == "augments":
        vals = p.get("augmentSlots")
        if isinstance(vals, dict):
            vals = [v for k, v in sorted(vals.items(), key=lambda pair: positive(pair[0]) or 99999)]
    else:
        vals = p.get(group)
    return [positive(v) for v in vals if positive(v)] if isinstance(vals, list) else []


def listing(catalog, group, values):
    return t(", ").join(display(catalog, group, v) for v in values) if values else t('Not recorded')


def patch(g):
    parts = str(g.get("version", "")).split(".")
    return ".".join(parts[:2]) if len(parts) >= 2 and all(v.isdigit() for v in parts[:2]) else ""


def moment(g):
    try:
        dt = datetime.fromisoformat(str(g.get("startedAtLondon") or "").replace("Z", "+00:00"))
        return dt.astimezone(timezone.utc) if dt.tzinfo else None
    except (OverflowError, ValueError):
        return None


def brief(g):
    duration = num(g.get("durationSeconds"))
    return ((duration is not None and duration < 300)
            or any(p.get("gameEndedInEarlySurrender") is True for p in people(g)))


def teams(g, p):
    tid = ident(p, "teamId")
    if tid is None:
        return [], []
    rows = people(g)
    return ([q for q in rows if ident(q, "teamId") == tid],
            [q for q in rows if ident(q, "teamId") not in (None, tid)])


def total(team, key):
    if len(team) != 5:
        return None
    values = [num(x.get(key)) for x in team]
    return sum(values) if all(v is not None for v in values) else None


def metrics(g, p):
    duration = num(g.get("durationSeconds"))
    minutes = duration / 60 if duration else None
    dmg = num(p.get(DAMAGE))
    deaths = num(p.get("deaths"))
    kills, assists = num(p.get("kills")), num(p.get("assists"))
    allies, _ = teams(g, p)
    tdmg = total(allies, DAMAGE)
    return {
        "dpm": divide(dmg, minutes),
        "share": divide(dmg, tdmg),
        "death10": divide(10 * deaths, minutes) if deaths is not None else None,
        "kp": divide(kills + assists, total(allies, "kills")) if None not in (kills, assists) else None,
        "takenShare": divide(num(p.get(TAKEN)), total(allies, TAKEN)),
        "rank": 1 + sum(x[DAMAGE] > dmg for x in allies) if tdmg and dmg is not None else None,
    }


def baseline(g, p, history):
    result, seen = [], set()
    stamp, champ, queue = moment(g), ident(p, "championId"), ident(g, "queueId")
    if not (stamp and champ and queue):
        return [], []
    for past in history or []:
        if not isinstance(past, dict) or ident(past, "queueId") != queue:
            continue
        other = owner(past)
        previous = moment(past)
        if not other or ident(other, "championId") != champ or not previous or previous >= stamp or previous in seen:
            continue
        if brief(past) or not num(past.get("durationSeconds")):
            continue
        seen.add(previous)
        result.append((past, other, metrics(past, other)))
    result.sort(key=lambda row: moment(row[0]), reverse=True)
    same = [row for row in result if patch(g) and patch(g) == patch(row[0])]
    return same, result


def line_table(headers, rows):
    cells = "".join(f"<th>{text(v)}</th>" for v in headers)
    body = "".join("<tr>" + "".join(f"<td>{text(v)}</td>" for v in row) + "</tr>" for row in rows)
    return f'<div class="scroll"><table><thead><tr>{cells}</tr></thead><tbody>{body}</tbody></table></div>'


def outcome(g, p):
    return {True: t('Win'), False: t('Loss'), None: t('Result unknown')}[earned_win(g, p)]


def team_section(g, p, catalog):
    allies, foes = teams(g, p)
    rows = []
    for side, team in ((t('Allies'), allies), (t('Opponents'), foes)):
        for q in sorted(team, key=lambda v: num(v.get(DAMAGE)) if num(v.get(DAMAGE)) is not None else -1, reverse=True):
            name = display(catalog, "champions", q.get("championId"))
            rows.append((side, name + (t(' (you)') if q is p else ""), "/".join(fmt(num(q.get(k))) for k in ("kills","deaths","assists")),
                         fmt(num(q.get(DAMAGE))), pct(divide(num(q.get(DAMAGE)), total(team, DAMAGE))), fmt(num(q.get(TAKEN)))))
    if not rows:
        return t('<p>No roster was recorded.</p>')
    return line_table((t('Team'), t('Champion'), "K/D/A", t('Champion damage'), t('Team damage share'), t('Damage taken')), rows)


def historical_section(g, p, same, all_prior, catalog, current):
    samples = same or all_prior
    if not samples:
        return t('<p>No earlier full-length game on this champion in the same queue is available. Use this game’s damage per minute and kill participation as your first reference.</p>')
    prefix = (t('Using {0} same-patch games from {1} eligible earlier games.', len(same), len(all_prior))
              if same else t('No same-patch game is available. The table uses {0} earlier games from other or unknown patches.', len(all_prior)))
    if len(samples) < 5:
        prefix += t(' Fewer than five games are available. A single game can shift the median.')
    rows = []
    for key, label, show in (("dpm",t('Damage per minute'),fmt),("share",t('Team damage share'),pct),
                             ("kp",t('Kill participation'),pct),("death10",t('Deaths per 10 min'),lambda v: fmt(v,1))):
        vals = [x[2][key] for x in samples if x[2][key] is not None]
        rows.append((label, show(current[key]), show(centered(vals)), len(vals)))
    parts = [f"<p>{text(prefix)}</p>", line_table((t('Metric'),t('This game'),t('Your previous median'),t('Games with data')),rows)]
    choices = []
    for group, label in (("items",t('Item')),("augments",t('Augment'))):
        current_ids = set(gear(p, group))
        if not current_ids:
            continue
        variants = Counter()
        for _, player, _ in samples:
            for value in set(gear(player, group)) - current_ids:
                if group != "items" or (value not in COMPONENTS and value >= 2000):
                    variants[value] += 1
        if not variants:
            continue
        value = min(variants, key=lambda i: (-variants[i], i))
        picked, other = [], []
        for _, player, m in samples:
            if m["dpm"] is not None and gear(player,group):
                (picked if value in gear(player,group) else other).append(m["dpm"])
        if not picked:
            continue
        different = set(i for i in current_ids if group != "items" or (i not in COMPONENTS and i >= 2000))
        historical_sets = [set(gear(player, group)) for _, player, _ in samples if value in gear(player, group)]
        exclusively_now = sorted(i for i in different if all(i not in previous for previous in historical_sets))
        contrast = listing(catalog, group, exclusively_now[:2]) if exclusively_now else t('Other choices also varied')
        choices.append((label, display(catalog, group, value), t('{0} (n = {1})', fmt(centered(picked)), len(picked)),
                        t('{0} (n = {1})', fmt(centered(other)), len(other)) if other else t('No comparison'), contrast))
    if choices:
        parts.append(t('<h3>Builds you have tried</h3><p>For each category, the table shows the most common past choice you did not take this game. Values are median champion damage per minute. Match length, teammates and other choices can also change that number.</p>'))
        parts.append(line_table((t('Type'),t('Previous choice'),t('With it'),t('Without it'),t('Different choices this game')), choices))
    else:
        parts.append(t('<p>No alternative final item or augment with comparable past data was recorded.</p>'))
    return "".join(parts)


def guidance(g, p, m, same, all_prior, catalog):
    tips = []
    items, augs = gear(p, "items"), set(gear(p, "augments"))
    champ = ident(p, "championId")
    allies, foes = teams(g, p)
    if patch(g) == "16.23" and ident(g, "queueId") == 2400:
        if champ == 145:
            if {1113, 2103} <= augs and 3124 in items:
                tips.append(t('Both range augments reward long-range ability hits. Guinsoo’s Rageblade needs repeated basic attacks. Before taking the second range augment, identify a target you can safely keep attacking. If you can only poke, consider AP toward your W evolution. If your team can pin down the frontline, on-hit items have a target.'))
            elif 1029 in augs and any(i in items for i in (3115, 3153, 3124, 3302)):
                tips.append(t('Ethereal Weapon lets abilities trigger on-hit effects, with a one-second cooldown per target. Nashor’s Tooth or Blade of the Ruined King can therefore contribute on a spell hit. Try landing W on an ally’s crowd control, then move into attack range if that same target is safe.'))
            elif 3124 in items:
                tips.append(t('Kai’Sa needs repeated attacks to stack Rageblade. Before the fight, pick the nearest target you can keep hitting. Hold R until the main enemy crowd control is spent. If no target stays in range, remember that fight when the next range augment appears.'))
        if champ == 81:
            if {3132, 1325} <= augs:
                tips.append(t('Heavy Is the Crown reduces movement speed and loses half its stacks on death. Glass Cannon trades maximum health for true damage. With both active, hold E for the second enemy gap closer. Against repeated dives, keep boots or take an offered damage augment without a health cost.'))
            elif 3078 in items and 3042 in items:
                tips.append(t('Trinity Force and Muramana both support Q poke. Hit the frontline you can reach, then weave an attack between Q casts when it is safe. Review whether your E added damage or escaped a dive before deciding between another damage item and a defensive purchase.'))
        if champ == 154 and 3049 in augs and 1031 in items:
            tips.append(t('You finished with {0} Chain Vest(s). Armored Impact rewards bonus armor on the attack after an ability. Before another vest, check your last two death recaps. If sustained magic damage is getting through, consider a magic-resistance component while keeping your existing armor scaling.', items.count(1031)))
        if champ == 203 and 3153 in items and 3036 in items:
            tips.append(t('Blade of the Ruined King and Lord Dominik’s Regards give you a reason to keep hitting the frontline. Stay within your allies’ control range and use Q to change your angle. When facing suppression or repeated knockbacks, wait for those spells before chasing.'))
    prior = same or all_prior
    if prior and m["kp"] is not None:
        participations = [row[2]["kp"] for row in prior if row[2]["kp"] is not None]
        base = centered(participations)
        if base is not None and m["kp"] < base:
            tips.append(t('Your kill participation was {0}, below your {1} median on this champion across {2} comparable games. Pick a kill you missed. Were you respawning, defending a tower, out of range, or unable to enter safely?', pct(m['kp']), pct(base), len(participations)))
    known_foes = [q for q in foes if num(q.get(DAMAGE)) is not None]
    if len(known_foes) == 5:
        threat = max(known_foes, key=lambda q:q[DAMAGE])
        tname = display(catalog,"champions",threat.get("championId"))
        tfrac = divide(threat[DAMAGE], total(known_foes,DAMAGE))
        triple = [(num(p.get(k)), label) for k,label in TYPES]
        if all(val is not None for val,_ in triple) and num(p.get(TAKEN)):
            n, kind = max(triple, key=lambda x:x[0])
            share = divide(n, num(p.get(TAKEN)))
            plan = {'physical':t('Check whether the physical damage came from attacks or abilities before choosing between armor and staying outside attack range.'),
                    'magic':t('Check whether you could sidestep the main magic damage. If it was sustained and hard to avoid, compare a magic-resistance component with your next offensive component.'),
                    'true':t('Check how the true damage was triggered. Try breaking the sequence of hits or increasing the distance.')}[kind]
            tips.append(t('Enemy {0} dealt {1} of their team’s champion damage. Your largest incoming damage type was {2} ({3}). {4} Check the death recap for who actually damaged you.', tname, pct(tfrac), t(kind), pct(share), plan))
        else:
            tips.append(t('Enemy {0} dealt {1} champion damage. Against that champion again, locate them before the fight and choose an angle with a route back to your team.', tname, fmt(threat[DAMAGE])))
    if (m["death10"] is not None and m["death10"] > 0) and len(tips) < 3:
        if m["rank"] is not None and m["rank"] <= 2:
            tips.append(t('You ranked #{0} on your team for damage and died {1} times per 10 minutes. Review a chase that ended in your death. Could you keep the first rotation’s damage and survive for the next?', m['rank'], fmt(m['death10'],1)))
        elif m["takenShare"] is not None and m["share"] is not None and m["takenShare"] > m["share"]:
            tips.append(t('You took {0} of your team’s damage and dealt {1} of its champion damage. Review one fight where you made first contact. Could an ally follow up before your control ended? Use that timing to choose between engaging and saving your control for peel.', pct(m['takenShare']), pct(m['share'])))
    if not tips:
        tips.append(t('Choose one fight where you can see both teams. Note the first target you reached and whether you could leave safely. Next time on this champion, change one item or augment direction and compare damage and deaths.'))
    return tips


def timeline_line(g, catalog):
    raw = g.get("selfTimeline")
    if not isinstance(raw,dict):
        return ""
    by_slot = {ident(p,"participantId"):p for p in people(g)}
    events = [e for e in raw.get("events") or [] if isinstance(e,dict) and e.get("type")=="SELF_DEATH" and num(e.get("timeMs")) is not None]
    if not events:
        return ""
    first = min(events,key=lambda e:e["timeMs"])
    foe = by_slot.get(ident(first,"killerSlot"))
    killer = t(', killed by {0}', display(catalog,'champions',foe.get('championId'))) if foe else ""
    note = t('Your first recorded death was at {0}{1}.', clock(first['timeMs']/1000), killer)
    counts = Counter(ident(e,"killerSlot") for e in events if ident(e,"killerSlot") in by_slot)
    if counts:
        slot, count = counts.most_common(1)[0]
        if count >= 2:
            name = display(catalog,"champions",by_slot[slot].get("championId"))
            times = sorted(e["timeMs"] for e in events if ident(e,"killerSlot") == slot)
            examples = t(", ").join(clock(ms/1000) for ms in times[:2])
            note += t(' {0} landed the final hit on you {1} times. Watch the ten seconds before {2} to compare how they reached you.', name, count, examples)
    return f"<p>{text(note)}</p>"


STYLE = """
:root{color-scheme:light;--navy:#15384a;--ink:#162d38;--muted:#50616a;--paper:#fbfaf6;--line:#d5dcd9}
*{box-sizing:border-box}body{margin:0;background:var(--paper);color:var(--ink);font:16px/1.65 system-ui,-apple-system,'PingFang SC',sans-serif}
main{max-width:980px;padding:38px 28px 60px;margin:auto}header{border-top:6px solid var(--navy);padding:22px 0 12px}
h1,h2,h3{line-height:1.3}h1{font-size:clamp(26px,4vw,40px);margin:8px 0 10px}h2{font-size:23px;margin:30px 0 12px}
h3{font-size:17px;margin:20px 0 7px}.meta,small{color:var(--muted)}.metrics{display:grid;grid-template-columns:repeat(auto-fit,minmax(125px,1fr));gap:1px;background:var(--line);border:1px solid var(--line);margin:14px 0 18px}
.metric{background:white;padding:14px}.metric b{display:block;color:var(--navy);font-size:24px}.scroll{overflow:auto}table{border-collapse:collapse;width:100%;font-size:14px;font-variant-numeric:tabular-nums}
td,th{padding:9px 12px;text-align:left;border-bottom:1px solid var(--line);white-space:nowrap}th{background:#e8efeb}li{margin:.7em 0}p{margin:.6em 0}
footer{margin-top:30px;color:var(--muted);font-size:13px}a{color:#17605d}@media(max-width:600px){main{padding:18px 16px 40px}}@media print{body{background:white}main{padding:0}.scroll{overflow:visible}h2,h3{break-after:avoid}td,th{white-space:normal}}
"""


def render_report(game, history, catalog, language=None):
    """Render a self-contained report in English or Chinese."""
    with use_language(language or get_language()):
        return _render_report(game, history, catalog)


def _render_report(game, history, catalog):
    """Return UTF-8-compatible, offline HTML; no raw player identity or remote assets."""
    g = game if isinstance(game,dict) else {}
    catalog = catalog if isinstance(catalog,dict) else {}
    p = owner(g)
    name = display(catalog,"champions",p.get("championId")) if p else t('Unknown champion')
    result = outcome(g,p) if p else t('Result unknown')
    title = t('{0} · Match review', name)
    duration = num(g.get("durationSeconds"))
    start = moment(g)
    when = start.astimezone().strftime("%Y-%m-%d %H:%M %Z") if start else g.get("date") or t('Time unknown')
    body = [t("<header><div class='meta'>ARAM Mayhem · {0}</div><h1>{1}</h1><div class='meta'>{2} · Duration {3} · Game build {4}</div></header>", text(result), text(title), text(when), text(clock(duration)), text(g.get('version') or t('Not recorded')))]
    if not p:
        body.append(t('<p>Your participant slot could not be verified. Personal metrics are unavailable for this game.</p>'))
    else:
        m = metrics(g,p)
        kda = "/".join(fmt(num(p.get(k))) for k in ("kills","deaths","assists"))
        tiles = (("K/D/A",kda),(t('Damage per minute'),fmt(m["dpm"])),(t('Team damage share'),pct(m["share"])),(t('Kill participation'),pct(m["kp"])),(t('Deaths per 10 min'),fmt(m["death10"],1)))
        body.append("<div class='metrics'>" + "".join(f"<div class='metric'><small>{text(k)}</small><b>{text(v)}</b></div>" for k,v in tiles) + "</div>")
        body.append(t('<p>Champion damage {0} · Damage taken {1} · Self-mitigated damage {2} · Crowd control on opponents {3}s.</p>', fmt(num(p.get(DAMAGE))), fmt(num(p.get(TAKEN))), fmt(num(p.get('damageSelfMitigated'))), fmt(num(p.get('timeCCingOthers')))))
        body.append(t('<h2>Your choices</h2>'))
        for group, label in (("items",t('Final items')),("augments",t('Augment')),("spells",t('Summoner spells'))):
            body.append(f"<p><b>{label}</b>　{text(listing(catalog,group,gear(p,group)))}</p>")
        if brief(g):
            body.append(t('<h2>Short game</h2><p>This game ended in an early surrender or lasted under five minutes. Its scoreboard is shown. Build and survival comparisons use full-length games.</p>'))
        else:
            same, all_prior = baseline(g,p,history)
            from .gear_context import build_notes
            tips = guidance(g,p,m,same,all_prior,catalog)

            items = set(gear(p, "items"))
            augments = set(gear(p, "augments"))
            champ = ident(p, "championId")
            specific_on_hit = patch(g) == "16.23" and ident(g, "queueId") == 2400 and (
                (champ == 145 and (3124 in items or (1029 in augments and items.intersection({3115, 3153, 3302}))))
                or (champ == 203 and {3153, 3036} <= items))
            build_advice = build_notes(g, p, catalog, include_on_hit=not specific_on_hit)
            if build_advice:
                body.append("<ul>" + "".join(f"<li>{text(note)}</li>" for note in build_advice) + "</ul>")
            body.append(t('<h2>What to try next game</h2><ul>') + "".join(f"<li>{text(t)}</li>" for t in tips) + "</ul>")
            body.append(timeline_line(g,catalog))
            body.append(t('<h2>Your earlier games on this champion</h2>') + historical_section(g,p,same,all_prior,catalog,m))
        body.append(t('<h2>Teams and scoreboard</h2>') + team_section(g,p,catalog))
        body.append(t('<footer>Damage per minute uses champion damage and game duration. Kill participation is (kills + assists) divided by team kills. Final items show the inventory at game end. Missing values appear as “—”.'))
        if patch(g) == "16.23" and ident(g,"queueId") == 2400:
            body.append(t(' For these augment interactions, see <a href="https://www.leagueoflegends.com/en-us/news/game-updates/league-of-legends-patch-26-21-notes/">patch 26.21</a>, <a href="https://www.leagueoflegends.com/en-us/news/game-updates/league-of-legends-patch-26-22-notes/">patch 26.22</a>, and the <a href="https://raw.communitydragon.org/16.23/game/en_us/data/menu/en_us/lol.stringtable.json">16.23 game strings</a>.'))
        body.append("</footer>")
    return '<!doctype html><html lang="'+('en' if get_language()=='en' else 'zh-CN')+'"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>'+text(title)+"</title><style>"+STYLE+"</style></head><body><main>"+"".join(body)+"</main></body></html>"
