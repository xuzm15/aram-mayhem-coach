"""Build a private, self-contained post-game report from a local match export."""
from collections import Counter
from datetime import datetime, timezone
from html import escape
from math import isfinite
from statistics import median


LABELS = {"champions": "英雄", "items": "装备", "augments": "海克斯", "spells": "召唤师技能"}
DAMAGE = "totalDamageDealtToChampions"
TAKEN = "totalDamageTaken"
TYPES = (("physicalDamageTaken", "物理"), ("magicalDamageTaken", "魔法"), ("trueDamageTaken", "真实"))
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
        return "未知"
    mapping = catalog.get(group, {})
    raw = mapping.get(str(key), mapping.get(key)) if isinstance(mapping, dict) else None
    return raw.strip() if isinstance(raw, str) and raw.strip() else f"{LABELS[group]} #{key}"


def gear(p, group):
    if group == "augments":
        vals = p.get("augmentSlots")
        if isinstance(vals, dict):
            vals = [v for k, v in sorted(vals.items(), key=lambda pair: positive(pair[0]) or 99999)]
    else:
        vals = p.get(group)
    return [positive(v) for v in vals if positive(v)] if isinstance(vals, list) else []


def listing(catalog, group, values):
    return "、".join(display(catalog, group, v) for v in values) if values else "未记录"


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
    return {True: "胜", False: "负", None: "胜负未知"}[earned_win(g, p)]


def team_section(g, p, catalog):
    allies, foes = teams(g, p)
    rows = []
    for side, team in (("我方", allies), ("敌方", foes)):
        for q in sorted(team, key=lambda v: num(v.get(DAMAGE)) if num(v.get(DAMAGE)) is not None else -1, reverse=True):
            name = display(catalog, "champions", q.get("championId"))
            rows.append((side, name + ("（你）" if q is p else ""), "/".join(fmt(num(q.get(k))) for k in ("kills","deaths","assists")),
                         fmt(num(q.get(DAMAGE))), pct(divide(num(q.get(DAMAGE)), total(team, DAMAGE))), fmt(num(q.get(TAKEN)))))
    if not rows:
        return "<p>未记录完整阵容。</p>"
    return line_table(("队伍", "英雄", "K/D/A", "对英雄伤害", "队内占比", "承伤"), rows)


def historical_section(g, p, same, all_prior, catalog, current):
    samples = same or all_prior
    if not samples:
        return "<p>当前档案中没有早于本局、可作对照的同队列同英雄完整对局。这次的分均伤害和参团率可作为下一局的起点。</p>"
    prefix = (f"优先使用同一版本的 {len(same)} 场，档案中此前共 {len(all_prior)} 场符合条件。"
              if same else f"没有同版本记录，下表采用此前 {len(all_prior)} 场的跨版本或版本未明记录。")
    if len(samples) < 5:
        prefix += " 样本不足 5 场，单局就可能改变中位数。"
    rows = []
    for key, label, show in (("dpm","每分钟伤害",fmt),("share","队伍伤害占比",pct),
                             ("kp","参团率",pct),("death10","每 10 分钟死亡",lambda v: fmt(v,1))):
        vals = [x[2][key] for x in samples if x[2][key] is not None]
        rows.append((label, show(current[key]), show(centered(vals)), len(vals)))
    parts = [f"<p>{text(prefix)}</p>", line_table(("指标","本局","本人历史中位数","历史有效场数"),rows)]
    choices = []
    for group, label in (("items","装备"),("augments","海克斯")):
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
        contrast = listing(catalog, group, exclusively_now[:2]) if exclusively_now else "其余组合也有变化"
        choices.append((label, display(catalog, group, value), f"{fmt(centered(picked))}（{len(picked)} 场）",
                        f"{fmt(centered(other))}（{len(other)} 场）" if other else "无对照", contrast))
    if choices:
        parts.append("<h3>你以前试过的搭配</h3><p>各取一个本局未带、在以往出场最多的选项。表中为历史分均伤害中位数；同时变化的队友、时长和其他选择也会影响结果。</p>")
        parts.append(line_table(("类型","历史选项","以往带了","以往未带","本局不同选择"), choices))
    else:
        parts.append("<p>已记录的选择中未找到可比较的不同终局装备或海克斯。</p>")
    return "".join(parts)


