"""What stands out in a game in progress (KJ, 2026-12-28, thread "Build richer live game pages": "points of intrigue in
the game as it happens"). Reads the live game's plays (and, once a period is over, its shifts) against
data/models/live_ref.json (pipeline/live/reference.py) and returns the live file's `notes` block:

- `pace`: both teams' running totals (shots on goal, attempts, expected goals, goals, hits, penalties, the gap in
  shots on goal) placed among every game of this season and last at the same minute of regulation.
- `teams`: each side's shots on goal and expected goals against what it usually makes against this opponent, given
  how long it has spent ahead, tied and behind tonight (trailing teams shoot more).
- `faceoffs`: each taker's draws won against the wins the faceoff model expected in his draws (his rating, his
  opponent's, the zone, manpower and which side of the dot each was on: metrics/faceoffs.py).
- `shooters`: each skater's shots on goal against his usual pace for the ice time he has had (from the shifts through
  the last finished period, his usual ice time a game after that).
- `goalies`: shots, saves, expected goals against and goals saved above expected so far.
- `lines` (once a period's shifts are in): tonight’s forward lines and defense pairs at 5-on-5, each against the club's
  usual lines: usual, blended (two of three from a usual line), rare or new this season, how much it has been out
  against its usual pace, and its offensive- and defensive-zone faceoffs against its usual share; usual lines that
  have been kept apart.
- `items`: plain sentences for the "What stands out" card, strongest first. Rule-based, every one from a number above.

Never a win chance.
"""
import math

from scipy import stats

MIN_MINUTE = 8  # no league comparisons before eight minutes have been played
PCT_FLAG = 92  # "more than in 92% of games at this point"


def _pct(table: list[float], v: float, qs: list[int]) -> float:
    """Where v sits among the games (0-100), from the 21 quantiles: halfway between the quantiles it passes and the ones above it."""
    below = [q for q, t in zip(qs, table) if t < v]
    above = [q for q, t in zip(qs, table) if t > v]
    lo = max(below) if below else 0
    hi = min(above) if above else 100
    return (lo + hi) / 2


def _ord(n: int) -> str:
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def _clock(sec: float) -> str:
    sec = int(round(sec))
    return f"{sec // 60}:{sec % 60:02d}"


def _thru(sec: int) -> str:
    """'through 31 minutes', 'through two periods' at a period's end."""
    if sec % 1200 == 0 and 0 < sec <= 3600:
        return {1200: "through one period", 2400: "through two periods", 3600: "through regulation"}[sec]
    return f"through {sec // 60} minutes"


WORDS = {"sog": ("shot on goal", "shots on goal"), "att": ("shot attempt", "shot attempts"), "xg": ("expected goals", "expected goals"),
         "goals": ("goal", "goals"), "hits": ("hit", "hits"), "pens": ("penalty", "penalties")}


def pace(events: list[dict], xg: dict, sec: int, ref: dict) -> list[dict]:
    m = ref.get("minutes") or {}
    if not m or sec < 60:
        return []
    upto = min(sec, 3600)
    minute = upto // 60 - 1
    reg = [e for e in events if e["sec"] < upto and e["period"] <= 3]
    unb = {"shot-on-goal", "missed-shot", "goal"}
    sog_h = sum(1 for e in reg if e["type"] in ("shot-on-goal", "goal") and e["is_home"])
    v = {
        "sog": sum(1 for e in reg if e["type"] in ("shot-on-goal", "goal")),
        "att": sum(1 for e in reg if e["type"] in unb or (e["type"] == "blocked-shot" and e.get("reason") != "teammate-blocked")),
        "xg": round(sum(xg.get(e["event_id"], 0.0) for e in reg if e["type"] in unb), 2),
        "goals": sum(1 for e in reg if e["type"] == "goal"),
        "hits": sum(1 for e in reg if e["type"] == "hit"),
        "pens": sum(1 for e in reg if e["type"] == "penalty"),
    }
    v["gap"] = abs(2 * sog_h - v["sog"])
    out = []
    for k, val in v.items():
        t = m[k][minute]
        out.append({"k": k, "v": val, "pct": round(_pct(t, val, m["q"])), "med": t[10], "lo": t[2], "hi": t[18], "at": upto})
    return out


