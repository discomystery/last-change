"""One live game as a small file, in the same shape as the post-game flow file (export/flow.py), so the site's flow
chart draws it unchanged, plus a `live` block (clock, score, shots on goal, when it was made).

Built from the play-by-play alone. The NHL fills the shift chart in late, so during a game there is no on-ice list:
skater counts and empty nets come from the play-by-play situation code, shots are rated with the live chance model
(xg_model.saved_live: the site's model without the three shift-time features), and the file has no shifts, lines
or Swing. Once a game is final, its post-game page takes over with the full numbers.
"""
from datetime import datetime, timezone

import polars as pl

from pipeline.build import games, shot_features
from pipeline.build.stints import game_seconds
from pipeline.export import flow
from pipeline.ingest import names
from pipeline.metrics import xg_model

UNBLOCKED = {"shot-on-goal", "missed-shot", "goal"}


def skaters_on(events: list[dict]) -> list[list[int]]:
    """[sec, away skaters, home skaters, away goalie in, home goalie in] each time the situation code changes (the same
    rows flow.skaters_on makes from the shifts)."""
    out = []
    for e in events:
        c = e["situation_code"] or ""
        if len(c) != 4 or not c.isdigit():
            continue
        v = [int(c[1]), int(c[2]), int(c[0]), int(c[3])]
        if not out or out[-1][1:] != v:
            out.append([int(e["sec"]), *v])
    return out


def pulled(events: list[dict], end: int) -> list[list[int]]:
    """[side (1 home), from, to] for each stretch of 10+ seconds a side's net was empty for an extra attacker, from the
    situation codes. Not a delayed penalty, where the goalie comes off only until the other side touches the puck (the
    post-game flow file reads pulled goalies from the goalie's shifts, which leave those out too)."""
    out, since, delayed = [], [None, None], False
    for e in events:
        c = e["situation_code"] or ""
        if e["type"] == "delayed-penalty":
            delayed = True
        elif e["type"] in ("penalty", "stoppage", "faceoff", "goal", "period-end"):
            delayed = False
        if len(c) != 4 or not c.isdigit():
            continue
        for h in (0, 1):
            empty = c[3 if h else 0] == "0" and not delayed
            if empty and since[h] is None:
                since[h] = int(e["sec"])
            elif not empty and since[h] is not None:
                out.append([h, since[h], int(e["sec"])])
                since[h] = None
    out += [[h, since[h], end] for h in (0, 1) if since[h] is not None]
    return sorted(p for p in out if p[2] - p[1] >= 10)


def now_sec(pbp: dict) -> int:
    """Game time reached, in seconds from the opening faceoff (the clock counts down, so period length minus what is left)."""
    pd = pbp.get("periodDescriptor") or {}
    period = pd.get("number") or 1
    if pd.get("periodType") == "SO":
        period = 4
    left = (pbp.get("clock") or {}).get("timeRemaining") or "00:00"
    length = 300 if pd.get("periodType") == "OT" and pbp.get("gameType") == 2 else 1200
    m, s = (int(x) for x in left.split(":"))
    return game_seconds(period, "00:00") + max(0, length - 60 * m - s)


