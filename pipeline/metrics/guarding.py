"""Who guarded whom: how the home team spent its defense with the last change (KJ, 2027-01-02, thread "Prototype
defensive matchup points system"; findings in the Claude Doc "Defensive matchup points: prototype findings").

DEFENSIVE POINTS. Every skater spends points for each minute he is on the ice at 5-on-5: 1 for an average regular,
0 for a fill-in, about 3 for the best. His rate is half RESULTS (his chained 5-on-5 defensive rating at the end of last
season, scaled so the 10th percentile of last season's regulars is 0 and their average is 1) and half TRUST (his share
of his club's penalty-kill time, this season and last pooled, games before the matchup only, divided by the 4/18 an
even share would give). Results alone rated Jankowski above Staal; coaches' trust puts Staal first, so the blend keeps
shutdown players visible. Both parts are fixed before the game, so a game never rates itself.

ATTENTION. For any opposing skater, the home team's points a minute while he was on the ice at 5-on-5 (both goalies in),
over what the home team spent a minute over all its 5-on-5 time that game, times 100. 100 = plain rotation; 110 = the
coach sent 10% more defense at him than his share of the game would give. Home only: the home coach has the last change
(home matching repeats half to half at r 0.73 on results-based points; the road figure at 0.21).

THREAT. Each skater's chained 5-on-5 offensive rating at the end of last season (newcomers 0, about average). The
visitors' top threats are their three best-rated skaters with 5:00+ at 5-on-5 tonight; `bands` splits the home team's
spend by the visitors' threat on the ice (their five skaters' ratings summed), top, middle and bottom third of the time.

The per-player points are internal (like relevancy) and never published; only the attention figures are.
"""
from __future__ import annotations

from collections import defaultdict
from functools import lru_cache

import polars as pl

from pipeline.config import REGULAR, TABLES

EVEN_PK = 4 / 18      # an even share of a club's penalty-kill time among the 18 skaters it dresses
MIN_SEC = 300         # a visiting skater needs 5:00 at 5-on-5 to be one of the night's threats
THREATS = 3
GUARDS = 2            # home skaters named against each threat
UNKNOWN_PTS = 1.0     # a player with no rating and no penalty-kill history spends like an average regular
REGULAR_SEC = 6000    # 100 minutes at 5-on-5 last season to count in the scale's pool


@lru_cache(maxsize=4)
def _results(season: int) -> tuple[dict[int, float], dict[int, float]]:
    """Last season's chained ratings as (defensive points a minute, offensive threat), both by player id."""
    from pipeline.metrics import rapm
    chain = rapm._chain(season - 1)
    if not chain:
        return {}, {}
    d = {p: -v[1] for p, v in chain.items()}  # positive = fewer chances against
    off = {p: v[0] for p, v in chain.items()}
    pg = TABLES / str(season - 1) / "player_game.parquet"
    pool = list(d.values())
    if pg.exists():
        secs = pl.read_parquet(pg, columns=["player_id", "sec5"]).group_by("player_id").agg(pl.col("sec5").sum())
        keep = set(secs.filter(pl.col("sec5") >= REGULAR_SEC)["player_id"].to_list())
        pool = [v for p, v in d.items() if p in keep] or pool
    pool.sort()
    base = pool[int(0.10 * (len(pool) - 1))]
    avg = sum(pool) / len(pool)
    return {p: max(0.0, (v - base) / (avg - base)) for p, v in d.items()}, off


@lru_cache(maxsize=4)
def _pk_games(season: int) -> pl.DataFrame:
    """One row per skater-game of this season and last: date, his penalty-kill seconds, his club's."""
    out = []
    for s in (season - 1, season):
        d = TABLES / str(s)
        if not (d / "player_game.parquet").exists():
            continue
        pg = pl.read_parquet(d / "player_game.parquet", columns=["game_id", "player_id", "team_id", "pos", "sec_pk"]).filter(pl.col("pos") != "G")
        g = pl.read_parquet(d / "games.parquet", columns=["game_id", "date", "game_type"]).filter(pl.col("game_type") == REGULAR)
        club = pg.group_by("game_id", "team_id").agg((pl.col("sec_pk").sum() / 4).alias("club_pk"))
        out.append(pg.join(club, on=["game_id", "team_id"]).join(g.select("game_id", "date"), on="game_id"))
    return pl.concat(out) if out else pl.DataFrame()


def trust(season: int, before: str | None) -> dict[int, float]:
    """Each skater's share of his clubs' penalty-kill time over this season and last (before `before`), over an even share."""
    pk = _pk_games(season)
    if pk.is_empty():
        return {}
    if before is not None:
        pk = pk.filter(pl.col("date") < before)
    t = pk.group_by("player_id").agg(pl.col("sec_pk").sum(), pl.col("club_pk").sum(), pl.len().alias("gp")).filter(pl.col("gp") >= 5)
    return {p: (s / c) / EVEN_PK if c else 0.0 for p, s, c in t.select("player_id", "sec_pk", "club_pk").iter_rows()}


def currency(season: int, before: str | None) -> tuple[dict[int, float], dict[int, float]]:
    """(defensive points a minute, offensive threat) for every player we know, as of the morning of `before`."""
    res, off = _results(season)
    tr = trust(season, before)
    pts = {p: 0.5 * res.get(p, UNKNOWN_PTS) + 0.5 * tr.get(p, UNKNOWN_PTS) for p in set(res) | set(tr)}
    return pts, off