def _segments(events: list[dict], sec: int) -> list[tuple[int, int, int]]:
    """(start, end, home lead) stretches of the game so far."""
    out, t0, lead = [], 0, 0
    for e in sorted((e for e in events if e["type"] == "goal" and e["is_home"] is not None), key=lambda e: e["sec"]):
        out.append((t0, e["sec"], lead))
        t0, lead = e["sec"], lead + (1 if e["is_home"] else -1)
    out.append((t0, sec, lead))
    return [s for s in out if s[1] > s[0]]


def teams(events: list[dict], xg: dict, sec: int, ref: dict, abbr: tuple[str, str]) -> list[dict]:
    T, eff = ref.get("teams") or {}, ref.get("score") or {}
    lg = T.get("league")
    if not lg or abbr[0] not in T or abbr[1] not in T:
        return []
    segs = _segments(events, sec)
    out = []
    for h in (0, 1):
        me, opp = T[abbr[h]], T[abbr[1 - h]]
        base_s = me["sf60"] * opp["sa60"] / lg["sf60"]
        base_x = me["xgf60"] * opp["xga60"] / lg["xg60"]
        exp_s = exp_x = 0.0
        for a, b, lead in segs:
            mine = max(-3, min(3, lead if h else -lead))
            f = eff.get(str(mine), [1.0, 1.0])
            exp_s += (b - a) / 3600 * base_s * f[0]
            exp_x += (b - a) / 3600 * base_x * f[1]
        sog = sum(1 for e in events if e["type"] in ("shot-on-goal", "goal") and e["is_home"] == bool(h))
        x = sum(xg.get(e["event_id"], 0.0) for e in events if e["type"] in ("shot-on-goal", "missed-shot", "goal") and e["is_home"] == bool(h))
        out.append({"h": h, "sog": sog, "sog_x": round(exp_s, 1), "xg": round(x, 2), "xg_x": round(exp_x, 2),
                    "lo": round(float(stats.poisson.cdf(sog, exp_s)), 3) if exp_s else None,
                    "hi": round(float(stats.poisson.sf(sog - 1, exp_s)), 3) if exp_s else None})
    return out


def faceoffs(events: list[dict], ref: dict) -> list[dict]:
    fo = ref.get("faceoffs") or {}
    P = ref.get("players") or {}
    if not fo:
        return []
    ctx, b, mu, hand = fo["ctx"], fo["b"], fo["mu"], fo["hand"]
    skill = lambda p: (P.get(str(p)) or [None] * 5)[4]
    acc: dict[int, dict] = {}
    for e in events:
        if e["type"] != "faceoff" or e["is_home"] is None or e["p1"] is None or e["p2"] is None:
            continue
        home_won = bool(e["is_home"])
        hp, ap = (e["p1"], e["p2"]) if home_won else (e["p2"], e["p1"])
        x, y = e.get("x_norm"), e.get("y_norm")
        hx, hy = (x, y) if home_won else ((-x if x is not None else None), (-y if y is not None else None))
        dot = None if hx is None else ("C" if abs(hx) < 10 and abs(hy) < 10 else ("L" if hy > 0 else "R"))
        hz = e["zone"] if home_won else {"O": "D", "D": "O"}.get(e["zone"], e["zone"])
        code = e["situation_code"] or "1551"
        goalies = code[0] == "1" and code[3] == "1"
        pp = goalies and int(code[2]) > int(code[1])
        pk = goalies and int(code[2]) < int(code[1])
        hs = 0 if dot not in ("L", "R") or hand.get(str(hp)) is None else (1 if hand[str(hp)] == dot else -1)
        adot = {"L": "R", "R": "L"}.get(dot)
        as_ = 0 if dot not in ("L", "R") or hand.get(str(ap)) is None else (1 if hand[str(ap)] == adot else -1)
        side = (hs == 1) - (as_ == 1)
        sh, sa = skill(hp), skill(ap)
        z = b + ctx[0] * pp + ctx[1] * pk + ctx[2] * (hz == "O") + ctx[3] * (hz == "D") + ctx[4] * side + (mu if sh is None else sh) - (mu if sa is None else sa)
        p_home = 1 / (1 + math.exp(-z))
        for pid, h, won, p, s in ((hp, 1, home_won, p_home, hs), (ap, 0, not home_won, 1 - p_home, as_)):
            r = acc.setdefault(pid, {"id": pid, "h": h, "n": 0, "won": 0, "xw": 0.0, "sn": 0, "sw": 0, "rated": skill(pid) is not None})
            r["n"] += 1
            r["won"] += int(won)
            r["xw"] += p
            if s == 1:
                r["sn"] += 1
                r["sw"] += int(won)
    out = []
    for r in acc.values():
        r["xw"] = round(r["xw"], 2)
        r["lo"] = round(_binom_lo(r["won"], r["n"], r["xw"] / r["n"]), 3)
        r["hi"] = round(_binom_hi(r["won"], r["n"], r["xw"] / r["n"]), 3)
        out.append(r)
    return sorted(out, key=lambda r: (-r["n"], r["id"]))