def _shift_part(pbp: dict, rows: list[dict], thru: int, xg: dict, live_events: list[dict]) -> dict | None:
    """Shifts through the last finished period (live/shifts.py): ice times, tonight's 5-on-5 groups and the shift
    chart's rows, in the post-game flow file's shape."""
    from pipeline.live import shifts as S
    sh = S.shifts_thru(rows, pbp, thru)
    if not sh:
        return None
    thru_sec = S.period_end(pbp, thru, live_events)
    ev, _ = games.pbp_events(pbp, sh)
    ev = [e for e in ev if e["period"] <= thru]
    for e in ev:
        e["xg"] = xg.get(e["event_id"])
    pos = S.positions(pbp)
    stints = S.stints_of(sh)
    dressed: dict[int, set[int]] = {0: set(), 1: set()}
    spans: dict[int, list] = {}
    side: dict[int, int] = {}
    goalie = {}
    for x in sh:
        h = int(x.home)
        side[x.player_id] = h
        period = min(4, x.start // 1200 + 1) if x.start < 3600 else 4 + (x.start - 3600) // 1200
        spans.setdefault(x.player_id, []).append((period, x.start, x.end))
        if x.goalie:
            goalie[x.player_id] = True
        else:
            dressed[h].add(x.player_id)
    return {"toi": S.ice_time([x for x in sh if not x.goalie]), "thru_sec": thru_sec, "thru": thru, "units": S.units(stints, ev, pos),
            "stints": stints, "ev": ev, "dressed": dressed, "spans": spans, "side": side, "goalie": goalie, "pos": pos}


LINES = ["L1", "L2", "L3", "L4"]
GROUPS = LINES + ["P1", "P2", "P3"]
UNBLOCKED_SHOTS = ("shot-on-goal", "missed-shot", "goal")


def matchups(part: dict, groups: list[dict]) -> dict | None:
    """Who has played against whom so far (KJ, 2026-12-31: "expected goals per matchup"): each club's labelled lines and
    pairs tonight against the other club's four forward lines at 5-on-5 with both goalies in, through the last finished
    period: seconds, and expected goals and goals for and against in that time. Same rows as the post-game matchups file
    (export/matchups.py `periods["all"]`), with player ids in place of names. A group on the ice counts as one of tonight's
    lines when two of its three forwards (or one of two defensemen) belong to it (`units.label_of`)."""
    from collections import defaultdict
    from pipeline.metrics.units import label_of
    sets: dict[int, dict[str, set]] = {0: {}, 1: {}}
    ids: dict[int, dict[str, list]] = {0: {}, 1: {}}
    for t in groups:
        for g in t["groups"]:
            if "label" in g:
                sets[t["h"]][g["label"]] = set(g["ids"])
                ids[t["h"]][g["label"]] = g["ids"]
    if not all(sum(1 for k in sets[h] if k[0] == "L") == 4 for h in (0, 1)):
        return None
    pos = part["pos"]

    def side(h: int, skaters) -> tuple[str | None, str | None]:
        f = [p for p in skaters if pos.get(p) in ("C", "L", "R")]
        d = [p for p in skaters if pos.get(p) == "D"]
        return (label_of(sets[h], f, "L") if len(f) == 3 else None, label_of(sets[h], d, "P") if len(d) == 2 else None)

    sec: dict[tuple, float] = defaultdict(float)
    xg: dict[tuple, float] = defaultdict(float)
    for s in part["stints"]:
        if not (len(s["home_skaters"]) == 5 and len(s["away_skaters"]) == 5 and s["home_goalie"] and s["away_goalie"]):
            continue
        gr = {0: side(0, s["away_skaters"]), 1: side(1, s["home_skaters"])}
        d = s["end"] - s["start"]
        for h in (0, 1):
            opp = gr[1 - h][0] or "mixed"
            for own in gr[h]:
                if own:
                    sec[(h, own, opp)] += d
            if gr[1 - h][0]:
                sec[(h, "*", gr[1 - h][0])] += d
    for e in part["ev"]:
        if e["type"] not in UNBLOCKED_SHOTS or e["is_home"] is None or (e["situation_code"] or "") != "1551":
            continue
        if not (len(e["home_on"]) == 5 and len(e["away_on"]) == 5):
            continue
        gr = {0: side(0, e["away_on"]), 1: side(1, e["home_on"])}
        shooter = int(bool(e["is_home"]))
        for h in (0, 1):
            mine = shooter == h
            opp = gr[1 - h][0]
            for own in gr[h]:
                if not own:
                    continue
                for o in (None, opp) if opp else (None,):
                    xg[(h, own, o, "xgf" if mine else "xga")] += e.get("xg") or 0.0
                    xg[(h, own, o, "gf" if mine else "ga")] += e["type"] == "goal"
    teams = []
    for h in (0, 1):
        tot = sum(sec.get((h, "*", o), 0.0) for o in LINES)
        rows = []
        for own in GROUPS:
            if own not in ids[h]:
                continue
            vs = [round(sec.get((h, own, o), 0.0)) for o in LINES]
            x = lambda k, o=None: xg.get((h, own, o, k), 0.0)
            rows.append({"label": own, "ids": ids[h][own], "sec": sum(vs), "mixed": round(sec.get((h, own, "mixed"), 0.0)), "vs": vs,
                         "xgf": round(x("xgf"), 2), "xga": round(x("xga"), 2), "gf": int(x("gf")), "ga": int(x("ga")),
                         "cells": [[round(x("xgf", o), 2), round(x("xga", o), 2), int(x("gf", o)), int(x("ga", o))] for o in LINES]})
        teams.append({"h": h, "rows": rows, "expected": [round(100 * sec.get((h, "*", o), 0.0) / tot) if tot else 0 for o in LINES]})
    return {"thru": part["thru"], "thru_sec": part["thru_sec"], "teams": teams}


def guard(part: dict, ref: dict, short: dict, abbr: tuple) -> dict | None:
    """Who guarded whom so far (KJ, 2027-01-02): how the home team has spent its defense with the last change, through
    the last finished period, the post-game card's shape (metrics/guarding.py) with names, habit and takeaway."""
    from pipeline.metrics import guarding as G
    gr = ref.get("guard") or {}
    if not gr.get("pts"):
        return None
    pts = {int(p): v for p, v in gr["pts"].items()}
    off = {int(p): v for p, v in (gr.get("off") or {}).items()}
    stints = [{**s, "duration": s["end"] - s["start"]} for s in part["stints"]]
    c = G.card(stints, pts, off, part["pos"])
    if not c:
        return None
    teams = ref.get("teams") or {}
    nick = lambda a: f"the {(teams.get(a) or {}).get('nick')}" if (teams.get(a) or {}).get("nick") else a
    habit = (gr.get("habit") or {}).get(abbr[1])
    ids = {t["id"] for t in c["threats"]} | {x["id"] for t in c["threats"] for x in t["guards"]}
    return {**c, "thru": part["thru"], "names": {str(p): short.get(p, str(p)) for p in ids}, "habit": habit,
            "takeaway": G.takeaway(c, short, nick(abbr[1]), nick(abbr[0]), tuple(habit) if habit else None)}


def _rows(part: dict, groups: list[dict], short: dict) -> tuple[list[dict], list[dict]]:
    """The flow file's `players` and `goalies` from tonight's shifts, grouped by tonight's labelled lines and pairs."""
    group, slot = {}, {}
    order = {"L": 0, "C": 1, "R": 2}
    for t in groups:
        h = t["h"]
        for g in t["groups"]:
            if "label" not in g:
                continue
            ids = sorted(g["ids"], key=lambda p: order.get(part["pos"].get(p), 1)) if g["kind"] == "F" else g["ids"]
            for i, p in enumerate(ids):
                if p not in group:
                    group[p] = g["label"]
                    if g["kind"] == "F":
                        slot[p] = i
    players, gks = [], []
    for pid, sp in part["spans"].items():
        row = {"id": pid, "n": short.get(pid, str(pid)), "h": part["side"][pid], "s": flow.merge(sp)}
        if part["goalie"].get(pid):
            gks.append(row)
        else:
            grp = group.get(pid) or ("XD" if part["pos"].get(pid) == "D" else "XF")
            players.append({**row, "grp": grp, **({"o": slot[pid]} if pid in slot else {})})
    return players, gks


def rate_shots(events: list[dict], model: dict) -> dict:
    """{event id: chance} for every shot, from the live chance model."""
    feats = shot_features.rows(events, {})
    if feats:
        df = xg_model.with_derived(pl.DataFrame(feats, infer_schema_length=None))
        if df.height:
            return dict(zip(df["event_id"].to_list(), xg_model.predict(model, df).tolist()))
    return {}


def roster_of(pbp: dict) -> list[dict]:
    return [{"player_id": r["playerId"], "number": r.get("sweaterNumber"),
             **dict(zip(("first", "last"), names.spell(r["playerId"], r["firstName"], r["lastName"])))} for r in pbp.get("rosterSpots", [])]


def standout(pbp: dict, events: list[dict], xg: dict, reached: int, ref: dict, shift_rows: list[dict] | None, thru: int,
             final: bool, past: bool = False) -> tuple[dict, list[dict], list[dict]]:
    """The "What stands out" notes (live/flags.py) for the plays in `events`, with the shifts through period `thru`, and
    the flow file's player and goalie rows from those shifts. `final`: the shifts cover the whole game; `past`: tell the
    sentences after the fact."""
    from pipeline.export import wording
    from pipeline.live import flags
    away, home = pbp["awayTeam"], pbp["homeTeam"]
    roster = roster_of(pbp)
    short = wording.short_names(roster, key=None)
    full = {r["player_id"]: f"{r['first']} {r['last']}" for r in roster}
    players, gks = [], []
    part = _shift_part(pbp, shift_rows, thru, xg, events) if shift_rows and thru else None
    if part:
        part["final"] = final
    skaters = {r["playerId"]: int(r["teamId"] == home["id"]) for r in pbp.get("rosterSpots", []) if r.get("positionCode") != "G"}
    notes = flags.notes(events, xg, reached, ref, (away.get("abbrev"), home.get("abbrev")), skaters, part)
    if part:
        players, gks = _rows(part, (notes.get("lines") or {}).get("teams") or [], short)
        mu = matchups(part, (notes.get("lines") or {}).get("teams") or [])
        if mu:
            notes["matchups"] = mu
        gd = guard(part, ref, short, tuple(t.get("abbrev") for t in (away, home)))
        if gd:
            notes["guard"] = gd
        notes["toi"] = {str(k): v for k, v in part["toi"].items()}
        notes["thru"] = part["thru"]
    teamw = tuple({"abbr": t.get("abbrev"), **{k: (ref.get("teams", {}).get(t.get("abbrev")) or {}).get(k) for k in ("nick", "place")}} for t in (away, home))
    # Players named from a usual line who didn't dress tonight: their last names from the clubs' rosters.
    listed = {int(pid): v[2] for t in (away, home) for pid, v in (((ref.get("lines") or {}).get(t.get("abbrev")) or {}).get("roster") or {}).items()}
    notes["items"] = flags.items(notes, reached, full, {**listed, **short}, teamw, past=past)
    return notes, players, gks


PERIOD_WORDS = {1: "After the first period", 2: "After the second period", 3: "After regulation"}


def snapshots(pbp: dict, model: dict, ref: dict, shift_rows: list[dict]) -> dict | None:
    """What the live page's "What stands out" said at each intermission and at the end, for a final game, so the
    post-game page can keep it (KJ, 2026-12-30: export/standout.py freezes it). One entry per finished period before
    the last (the intermission notes, told as the live page told them) and `final` (the whole game, told after the
    fact, with the pace lanes). None when the shifts don't cover the game yet."""
    from pipeline.live import shifts as S
    if pbp.get("gameState") not in ("FINAL", "OFF"):
        return None
    events, _ = games.pbp_events(pbp, [], live=True)
    xg = rate_shots(events, model)
    last = S.finished_period(pbp)
    thru = S.covered(shift_rows, pbp, events, last) if shift_rows else 0
    if thru < last:
        return None
    breaks = []
    for p in range(1, min(last, 4)):
        ev = [e for e in events if e["period"] <= p]
        end = S.period_end(pbp, p, events)
        notes, _, _ = standout(pbp, ev, xg, end, ref, shift_rows, p, False)
        breaks.append({"period": p, "label": PERIOD_WORDS[p], "at": end, "items": notes.get("items", [])})
    reached = max([now_sec(pbp)] + [int(e["sec"]) for e in events])
    notes, _, _ = standout(pbp, events, xg, reached, ref, shift_rows, thru, True, past=True)
    return {"game_id": pbp["id"], "breaks": breaks, "final": {"at": reached, "items": notes.get("items", []), "pace": notes.get("pace", [])}}


def game(pbp: dict, model: dict, ref: dict | None = None, shift_rows: list[dict] | None = None, thru: int = 0) -> dict:
    gid = pbp["id"]
    events, _ = games.pbp_events(pbp, [], live=True)
    xg = rate_shots(events, model)
    clips = flow.clips(pbp)
    shots = []
    for e in events:
        if e["type"] not in UNBLOCKED or e["x_norm"] is None or e["is_home"] is None or e["event_id"] not in xg:
            continue
        c = e["situation_code"] or "1551"
        h = int(e["is_home"])
        goal = e["type"] == "goal"
        shots.append([int(e["sec"]), h, round(xg[e["event_id"]], 3), int(goal), round(e["x_norm"], 1), round(e["y_norm"], 1), e["p1"],
                      int(c[0] == "0") if h else int(c[3] == "0"), flow.strength(c, h), e["shot_type"],
                      e["p2"] if goal else None, e["p3"] if goal else None])
        if goal and clips.get(e["event_id"]):
            shots[-1].append(clips[e["event_id"]])
    blocks = [[int(e["sec"]), int(e["is_home"]), round(e["x_norm"], 1), round(e["y_norm"], 1), e["p2"], e["p1"]]
              for e in events if e["type"] == "blocked-shot" and e["reason"] != "teammate-blocked" and e["x_norm"] is not None
              and e["is_home"] is not None and e["p2"] is not None]
    pens = [[int(e["sec"]), int(bool(e["is_home"])), e["p1"], e["p2"], e["pen_min"], e["pen_type"], e["pen_desc"], e["p3"]]
            for e in events if e["type"] == "penalty" and e["is_home"] is not None]
    state = pbp.get("gameState")
    final = state in ("FINAL", "OFF")
    reached = max([now_sec(pbp)] + [int(e["sec"]) for e in events])
    length = max([int(e["sec"]) for e in events], default=0) if final else reached
    pp = flow.power_plays([(int(e["sec"]), e["situation_code"]) for e in events], length)
    roster = roster_of(pbp)
    from pipeline.export import wording
    short = wording.short_names(roster, key=None)
    ids = {s[i] for s in shots for i in (6, 10, 11)} | {b[i] for b in blocks for i in (4, 5)} | {p[i] for p in pens for i in (2, 3, 7)}
    so = flow.shootout(pbp) if (pbp.get("periodDescriptor") or {}).get("periodType") == "SO" else None
    ids |= {a[i] for a in (so or []) for i in (1, 2)}
    away, home = pbp["awayTeam"], pbp["homeTeam"]
    clock = pbp.get("clock") or {}
    pd = pbp.get("periodDescriptor") or {}
    players, gks, notes = [], [], {}
    full = {r["player_id"]: f"{r['first']} {r['last']}" for r in roster}
    if ref:
        whole = final and thru >= ((pbp.get("periodDescriptor") or {}).get("number") or 0)
        notes, players, gks = standout(pbp, events, xg, reached, ref, shift_rows, thru, whole, past=final)
        ids |= {r["id"] for r in notes.get("faceoffs", [])} | {r["id"] for r in notes.get("goalies", [])} | {r["id"] for r in notes.get("shooters", [])}
        ids |= {p for t in (notes.get("lines") or {}).get("teams", []) for g in t["groups"] + t["apart"] for p in g["ids"]}
    return {
        "game_id": gid, "len": length, "shots": shots, "pp": pp, "players": players, "goalies": gks, "blocks": blocks, "pens": pens,
        **({"notes": notes} if notes else {}),
        "str": skaters_on(events), "pulled": pulled(events, length), **({"so": so} if so else {}),
        "names": {str(pid): short[pid] for pid in ids if pid in short},
        **({"full": {str(pid): full[pid] for pid in ids if pid in full}} if notes else {}),
        "live": {"state": state, "period": pd.get("number"), "ptype": pd.get("periodType"), "left": clock.get("timeRemaining"),
                 "break": bool(clock.get("inIntermission")), "running": bool(clock.get("running")), "sec": reached,
                 "score": [away.get("score", 0), home.get("score", 0)], "sog": [away.get("sog", 0), home.get("sog", 0)],
                 "away": away.get("abbrev"), "home": home.get("abbrev"),
                 "made": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")},
    }
