"""How each line and pair did: one finished game's lines and pairs side by side, for the post-game page.

KJ, 2026-12-11 (thread "Add line comparison to post-game pages", after CAR 3-2 NYI in overtime): compare how each
line performed in one game: 5-on-5 time, shot attempts, shots on goal, expected goals, goals for and against, and the
players' points. One small file per finished regular-season game, `linecomp/{game_id}.json` (build-only), drawn by
`components/LineCompare.astro` as a card inside "How it unfolded".

Lines and pairs are tonight's, numbered as Swing, the flow chart and the matchups fold number them
(`units.game_lines`). ALL THREE ON THE ICE (KJ, 2026-12-15, after a stat tweet had Ehlers-Staal-Jarvis at 18 shots on
goal to 0 on Dec 13 where this card said 18 to 3): a line's figures count only the time all three of its forwards
(both defensemen for a pair) were on together, nothing else. Shifts where one of them was swapped out belong to that
exact trio, which appears under the other trios and pairs (tagged as a mix of the line). `together` equals `sec`;
`loose` is the time two of three (one of two) were on (`units.label_of`), kept only to say how settled the lines were. 5-on-5 with both
goalies in only (stints and situation code "1551"; penalty shots carry their own codes). Raw counts, not score
adjusted: one game, read as it happened. Points are all situations (the box score), so a power-play point shows too.
"""
import json
from collections import defaultdict

import polars as pl

from pipeline.config import CURRENT_SEASON, REGULAR, SITE_DATA, TABLES
from pipeline.export import pending
from pipeline.export.grammar import and_list
from pipeline.export.matchups import short_names
from pipeline.metrics import line_order
from pipeline.metrics import units as U

OUT = SITE_DATA / "linecomp"
ATTEMPTS = ["shot-on-goal", "missed-shot", "blocked-shot", "goal"]
ON_GOAL = {"shot-on-goal", "goal"}
THIN = 300        # under 5:00 at 5-on-5: too little time to read much into a group's numbers
OTHER_SEC = 60    # other trios and pairs (not one of tonight's lines or pairs) listed from 1:00 together
OTHER_MAX = 10    # at most this many of each kind
SETTLED = 0.5     # lines count as settled when all three forwards were on together for half the time two of them were


def _tally(gid: int, stints: pl.DataFrame, shots: pl.DataFrame, sets: dict[int, dict[str, set]], pos: dict[int, str], ids: tuple[int, int]) -> dict:
    """Seconds and shot counts by (side, group): side 0 away, 1 home; group a line/pair label or "team"."""
    T = defaultdict(float)

    def groups(h: int, on) -> list[str]:
        on = list(on or [])
        f = [p for p in on if pos.get(p) in ("C", "L", "R")]
        d = [p for p in on if pos.get(p) == "D"]
        out = ["team"]
        for grp, kind, n in ((f, "F", 3), (d, "D", 2)):
            if len(grp) != n:
                continue
            out.append((kind, tuple(sorted(grp))))  # the exact trio or pair, for the "other combinations" fold
            # a line or pair counts only when every one of its players is on (KJ, 2026-12-15)
            lab = next((lab for lab, m in sets[ids[h]].items() if lab[0] == ("L" if kind == "F" else "P") and m == set(grp)), None)
            if lab:
                out.append(lab)
        return out

    def loose(h: int, on) -> list[str]:
        """Two of three forwards (one of two defensemen): only to measure how settled the lines were."""
        on = list(on or [])
        f = [p for p in on if pos.get(p) in ("C", "L", "R")]
        d = [p for p in on if pos.get(p) == "D"]
        out = []
        if len(f) == 3 and (lab := U.label_of(sets[ids[h]], f, "L")):
            out.append(lab)
        if len(d) == 2 and (lab := U.label_of(sets[ids[h]], d, "P")):
            out.append(lab)
        return out

    st = stints.filter((pl.col("game_id") == gid) & (pl.col("n_home") == 5) & (pl.col("n_away") == 5)
                       & pl.col("home_goalie").is_not_null() & pl.col("away_goalie").is_not_null())
    for s in st.iter_rows(named=True):
        on = {0: set(s["away_skaters"] or []), 1: set(s["home_skaters"] or [])}
        for h in (0, 1):
            for g in groups(h, on[h]):
                T[(h, g, "sec")] += s["duration"]
            for lab in loose(h, on[h]):
                T[(h, lab, "loose")] += s["duration"]
    for r in shots.filter(pl.col("game_id") == gid).iter_rows(named=True):
        shooter = int(bool(r["is_home"]))
        on = {0: r["away_on"], 1: r["home_on"]}
        for h in (0, 1):
            side = "f" if shooter == h else "a"
            for g in groups(h, on[h]):
                T[(h, g, "c" + side)] += 1
                T[(h, g, "s" + side)] += r["type"] in ON_GOAL
                T[(h, g, "xg" + side)] += r["xg"] or 0.0
                T[(h, g, "g" + side)] += r["type"] == "goal"
                if r["type"] == "goal" and side == "f":
                    # points earned in this combination: the group's own players credited on a goal it was on for
                    for k, pid in enumerate((r["p1"], r["p2"], r["p3"])):
                        if pid is not None and int(pid) in on[h]:
                            T[(h, g, "pt", int(pid), "g" if k == 0 else "a")] += 1
    return T