def _binom_lo(k, n, p):
    return float(stats.binom.cdf(k, n, p)) if n else 1.0


def _binom_hi(k, n, p):
    return float(stats.binom.sf(k - 1, n, p)) if n else 1.0


def shooters(events: list[dict], sec: int, ref: dict, roster: dict[int, int], toi: dict[int, int] | None, thru_sec: int) -> list[dict]:
    P = ref.get("players") or {}
    sog: dict[int, int] = {}
    for e in events:
        if e["type"] in ("shot-on-goal", "goal") and e["p1"] is not None:
            sog[e["p1"]] = sog.get(e["p1"], 0) + 1
    out = []
    played = sec if not toi else max(0, sec - thru_sec)
    for pid, h in roster.items():
        p = P.get(str(pid))
        if not p:
            continue
        rate, toi_pg = p[0], p[1]
        if toi is not None and pid not in toi:
            continue  # not in tonight’s shifts: did not play through the last finished period
        est = (toi or {}).get(pid, 0) + toi_pg * played / 3600
        x = rate * est / 3600
        n = sog.get(pid, 0)
        out.append({"id": pid, "h": h, "sog": n, "x": round(x, 2), "toi": (toi or {}).get(pid),
                    "lo": round(float(stats.poisson.cdf(n, x)), 3) if x else 1.0, "hi": round(float(stats.poisson.sf(n - 1, x)), 3) if x else 1.0})
    return sorted(out, key=lambda r: (-r["sog"], -r["x"]))


def goalies(events: list[dict], xg: dict) -> list[dict]:
    acc: dict[int, dict] = {}
    for e in events:
        if e["type"] not in ("shot-on-goal", "missed-shot", "goal") or e["is_home"] is None or not e.get("goalie_id"):
            continue
        r = acc.setdefault(e["goalie_id"], {"id": e["goalie_id"], "h": int(not e["is_home"]), "sa": 0, "ga": 0, "xga": 0.0})
        if e["type"] != "missed-shot":
            r["sa"] += 1
        r["ga"] += int(e["type"] == "goal")
        r["xga"] += xg.get(e["event_id"], 0.0)
    for r in acc.values():
        r["xga"] = round(r["xga"], 2)
        r["gsax"] = round(r["xga"] - r["ga"], 2)
    return list(acc.values())


def _shared(a: set, b: set) -> int:
    return len(a & b)