def guidance(g, p, m, same, all_prior, catalog):
    tips = []
    items, augs = gear(p, "items"), set(gear(p, "augments"))
    champ = ident(p, "championId")
    allies, foes = teams(g, p)
    if patch(g) == "16.23" and ident(g, "queueId") == 2400:
        if champ == 145:
            if {1113, 2103} <= augs and 3124 in items:
                tips.append("双远距强化奖励用技能从远处命中，羊刀需要连续普攻叠层。下次看见第二张远距强化时，先判断最近的敌人能否站在普攻范围内持续打。若只能远程消耗，可把下一笔预算优先用于满足 W 进化及法强；若队友能控住前排，再继续叠命中装。")
            elif 1029 in augs and any(i in items for i in (3115, 3153, 3124, 3302)):
                tips.append("幻影武器能让技能触发命中特效，同一目标有 1 秒冷却。纳什或破败等命中装因此能从技能命中获益。下次试着先接队友的控制打 W，再靠近普攻，把两段输出都打在安全目标上。")
            elif 3124 in items:
                tips.append("这套卡莎要靠连续普攻叠羊刀。开团前选定一个能持续打的最近目标，等主要控制交掉再用 R 换位；若这波没有普攻空间，就记录这一波作为下一次选远距强化的依据。")
        if champ == 81:
            if {3132, 1325} <= augs:
                tips.append("沉重王冠减移速，死亡会失去半数层数；玻璃大炮用最大生命换真伤。两项同时出现时，把 E 留给敌方第二段突进。下次已有王冠又遇强突进，可留鞋子，或在确有选项时优先选无生命代价的输出强化。")
            elif 3078 in items and 3042 in items:
                tips.append("三相与魔切能配合 Q 消耗。开团前先打能命中的前排，进身安全时在两次 Q 之间穿插普攻；记录一次 E 是为了补伤害还是躲突进，再决定下一件要伤害还是生存。")
        if champ == 154 and 3049 in augs and 1031 in items:
            tips.append(f"本局终装有 {items.count(1031)} 件锁子甲。装甲冲击让施法后的下次普攻从额外护甲获益。再买护甲散件前，先看最近两次死亡的伤害构成；遇到持续魔伤可先补魔抗，同时保留装备已有的护甲加成。")
        if champ == 203 and 3153 in items and 3036 in items:
            tips.append("破败和多米尼克给了你持续打前排的理由。试着站在队友控制覆盖范围内，把 Q 用于横向换角度；遇到压制或连续击退，先确认对手关键技能已交，再前移追击。")
    prior = same or all_prior
    if prior and m["kp"] is not None:
        participations = [row[2]["kp"] for row in prior if row[2]["kp"] is not None]
        base = centered(participations)
        if base is not None and m["kp"] < base:
            tips.append(f"本局参团率 {pct(m['kp'])}，低于你该英雄的历史中位数 {pct(base)}（{len(participations)} 场可比记录）。回看一波自己没参与的击杀，先确认当时是否在复活，再看当时的距离、守塔任务和进场风险。")
    known_foes = [q for q in foes if num(q.get(DAMAGE)) is not None]
    if len(known_foes) == 5:
        threat = max(known_foes, key=lambda q:q[DAMAGE])
        tname = display(catalog,"champions",threat.get("championId"))
        tfrac = divide(threat[DAMAGE], total(known_foes,DAMAGE))
        triple = [(num(p.get(k)), label) for k,label in TYPES]
        if all(val is not None for val,_ in triple) and num(p.get(TAKEN)):
            n, kind = max(triple, key=lambda x:x[0])
            share = divide(n, num(p.get(TAKEN)))
            plan = {"物理":"回看物理伤害来自普攻还是技能，再决定下一次能否从护甲或拉开普攻距离中获益。",
                    "魔法":"看死亡回顾能否靠站位躲掉主要魔法技能；若持续魔伤难躲，比较魔抗散件与下一件输出散件。",
                    "真实":"在死亡回顾确认真实伤害的触发方式，先试试能否拉开距离或打断连续命中。"}[kind]
            tips.append(f"敌方 {tname} 打出全队 {pct(tfrac)} 的英雄伤害。你承受的伤害中{kind}最多（{pct(share)}）。{plan}两项统计分别覆盖整场与全队，个人伤害来源可在死亡回顾里核对。")
        else:
            tips.append(f"敌方 {tname} 对英雄伤害为 {fmt(threat[DAMAGE])}。下一局遇到同英雄时，团前先确认其位置，选一个可以撤到队友身边的输出角度。")
    if (m["death10"] is not None and m["death10"] > 0) and len(tips) < 3:
        if m["rank"] is not None and m["rank"] <= 2:
            tips.append(f"你本局伤害排队内第 {m['rank']}，每 10 分钟死亡 {fmt(m['death10'],1)} 次。下一次优先复盘一次阵亡前的追击，看能否保留同样的第一轮伤害并活到第二轮。")
        elif m["takenShare"] is not None and m["share"] is not None and m["takenShare"] > m["share"]:
            tips.append(f"你承担队内 {pct(m['takenShare'])} 的承伤，打出 {pct(m['share'])} 的英雄伤害。回看一次自己先接触敌人的团战，观察队友在控制结束前能否跟上，再决定下一波先手或留技能保护队友。")
    if not tips:
        tips.append("选一波能看清双方位置的团战，记下自己第一轮摸到的目标、打完能否安全撤出。下一次同英雄沿用其余选择，只改一个装备或强化方向，再比较伤害与死亡。")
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
    killer = f"，击杀者为{display(catalog,'champions',foe.get('championId'))}" if foe else ""
    note = f"时间线中首次记录的阵亡发生在 {clock(first['timeMs']/1000)}{killer}。"
    counts = Counter(ident(e,"killerSlot") for e in events if ident(e,"killerSlot") in by_slot)
    if counts:
        slot, count = counts.most_common(1)[0]
        if count >= 2:
            name = display(catalog,"champions",by_slot[slot].get("championId"))
            times = sorted(e["timeMs"] for e in events if ident(e,"killerSlot") == slot)
            examples = "、".join(clock(ms/1000) for ms in times[:2])
            note += f"{name} 最后击杀你 {count} 次，可从 {examples} 前十秒开始对照其进场方式。"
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