def _pts(T: dict, h: int, g, ps: list[int]) -> list[list[int]]:
    """Goals and assists each member earned at 5-on-5 while this group was on (KJ, 2026-12-12)."""
    return [[int(T.get((h, g, "pt", p, "g"), 0)), int(T.get((h, g, "pt", p, "a"), 0))] for p in ps]


def _row(T: dict, h: int, g: str) -> dict:
    v = lambda k: T.get((h, g, k), 0.0)
    return {"sec": round(v("sec")), "cf": int(v("cf")), "ca": int(v("ca")), "sf": int(v("sf")), "sa": int(v("sa")),
            "xgf": round(v("xgf"), 2), "xga": round(v("xga"), 2), "gf": int(v("gf")), "ga": int(v("ga"))}


def _takeaway(rows: list[dict], place: str) -> str | None:
    """One line for the card: which line had the best and the worst of the chances, among lines with 5+ minutes."""
    lines = [r for r in rows if r["label"][0] == "L" and r["sec"] >= THIN and r["xgf"] + r["xga"] >= 0.3]
    if len(lines) < 2:
        return None
    diff = lambda r: r["xgf"] - r["xga"]
    best, worst = max(lines, key=diff), min(lines, key=diff)
    names = lambda r: and_list(r["names"])
    poss = f"{place}’" if place.endswith("s") else f"{place}’s"
    out = []
    if diff(best) >= 0.2:
        out.append(f"{names(best)} had the best of the chances, {best['xgf']:.2f} to {best['xga']:.2f} in expected goals")
    if diff(worst) <= -0.2 and worst is not best:
        out.append(("while " if out else "") + f"{names(worst)} had the worst{'' if out else ' of the chances'}, {worst['xgf']:.2f} to {worst['xga']:.2f}")
    if not out:
        return f"None of {poss} lines had clearly the better or the worse of the chances at 5-on-5."
    return f"Of {poss} lines at 5-on-5, " + ", ".join(out) + "."