def lines(units, ref: dict, abbr: tuple[str, str], dressed: dict[int, set[int]], thru_sec: int, periods: int = 0, final: bool = False) -> dict:
    """Tonight's lines and pairs against each club's usual ones (`units`: shifts.units through the last finished period)."""
    from pipeline.metrics.units import _pick
    L = ref.get("lines") or {}
    out = {"thru": thru_sec, "periods": periods, "final": final, "teams": []}
    for h in (0, 1):
        lu = L.get(abbr[h]) or {}
        usual = lu.get("usual") or []
        seen = lu.get("units") or {}
        team_gp = lu.get("gp", 0)
        mine = units.filter(units["h"] == h) if units.height else units
        entry = {"h": h, "groups": [], "apart": []}
        frac = thru_sec / 3600
        used_labels = set()
        for kind, count, tag in (("F", 4, "L"), ("D", 3, "P")):
            pool = mine.filter(mine["kind"] == kind) if mine.height else mine
            chosen = _pick(pool, count) if pool.height else []
            usual_k = [u for u in usual if u["label"].startswith(tag)]
            for u in chosen:
                ids = set(map(int, u["unit"].split("-")))
                exact = next((x for x in usual_k if set(map(int, x["unit"].split("-"))) == ids), None)
                part = None if exact else max(usual_k, key=lambda x: _shared(ids, set(map(int, x["unit"].split("-")))), default=None)
                near = part if part and kind == "F" and _shared(ids, set(map(int, part["unit"].split("-")))) == 2 else None
                past = seen.get(u["unit"])
                gp = past[0] if past else 0
                g = {"kind": kind, "ids": sorted(ids), "sec": round(u["sec"]), "cf": u["cf"], "ca": u["ca"], "xgf": round(u["xgf"], 2), "xga": round(u["xga"], 2),
                     "gf": u["gf"], "ga": u["ga"], "oz": u["oz"], "dz": u["dz"], "gp": gp, "team_gp": team_gp,
                     "usual": exact["label"] if exact else None, "near": near["label"] if near else None}
                if near:
                    nids = set(map(int, near["unit"].split("-")))
                    g["in"] = sorted(ids - nids)
                    g["out"] = sorted(nids - ids)
                base = exact or None
                if base and base.get("sec_pg"):
                    g["pace"] = round(u["sec"] / (base["sec_pg"] * frac), 2) if frac else None
                # usual share of offensive-zone faceoffs: the group's own (20+ such draws), else its players' average
                oz_u = None
                if past and past[2] + past[3] >= 20:
                    oz_u = past[2] / (past[2] + past[3])
                else:
                    po = [ref["lines"]["players_oz"].get(str(p)) for p in ids]
                    po = [x for x in po if x]
                    if po:
                        oz_u = sum(x[0] for x in po) / sum(x[0] + x[1] for x in po)
                g["oz_usual"] = None if oz_u is None else round(oz_u, 3)
                n = u["oz"] + u["dz"]
                if oz_u is not None and n:
                    g["oz_lo"] = round(_binom_lo(u["oz"], n, oz_u), 3)
                    g["oz_hi"] = round(_binom_hi(u["oz"], n, oz_u), 3)
                if past:
                    g["usual_xgf60"] = round(past[4] / past[1] * 3600, 2) if past[1] else None
                    g["usual_xga60"] = round(past[5] / past[1] * 3600, 2) if past[1] else None
                    g["usual_sec"] = past[1]
                entry["groups"].append(g)
                if exact:
                    used_labels.add(exact["label"])
            # label tonight’s groups: a usual line's own label when it is that line (or two of its three forwards), the
            # rest numbered after them by time together
            free = [f"{tag}{i}" for i in range(1, count + 1)]
            for g in entry["groups"]:
                if g["kind"] == kind and (g["usual"] or g.get("near")) and (g["usual"] or g["near"]) in free:
                    g["label"] = g["usual"] or g["near"]
                    free.remove(g["label"])
            for g in entry["groups"]:
                if g["kind"] == kind and "label" not in g and free:
                    g["label"] = free.pop(0)
            # usual lines kept apart: every player dressed, but together well under their usual time
            for x in usual_k:
                ids = set(map(int, x["unit"].split("-")))
                if not ids <= dressed.get(h, set()) or not x.get("sec_pg") or not frac:
                    continue
                row = mine.filter(mine["unit"] == x["unit"]) if mine.height else mine
                together = float(row["sec"].sum()) if row.height else 0.0
                expected = x["sec_pg"] * frac
                if expected >= 240 and together < 0.3 * expected:
                    entry["apart"].append({"label": x["label"], "ids": sorted(ids), "sec": round(together), "x": round(expected)})
        out["teams"].append(entry)
    return out


# --- sentences -------------------------------------------------------------------------------------------------

LABEL_WORDS = {"L1": "first line", "L2": "second line", "L3": "third line", "L4": "fourth line", "P1": "top pair", "P2": "second pair", "P3": "third pair"}