def render_report(game, history, catalog):
    """Return UTF-8-compatible, offline HTML; no raw player identity or remote assets."""
    g = game if isinstance(game,dict) else {}
    catalog = catalog if isinstance(catalog,dict) else {}
    p = owner(g)
    name = display(catalog,"champions",p.get("championId")) if p else "未知英雄"
    result = outcome(g,p) if p else "胜负未知"
    title = f"{name} · 本局复盘"
    duration = num(g.get("durationSeconds"))
    start = moment(g)
    when = start.astimezone().strftime("%Y-%m-%d %H:%M %Z") if start else g.get("date") or "时间未知"
    body = [f"<header><div class='meta'>海克斯大乱斗 · {text(result)}</div><h1>{text(title)}</h1>"
            f"<div class='meta'>{text(when)} · 时长 {text(clock(duration))} · 客户端版本 {text(g.get('version') or '未记录')}</div></header>"]
    if not p:
        body.append("<p>这一局缺少可匹配本人的参赛位置，无法生成个人指标。</p>")
    else:
        m = metrics(g,p)
        kda = "/".join(fmt(num(p.get(k))) for k in ("kills","deaths","assists"))
        tiles = (("K/D/A",kda),("每分钟伤害",fmt(m["dpm"])),("队伍伤害占比",pct(m["share"])),("参团率",pct(m["kp"])),("每 10 分钟死亡",fmt(m["death10"],1)))
        body.append("<div class='metrics'>" + "".join(f"<div class='metric'><small>{text(k)}</small><b>{text(v)}</b></div>" for k,v in tiles) + "</div>")
        body.append(f"<p>对英雄伤害 {fmt(num(p.get(DAMAGE)))}，承伤 {fmt(num(p.get(TAKEN)))}，自我减伤 {fmt(num(p.get('damageSelfMitigated')))}，对敌控制时长 {fmt(num(p.get('timeCCingOthers')))} 秒。</p>")
        body.append("<h2>本局选择</h2>")
        for group, label in (("items","终局装备"),("augments","海克斯"),("spells","召唤师技能")):
            body.append(f"<p><b>{label}</b>　{text(listing(catalog,group,gear(p,group)))}</p>")
        if brief(g):
            body.append("<h2>短局记录</h2><p>这场触发了提前投降标记或用时不足 5 分钟，保留结算数据，跳过出装强弱、生存表现与常规场次的比较。</p>")
        else:
            same, all_prior = baseline(g,p,history)
            from gear_context import build_notes
            tips = guidance(g,p,m,same,all_prior,catalog)
            build_advice = build_notes(g, p, catalog)[:2]
            specialized_on_hit = (ident(p,"championId") in (145,203) and
                                  any(word in tips[0] for word in ("命中装", "羊刀", "破败")))
            if specialized_on_hit:
                build_advice = [s for s in build_advice if "攻击特效标签" not in s]
            if build_advice:
                body.append("<ul>" + "".join(f"<li>{text(note)}</li>" for note in build_advice) + "</ul>")
            body.append("<h2>下局可以试什么</h2><ul>" + "".join(f"<li>{text(t)}</li>" for t in tips) + "</ul>")
            body.append(timeline_line(g,catalog))
            body.append("<h2>此前的同英雄记录</h2>" + historical_section(g,p,same,all_prior,catalog,m))
        body.append("<h2>双方阵容与结算</h2>" + team_section(g,p,catalog))
        body.append("<footer>分均伤害取对英雄伤害除以对局分钟数。参团率取本人的击杀与助攻之和除以全队击杀。终局物品栏只显示结算时持有的装备。缺少字段时显示“—”。")
        if patch(g) == "16.23" and ident(g,"queueId") == 2400:
            body.append(' 强化机制可查阅<a href="https://www.leagueoflegends.com/zh-tw/news/game-updates/league-of-legends-patch-26-21-notes/">26.21 公告</a>、<a href="https://www.leagueoflegends.com/zh-tw/news/game-updates/league-of-legends-patch-26-22-notes/">26.22 公告</a>及<a href="https://raw.communitydragon.org/16.23/game/en_us/data/menu/en_us/lol.stringtable.json">16.23 游戏内词表</a>。')
        body.append("</footer>")
    return '<!doctype html><html lang="zh-CN"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>'+text(title)+"</title><style>"+STYLE+"</style></head><body><main>"+"".join(body)+"</main></body></html>"