def game(gid: int, g: dict, season: int, gu: pl.DataFrame, stints: pl.DataFrame, shots: pl.DataFrame,
         players: pl.DataFrame, pg: pl.DataFrame, place: dict[str, str]) -> dict | None:
    gu_g = gu.filter(pl.col("game_id") == gid)
    if gu_g.is_empty():
        return None
    ids = (g["away_id"], g["home_id"])
    abbr = (g["away"], g["home"])
    rows = players.filter(pl.col("game_id") == gid)
    pos = {r["player_id"]: r["pos"] for r in rows.iter_rows(named=True)}
    short = short_names(list(rows.iter_rows(named=True)))
    pts = {r["player_id"]: (int(r["g"] or 0), int((r["a1"] or 0) + (r["a2"] or 0)))
           for r in pg.filter(pl.col("game_id") == gid).iter_rows(named=True)}
    sets, members = {}, {}
    for h, tid in enumerate(ids):
        sets[tid], members[h] = {}, {}
        for _, lab, u in U.game_lines(season, gu, gid, tid):
            ps = [int(p) for p in u["unit"].split("-")]
            sets[tid][lab] = set(ps)
            members[h][lab] = ps
    if not all(len([k for k in sets[t] if k[0] == "L"]) == 4 for t in ids):
        return None
    T = _tally(gid, stints, shots, sets, pos, ids)
    sides = {}
    for h in (0, 1):
        out = []
        for lab, ps in members[h].items():
            r = _row(T, h, lab)
            r["together"] = r["sec"]
            r["loose"] = round(T.get((h, lab, "loose"), 0.0))
            out.append({"label": lab, "names": [short.get(p, str(p)) for p in ps], "ids": ps,
                        "pts": _pts(T, h, lab, ps), "night": [list(pts.get(p, (0, 0))) for p in ps], **r})
        # Every other exact trio and pair that played together, busiest first (KJ, 2026-12-11: "lesser used lines too").
        main = {frozenset(ps) for ps in members[h].values()}
        others = []
        for kind in ("F", "D"):
            combos = [k[1] for k in T if k[0] == h and isinstance(k[1], tuple) and k[1][0] == kind and k[2] == "sec"]
            combos = [c for c in combos if frozenset(c[1]) not in main and T[(h, c, "sec")] >= OTHER_SEC]
            combos.sort(key=lambda c: -T[(h, c, "sec")])
            for c in combos[:OTHER_MAX]:
                ps = list(c[1])
                if kind == "F":
                    ps = [int(p) for p in line_order.order(season, ids[h], ps, g.get("date"))]
                # a trio with two of a line's forwards is that line with someone else in one spot
                lines_of = [lab for lab, m in members[h].items() if kind == "F" and lab[0] == "L" and len(set(m) & set(ps)) >= 2]
                others.append({"kind": kind, "names": [short.get(p, str(p)) for p in ps], "ids": ps,
                               "pts": _pts(T, h, c, ps), "night": [list(pts.get(p, (0, 0))) for p in ps], "near": lines_of[0] if lines_of else None, **_row(T, h, c)})
        team = _row(T, h, "team")
        f_sec = sum(r["loose"] for r in out if r["label"][0] == "L")
        settled = min(1.0, sum(r["sec"] for r in out if r["label"][0] == "L") / f_sec) if f_sec else 0.0
        sides[str(h)] = {"abbr": abbr[h], "rows": out, "others": others, "team": team, "settled": round(settled, 2),
                         "takeaway": _takeaway(out, place.get(abbr[h], abbr[h]))}
    return {"game_id": gid, "away": abbr[0], "home": abbr[1], "thin": THIN, "sides": sides}


def run(season: int = CURRENT_SEASON) -> dict:
    d = TABLES / str(season)
    if not (d / "game_units.parquet").exists():
        return {"games": 0}
    games = pl.read_parquet(d / "games.parquet").filter((pl.col("game_type") == REGULAR) & pl.col("state").is_in(["OFF", "FINAL"]))
    gu = pl.read_parquet(d / "game_units.parquet")
    stints = pl.read_parquet(d / "stints.parquet")
    ev = pl.read_parquet(d / "events.parquet", columns=["game_id", "event_id", "period_type", "type", "is_home", "situation_code", "home_on", "away_on", "p1", "p2", "p3"])
    xg = pl.read_parquet(d / "shots_xg_own.parquet", columns=["game_id", "event_id", "xg"])
    shots = ev.filter((pl.col("period_type") != "SO") & pl.col("type").is_in(ATTEMPTS) & (pl.col("situation_code") == "1551")
                      & pl.col("is_home").is_not_null()).join(xg, on=["game_id", "event_id"], how="left")
    players = pl.read_parquet(d / "players.parquet")
    pg = pl.read_parquet(d / "player_game.parquet", columns=["game_id", "player_id", "g", "a1", "a2"])
    teams = json.loads((SITE_DATA / "teams.json").read_text()) if (SITE_DATA / "teams.json").exists() else []
    from pipeline.export import wording
    place = {t["abbr"]: wording.place(t["place"]) for t in teams}
    waiting = pending.games(season)
    OUT.mkdir(parents=True, exist_ok=True)
    for old in OUT.glob("*.json"):
        old.unlink()
    n = 0
    for g in games.iter_rows(named=True):
        if g["game_id"] in waiting:
            continue
        out = game(g["game_id"], g, season, gu, stints, shots, players, pg, place)
        if out:
            (OUT / f"{g['game_id']}.json").write_text(json.dumps(out, separators=(",", ":"), ensure_ascii=False))
            n += 1
    return {"games": n}


if __name__ == "__main__":
    import sys
    print(run(int(sys.argv[1]) if len(sys.argv) > 1 else CURRENT_SEASON))