def items(notes: dict, sec: int, names: dict[int, str], short: dict[int, str], team: tuple[dict, dict], past: bool = False) -> list[dict]:
    """The "What stands out" sentences, strongest first. `team` holds each side's {nick, place}; `names` full names.
    `past`: the game is over, so the sentences are told after the fact (the post-game page keeps them: export/standout.py).
    Each item has a `key` naming what it is about, so a note from an earlier intermission can be left out when the final
    list tells the same thing."""
    out = []
    V = lambda now, then: then if past else now
    full = lambda p: names.get(p) or short.get(p) or str(p)
    nick = lambda h: f"the {team[h].get('nick') or team[h].get('abbr')}"
    Nick = lambda h: f"The {team[h].get('nick') or team[h].get('abbr')}"
    NickS = lambda h: Nick(h) + ("’" if Nick(h).endswith("s") else "’s")  # the Lightning’s, the Predators’
    place = lambda h: team[h].get("place") or team[h].get("abbr")
    minute = sec // 60
    if minute >= MIN_MINUTE:
        for p in notes.get("pace") or []:
            if p["k"] == "gap":
                continue
            word = WORDS[p["k"]][0 if p["v"] == 1 else 1]
            val = f"{p['v']:.2f}" if p["k"] == "xg" else str(p["v"])
            thru = _thru(p["at"])
            if p["pct"] >= PCT_FLAG and p["v"] > p["hi"]:
                out.append({"tag": "Pace", "key": f"pace:{p['k']}", "score": p["pct"], "text": f"{val} {word} between the two teams {thru}: more than in {p['pct']}% of games{V(' at this point', '')}."})
            elif p["pct"] <= 100 - PCT_FLAG and p["v"] < p["lo"]:
                share = 100 - p["pct"]
                out.append({"tag": "Pace", "key": f"pace:{p['k']}", "score": share, "text": f"Only {val} {word} between the two teams {thru}: fewer than in {share}% of games{V(' at this point', '')}."})
        gap = next((p for p in notes.get("pace") or [] if p["k"] == "gap"), None)
        tm = notes.get("teams") or []
        if gap and gap["pct"] >= 95 and len(tm) == 2:
            lead = 0 if tm[0]["sog"] > tm[1]["sog"] else 1
            out.append({"tag": "One-sided", "key": "gap", "score": gap["pct"],
                        "text": V(f"{Nick(lead)} lead {tm[lead]['sog']}-{tm[1 - lead]['sog']} in shots on goal. Only {100 - gap['pct']}% of games are this lopsided {_thru(gap['at'])}.",
                                  f"{Nick(lead)} outshot {nick(1 - lead)} {tm[lead]['sog']}-{tm[1 - lead]['sog']}. Only {100 - gap['pct']}% of games are that lopsided {_thru(gap['at'])}.")})
        for t in tm:
            h = t["h"]
            if t["lo"] is not None and t["lo"] < 0.04 and t["sog_x"] - t["sog"] >= 4:
                out.append({"tag": "Quiet", "key": f"team:{h}", "score": 90 + 10 * (1 - t["lo"]),
                            "text": f"{Nick(h)} {V('have', 'had')} {t['sog']} shots on goal. Against {place(1 - h)}, {V('with tonight’s score, they’d usually have about', 'with the score as it went, they’d usually have had about')} {t['sog_x']:.0f}{V(' by now', '')}."})
            elif t["hi"] is not None and t["hi"] < 0.04 and t["sog"] - t["sog_x"] >= 4:
                out.append({"tag": "Busy", "key": f"team:{h}", "score": 90 + 10 * (1 - t["hi"]),
                            "text": f"{Nick(h)} {V('have', 'had')} {t['sog']} shots on goal. Against {place(1 - h)}, {V('with tonight’s score, they’d usually have about', 'with the score as it went, they’d usually have had about')} {t['sog_x']:.0f}{V(' by now', '')}."})
    for f in notes.get("faceoffs") or []:
        if f["n"] < 6:
            continue
        usual = f"{f['xw']:.1f}".rstrip("0").rstrip(".")
        if f["lo"] < 0.08 and f["xw"] - f["won"] >= 2.5:
            out.append({"tag": "Faceoffs", "score": 88 + 10 * (1 - f["lo"]), "id": f["id"],
                        "key": f"fo:{f['id']}", "text": f"{full(f['id'])} {V('has won', 'won')} {f['won']} of {f['n']} draws. Against these opponents, on these dots, he’d usually {V('win', 'have won')} about {usual}."})
        elif f["hi"] < 0.08 and f["won"] - f["xw"] >= 2.5:
            out.append({"tag": "Faceoffs", "score": 86 + 10 * (1 - f["hi"]), "id": f["id"],
                        "key": f"fo:{f['id']}", "text": f"{full(f['id'])} {V('has won', 'won')} {f['won']} of {f['n']} draws. Against these opponents, on these dots, he’d usually {V('win', 'have won')} about {usual}."})
    for s in notes.get("shooters") or []:
        if s["sog"] == 0 and s["x"] >= 2.2 and s["lo"] < 0.11:
            out.append({"tag": "Quiet", "score": 80 + 10 * (1 - s["lo"]), "id": s["id"],
                        "key": f"sh:{s['id']}", "text": f"{full(s['id'])} {V('hasn’t had a shot on goal yet. With the ice time he’s had, he’d usually have about', 'didn’t get a shot on goal. With the ice time he had, he’d usually have had about')} {s['x']:.1f}."})
        elif s["sog"] >= 4 and s["hi"] < 0.02:
            out.append({"tag": "Shooting", "score": 82 + 10 * (1 - s["hi"]), "id": s["id"],
                        "key": f"sh:{s['id']}", "text": f"{full(s['id'])} {V('has', 'had')} {s['sog']} shots on goal, where he’d usually have {V('', 'had ')}about {s['x']:.1f}{V(' by now', '')}."})
    for g in notes.get("goalies") or []:
        if g["gsax"] >= 1.5 or g["gsax"] <= -1.5:
            saves = g["sa"] - g["ga"]
            verdict = "better" if g["gsax"] > 0 else "worse"
            out.append({"tag": "In net", "score": 80 + 4 * abs(g["gsax"]), "id": g["id"],
                        "key": f"gk:{g['id']}", "text": f"{full(g['id'])} {V('has stopped', 'stopped')} {saves} of {g['sa']}, about {abs(g['gsax']):.1f} goals {verdict} than an average goalie would have done with the chances {V('he’s faced', 'he faced')}."})
    lines_ = notes.get("lines") or {}
    thru = lines_.get("thru", 0)
    np_ = lines_.get("periods", 0)
    when = "tonight" if lines_.get("final") else {1: "through one period", 2: "through two periods", 3: "through three periods"}.get(np_, "through overtime")

    def ln(ids):
        n = [short.get(p, str(p)) for p in ids]
        return n[0] if len(n) == 1 else ", ".join(n[:-1]) + " and " + n[-1]
    for t in lines_.get("teams") or []:
        h = t["h"]
        for g in t["groups"]:
            if g["sec"] < 180:
                continue
            group = "pair" if g["kind"] == "D" else "line"
            if g["gp"] == 0 and not g.get("near"):
                out.append({"tag": "New " + group, "key": f"grp:{'-'.join(map(str, sorted(g['ids'])))}", "score": 87, "text": f"New {group} for {place(h)}: {ln(g['ids'])} {V('have played', 'played')} {_clock(g['sec'])} together at 5-on-5 {when}, a first this season."})
            elif g.get("near") and g.get("in"):
                if g.get("_told"):
                    continue
                other = next((o for o in t["groups"] if o is not g and o.get("near") and o.get("in") == g.get("out") and o.get("out") == g.get("in")), None)
                if other:
                    other["_told"] = True
                    out.append({"tag": "Line change", "key": f"swap:{h}:{g['near']}", "score": 85, "text": f"{Nick(h)} {V('have swapped', 'swapped')} {ln(g['in'])} and {ln(g['out'])} between their usual "
                                f"{LABEL_WORDS[other['near']]} and {LABEL_WORDS[g['near']]} ({_clock(other['sec'])} and {_clock(g['sec'])} together at 5-on-5 {when})."})
                    continue
                old = ln(g["out"]) if g.get("out") and all(p in short for p in g["out"]) else ""  # never a bare player id
                out.append({"tag": "Line change", "key": f"move:{h}:{g['near']}", "score": 84, "text": f"{Nick(h)} {V('have moved', 'moved')} {ln(g['in'])} onto their usual {LABEL_WORDS[g['near']]}"
                            + (f" in place of {old}" if old else "") + f": {_clock(g['sec'])} together at 5-on-5 {when}"
                            + (", a first this season." if g["gp"] == 0 else f", together in {g['gp']} of their {g['team_gp']} games before tonight." if g['gp'] <= 3 else ".")})
            elif not g.get("usual") and g["gp"] <= 3 and g["team_gp"] >= 10:
                out.append({"tag": "Rare " + group, "key": f"grp:{'-'.join(map(str, sorted(g['ids'])))}", "score": 80, "text": f"{ln(g['ids'])} {V('have played', 'played')} {_clock(g['sec'])} together at 5-on-5 {when}. They’ve been a {group} in only {g['gp']} of {place(h)}’s {g['team_gp']} games before tonight."})
            n = g["oz"] + g["dz"]
            if g.get("oz_usual") is not None and n >= 6:
                usual = round(100 * g["oz_usual"])
                if g.get("oz_lo", 1) < 0.03 and g["dz"] >= 5:
                    out.append({"tag": "Zone starts", "score": 78 + 10 * (1 - g["oz_lo"]),
                                "key": f"zone:{'-'.join(map(str, sorted(g['ids'])))}", "text": f"{ln(g['ids'])} {V('have been', 'were')} on for {g['dz']} defensive-zone faceoffs and {g['oz']} in the offensive zone {when}. Usually {usual}% of theirs are in the offensive zone."})
                elif g.get("oz_hi", 1) < 0.03 and g["oz"] >= 5:
                    out.append({"tag": "Zone starts", "score": 78 + 10 * (1 - g["oz_hi"]),
                                "key": f"zone:{'-'.join(map(str, sorted(g['ids'])))}", "text": f"{ln(g['ids'])} {V('have been', 'were')} on for {g['oz']} offensive-zone faceoffs and {g['dz']} in the defensive zone {when}. Usually {usual}% of theirs are in the offensive zone."})
            if g.get("pace") and g.get("usual"):
                if g["pace"] >= 1.6 and g["sec"] >= 480:
                    out.append({"tag": "Ice time", "key": f"toi:{h}:{g['usual']}", "score": 76, "text": f"{NickS(h)} {LABEL_WORDS[g['usual']]} ({ln(g['ids'])}) {V('has played', 'played')} {_clock(g['sec'])} at 5-on-5 {when}, well above its usual pace."})
                elif g["pace"] <= 0.5:
                    out.append({"tag": "Ice time", "key": f"toi:{h}:{g['usual']}", "score": 75, "text": f"{NickS(h)} {LABEL_WORDS[g['usual']]} ({ln(g['ids'])}) {V('has played', 'played')} only {_clock(g['sec'])} at 5-on-5 {when}, about half its usual pace or less."})
        for a in t["apart"]:
            out.append({"tag": "Split up", "key": f"apart:{h}:{a['label']}", "score": 83, "text": f"{NickS(h)} usual {LABEL_WORDS[a['label']]} ({ln(a['ids'])}) {V('have all played', 'all played')}, but only {_clock(a['sec'])} together at 5-on-5 {when}."})
    out.sort(key=lambda x: -x["score"])
    return out


def notes(events: list[dict], xg: dict, sec: int, ref: dict | None, abbr: tuple[str, str], roster: dict[int, int],
          shift_info: dict | None = None) -> dict:
    """`roster`: {player id: 1 home / 0 away} for skaters; `shift_info`: {toi, thru_sec, units, dressed} once a period's
    shifts are in."""
    if not ref:
        return {}
    si = shift_info or {}
    out = {"at": sec, "pace": pace(events, xg, sec, ref), "teams": teams(events, xg, sec, ref, abbr), "faceoffs": faceoffs(events, ref),
           "shooters": shooters(events, sec, ref, roster, si.get("toi"), si.get("thru_sec", 0)), "goalies": goalies(events, xg)}
    if si.get("units") is not None:
        out["lines"] = lines(si["units"], ref, abbr, si.get("dressed") or {}, si["thru_sec"], si.get("thru", 0), bool(si.get("final")))
    return out