def card(stints: list[dict], pts: dict[int, float], off: dict[int, float], pos: dict[int, str] | None = None) -> dict | None:
    """The home team's spend for one game (or the part of it in `stints`). Each stint: home_skaters, away_skaters,
    duration, home_goalie, away_goalie. Only 5-on-5 with both goalies in counts. With `pos` (player id: C/L/R/D) the
    guards named are the forward and the defenseman out against each threat most beyond rotation (the line and the
    pair sent at him); without it, the two home skaters most beyond rotation."""
    P = lambda p: pts.get(p, UNKNOWN_PTS)
    rows = []
    for s in stints:
        hs, as_ = list(s["home_skaters"] or []), list(s["away_skaters"] or [])
        if not (len(hs) == 5 and len(as_) == 5 and s["home_goalie"] and s["away_goalie"]) or s["duration"] <= 0:
            continue
        rows.append((s["duration"], hs, as_, sum(P(p) for p in hs), sum(off.get(p, 0.0) for p in as_)))
    total = sum(r[0] for r in rows)
    if total < 600:
        return None
    avg = sum(r[0] * r[3] for r in rows) / total
    if avg <= 0:
        return None
    # Each visiting skater: time on, home points a minute while he was on; and who from the home team was out against him.
    t_on, spent = defaultdict(float), defaultdict(float)
    against = defaultdict(lambda: defaultdict(float))
    home_sec = defaultdict(float)
    for d, hs, as_, p, _ in rows:
        for h in hs:
            home_sec[h] += d
        for a in as_:
            t_on[a] += d
            spent[a] += d * p
            for h in hs:
                against[a][h] += d
    cands = [a for a, t in t_on.items() if t >= MIN_SEC]
    cands.sort(key=lambda a: -off.get(a, 0.0))
    threats = []
    for a in cands[:THREATS]:
        share = t_on[a] / total
        # the home skaters out against him beyond what rotation gives (their share of the game times his time)
        ranked = sorted(against[a], key=lambda h: -(against[a][h] - home_sec[h] * share))
        if pos:
            guards = [h for h in (next((h for h in ranked if pos.get(h) in ("C", "L", "R")), None), next((h for h in ranked if pos.get(h) == "D"), None)) if h]
        else:
            guards = ranked[:GUARDS]
        threats.append({"id": a, "sec": round(t_on[a]), "share": round(share, 3), "att": round(100 * spent[a] / t_on[a] / avg, 1),
                        "guards": [{"id": h, "vs": round(against[a][h]), "sec": round(home_sec[h])} for h in guards]})
    # Spend by the visitors' threat on the ice: top, middle and bottom third of the time.
    by = sorted(rows, key=lambda r: -r[4])
    bands, acc, cuts = [[0.0, 0.0] for _ in range(3)], 0.0, (total / 3, 2 * total / 3)
    for d, _, _, p, _ in by:
        mid = acc + d / 2
        b = 0 if mid < cuts[0] else 1 if mid < cuts[1] else 2
        bands[b][0] += d
        bands[b][1] += d * p
        acc += d
    return {"sec": round(total), "threats": threats,
            "bands": [round(100 * s / t / avg, 1) if t else None for t, s in bands]}


def top_att(c: dict | None) -> float | None:
    """The attention the visitors' most dangerous skater drew: what a club's home habit is measured on."""
    return c["threats"][0]["att"] if c and c["threats"] else None


LEAN = 104      # attention at or above this: the coach leaned toward that skater
PLAIN = 3       # every threat within this of 100: close to plain rotation
HABIT_GAP = 4   # tonight's top-threat figure this far from the club's home habit is worth saying
HABIT_MIN = 5   # home games before a habit is quoted


def _poss(n: str) -> str:
    return f"{n}’" if n.endswith("s") else f"{n}’s"


def _clock(s: float) -> str:
    s = round(s)
    return f"{s // 60}:{s % 60:02d}"


def takeaway(c: dict, names: dict[int, str], nick: str, opp_nick: str, habit: tuple[float, int] | None = None) -> str | None:
    """One sentence or two for the card: whom the home team leaned toward, with the guard who did most of it, and how
    that compares with their habit at home. Teams are "they"; `nick` is the plural nickname ("the Red Wings")."""
    th = c.get("threats") or []
    if not th:
        return None
    Nick = nick[0].upper() + nick[1:]
    top = th[0]
    heavy = max(th, key=lambda t: t["att"])
    out = []
    if all(abs(t["att"] - 100) < PLAIN for t in th):
        out.append(f"{Nick} didn’t chase anyone: their defense went out against {_poss(opp_nick)} best in close to plain rotation.")
    elif heavy["att"] >= LEAN:
        g = heavy["guards"][0] if heavy["guards"] else None
        who = names.get(heavy["id"], "their top threat")
        s = f"{Nick} sent their heaviest defense at {who}"
        if g and heavy["sec"]:
            on = g["vs"] / heavy["sec"]
            rot = g["sec"] / c["sec"] if c["sec"] else 0
            if on >= rot + 0.08:
                s += f": {names.get(g['id'], 'one defender')} was on the ice for {round(100 * on)}% of his 5-on-5 time, against {round(100 * rot)}% of the game"
        out.append(s + ".")
        if heavy is not top and top["att"] < 100:
            out.append(f"That left {names.get(top['id'], 'their top-rated skater')} facing lighter defenders than rotation would give.")
    else:
        light = min(th, key=lambda t: t["att"])
        out.append(f"{Nick} spread their defense around, with {names.get(light['id'], 'one threat')} facing the lightest of it.")
    if habit and habit[1] >= HABIT_MIN and top["att"] is not None and (heavy is top or top["att"] >= 100):
        gap = top["att"] - habit[0]
        if abs(gap) >= HABIT_GAP:
            out.append(f"That’s {'more' if gap > 0 else 'less'} attention on the other team’s most dangerous skater than they usually give at home.")
    return " ".join(out)
