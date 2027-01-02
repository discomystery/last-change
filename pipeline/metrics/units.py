"""Forward lines, defense pairs and special-teams usage across a season.

Lines are chosen by 5-on-5 ice time together over a team's last ten games (fewer early in a season), then numbered
by what each line is: its players' scoring, with their 5-on-5 and power-play ice time as a second cue (see `_by_role`).

Most nights a club dresses 12 forwards and 6 defensemen, but some go with 11 and 7 (about one team-game in ten in
2026-27; Tampa Bay and Detroit nearly every night). Then one forward takes shifts on two lines, so the fourth line is
the two forwards left over plus whoever doubles up with them, and the seventh defenseman rotates through the pairs
(`shapes`, `_pick(..., share=True)`, `seventh`).
"""
from collections import defaultdict
from functools import lru_cache

import polars as pl

from pipeline.build.stints import penalty_shot
from pipeline.config import REGULAR, TABLES

UNBLOCKED = {"shot-on-goal", "missed-shot", "goal"}
WINDOW_GAMES = 10
SHRINK_MINUTES = 120  # early-season line results are pulled toward the average for that line number
DECAY = 0.5  # weight of each older game when choosing lines; tested on 2024-25 and 2025-26 (0.35-0.5 best, 1.0 = even)


def game_units(season: int) -> pl.DataFrame:
    """One row per (game, team, forward trio or defense pair): 5v5 seconds together and what happened."""
    d = TABLES / str(season)
    games = pl.read_parquet(d / "games.parquet").filter(pl.col("game_type") == REGULAR)
    ids = {g["game_id"]: (g["home_id"], g["away_id"]) for g in games.iter_rows(named=True)}
    pos = {(r["game_id"], r["player_id"]): r["pos"] for r in pl.read_parquet(d / "players.parquet").iter_rows(named=True)}
    acc: dict[tuple, dict] = defaultdict(lambda: defaultdict(float))

    def keys(gid, skaters):
        fwd = tuple(sorted(i for i in skaters if pos.get((gid, i)) in ("C", "L", "R")))
        dmen = tuple(sorted(i for i in skaters if pos.get((gid, i)) == "D"))
        return [("F", fwd), ("D", dmen)] if len(fwd) == 3 and len(dmen) == 2 else []

    for s in pl.read_parquet(d / "stints.parquet").iter_rows(named=True):
        gid = s["game_id"]
        if gid not in ids or not (s["n_home"] == 5 and s["n_away"] == 5 and s["home_goalie"] and s["away_goalie"]):
            continue
        for home, skaters in ((True, s["home_skaters"]), (False, s["away_skaters"])):
            for kind, unit in keys(gid, skaters):
                acc[(gid, ids[gid][0 if home else 1], kind, unit)]["sec"] += s["duration"]

    xg = pl.read_parquet(d / "shots_xg_own.parquet")
    events = pl.read_parquet(d / "events.parquet").filter(pl.col("type").is_in([*UNBLOCKED, "blocked-shot", "faceoff"])).join(xg, on=["game_id", "event_id"], how="left")
    for e in events.iter_rows(named=True):
        gid = e["game_id"]
        if gid not in ids or e["is_home"] is None or penalty_shot(e["situation_code"]) or not (len(e["home_on"]) == 5 and len(e["away_on"]) == 5 and e["home_goalie"] and e["away_goalie"]):
            continue
        for home, skaters in ((True, e["home_on"]), (False, e["away_on"])):
            mine = e["is_home"] == home
            for kind, unit in keys(gid, skaters):
                u = acc[(gid, ids[gid][0 if home else 1], kind, unit)]
                if e["type"] == "faceoff":
                    if e["zone"] in ("O", "D"):  # zone is from the winner's side
                        u["oz_fo" if (e["zone"] == "O") == mine else "dz_fo"] += 1
                    continue
                u["cf" if mine else "ca"] += 1
                if e["type"] in UNBLOCKED:
                    u["xgf" if mine else "xga"] += e["xg"] or 0.0
                if e["type"] == "goal":
                    u["gf" if mine else "ga"] += 1
    cols = ["sec", "cf", "ca", "xgf", "xga", "gf", "ga", "oz_fo", "dz_fo"]
    out = pl.DataFrame([{"game_id": k[0], "team_id": k[1], "kind": k[2], "unit": "-".join(map(str, k[3])), **{c: float(v.get(c, 0.0)) for c in cols}} for k, v in acc.items()])
    out = out.join(games.select("game_id", "date"), on="game_id")
    out.write_parquet(d / "game_units.parquet")
    return out


def _pick(units: pl.DataFrame, count: int, by: str = "sec", share: bool = False) -> list[dict]:
    """Most ice time first, skipping any group that shares a player with one already chosen.

    With `share` (a club dressing 11 forwards), a slot still empty once no separate group is left goes to the busiest
    group that brings in all but one new player: the fourth line is the two forwards left over and the forward who
    doubles up with them. Tampa Bay, 2026-10-15: three separate trios, then Guentzel and Point with Kucherov, who also
    played on the Cirelli line."""
    rows = list(units.sort(by, descending=True).iter_rows(named=True))
    chosen, used = [], set()
    for row in rows:
        players = set(row["unit"].split("-"))
        if players & used:
            continue
        chosen.append(row)
        used |= players
        if len(chosen) == count:
            return chosen
    if share:
        for row in rows:
            players = set(row["unit"].split("-"))
            shared = players & used
            if len(shared) == 1 and len(players) == 3 and not any(row["unit"] == c["unit"] for c in chosen):
                chosen.append({**row, "shared": int(next(iter(shared)))})
                used |= players
                if len(chosen) == count:
                    break
    return chosen


ELEVEN = 11  # forwards dressed when a club goes with seven defensemen


@lru_cache(maxsize=4)
def shapes(season: int) -> dict[tuple[int, int], tuple[int, int]]:
    """{(game, team): (forwards, defensemen) dressed}, from the game's players. Empty when that table is missing."""
    p = TABLES / str(season) / "players.parquet"
    if not p.exists():
        return {}
    t = pl.read_parquet(p, columns=["game_id", "team_id", "pos"]).group_by("game_id", "team_id").agg(
        f=pl.col("pos").is_in(["C", "L", "R"]).sum(), d=(pl.col("pos") == "D").sum())
    return {(r["game_id"], r["team_id"]): (int(r["f"]), int(r["d"])) for r in t.iter_rows(named=True)}


def eleven(season: int, gid: int, tid: int) -> bool:
    """Whether the club dressed 11 forwards (or fewer) that game."""
    return shapes(season).get((gid, tid), (12, 6))[0] <= ELEVEN


def eleven_counts(season: int) -> dict[int, tuple[int, int]]:
    """{team: (regular-season games with 11 forwards or fewer, games)} this season."""
    games = TABLES / str(season) / "games.parquet"
    if not games.exists():
        return {}
    regular = set(pl.read_parquet(games).filter(pl.col("game_type") == REGULAR)["game_id"].to_list())
    out: dict[int, list[int]] = defaultdict(lambda: [0, 0])
    for (gid, tid), (f, _) in shapes(season).items():
        if gid in regular:
            out[tid][0] += f <= ELEVEN
            out[tid][1] += 1
    return {t: (a, b) for t, (a, b) in out.items()}


def plays_eleven(n11: int, games: int) -> bool:
    """A club's habit, not a one-off: 11 forwards in at least three games and at least half of them."""
    return n11 >= 3 and 2 * n11 >= games


def seventh(units: pl.DataFrame, pairs: list[dict], dressed: set[int] | None = None) -> dict | None:
    """The defenseman left out of the three pairs (with seven dressed): his 5-on-5 time in these groups and the
    partners he played with most."""
    used = {int(p) for u in pairs for p in u["unit"].split("-")}
    time = defaultdict(float)
    with_ = defaultdict(lambda: defaultdict(float))
    for r in units.iter_rows(named=True):
        ps = [int(p) for p in r["unit"].split("-")]
        for p in ps:
            if p in used or (dressed is not None and p not in dressed):
                continue
            time[p] += r["sec"]
            for q in ps:
                if q != p:
                    with_[p][q] += r["sec"]
    if not time:
        return None
    pid = max(time, key=time.get)
    mates = sorted(with_[pid], key=lambda q: -with_[pid][q])[:2]
    return {"player": pid, "sec": time[pid], "with": mates}


def label_of(sets: dict[str, set], players, kind: str) -> str | None:
    """Which numbered line (kind "L") or pair ("P") a group on the ice is: the one holding most of it, needing two of
    three forwards or one of two defensemen. A forward listed on two lines (11 forwards dressed) counts half for each,
    so his shifts with one line's two regulars go to that line, and him with one regular from each goes to neither."""
    players = set(players)
    seen = defaultdict(int)
    for lab, members in sets.items():
        if lab[0] == kind:
            for p in members:
                seen[p] += 1
    best, score = None, 0.0
    for lab, members in sets.items():
        if lab[0] != kind:
            continue
        n = sum(1.0 if seen[p] == 1 else 0.5 for p in members & players)
        if n > score:
            best, score = lab, n
    return best if score >= (2 if kind == "L" else 1) else None


@lru_cache(maxsize=3)
def _player_games(season: int) -> pl.DataFrame | None:
    p = TABLES / str(season) / "player_game.parquet"
    return pl.read_parquet(p, columns=["game_id", "team_id", "player_id", "sec5", "sec_pp", "g", "a1", "a2"]) if p.exists() else None


POINTS_K = 20  # games of last season's scoring a player's points a game this season is pulled toward
POINTS_PRIOR = 0.4  # points a game for a player with under 20 games last season (about a typical NHL forward)
POINTS_LAST_GP = 20


@lru_cache(maxsize=2)
def _last_points(season: int) -> dict[int, float]:
    """Each player's points a game last season, for players with 20+ games in it (any club)."""
    pg = _player_games(season - 1)
    if pg is None:
        return {}
    t = pg.group_by("player_id").agg(gp=pl.len(), ppg=(pl.col("g") + pl.col("a1") + pl.col("a2")).sum() / pl.len())
    return {r["player_id"]: r["ppg"] for r in t.iter_rows(named=True) if r["gp"] >= POINTS_LAST_GP}


def _player_weight(season: int, tid: int, age: dict[int, int]) -> dict[str, tuple[float, float]]:
    """Each player's average 5-on-5 plus power-play ice time a game over the window (older games counting less, as for
    the lines) and his points a game for the club this season up to the window's last game, pulled toward last season's
    points a game with `POINTS_K` games (`POINTS_PRIOR` for a player with no full season behind him), for numbering
    lines. Penalty-kill time is left out: it lifted checking lines. Empty when the player table is not built."""
    pg = _player_games(season)
    if pg is None:
        return {}
    pg = pg.filter(pl.col("team_id") == tid)
    games = _team_games(season).filter(pl.col("team_id") == tid)
    upto = games.filter(pl.col("game_id").is_in(list(age)))["date"].max()
    so_far = games.filter(pl.col("date") <= upto)["game_id"].to_list() if upto is not None else list(age)
    pts = pg.filter(pl.col("game_id").is_in(so_far)).group_by("player_id").agg(
        n=pl.len(), p=(pl.col("g") + pl.col("a1") + pl.col("a2")).sum())
    last = _last_points(season)
    pts = {r["player_id"]: (r["p"] + last.get(r["player_id"], POINTS_PRIOR) * POINTS_K) / (r["n"] + POINTS_K) for r in pts.iter_rows(named=True)}
    w = pg.filter(pl.col("game_id").is_in(list(age))).with_columns(w=DECAY ** pl.col("game_id").replace_strict(age))
    toi = w.group_by("player_id").agg((((pl.col("sec5") + pl.col("sec_pp")) * pl.col("w")).sum() / pl.col("w").sum()).alias("toi"))
    return {str(pid): (t, pts.get(pid, last.get(pid, POINTS_PRIOR))) for pid, t in toi.iter_rows()}


@lru_cache(maxsize=2)
def _team_games(season: int) -> pl.DataFrame:
    """Each team's games in order (game_id, team_id, date), from the per-game units table."""
    return pl.read_parquet(TABLES / str(season) / "game_units.parquet", columns=["game_id", "team_id", "date"]).unique().sort("date", "game_id")


def game_lines(season: int, gu: pl.DataFrame, gid: int, team_id: int) -> list[tuple[str, str, dict]]:
    """One game's lines and pairs as (kind, label, unit row): picked by 5-on-5 time together in that game, then
    numbered the way team and preview pages number them (`_by_role`, players' recent ice time over the window ending
    with this game), so a post-game page's L1 is the same line the preview called L1."""
    games = _team_games(season).filter((pl.col("team_id") == team_id) & (pl.col("date") <= gu.filter(pl.col("game_id") == gid)["date"].max()))
    window = games.tail(WINDOW_GAMES)["game_id"].to_list()
    weight = _player_weight(season, team_id, {g: len(window) - 1 - k for k, g in enumerate(window)})
    mine = gu.filter((pl.col("game_id") == gid) & (pl.col("team_id") == team_id))
    share = eleven(season, gid, team_id)
    day = games["date"].max()
    from pipeline.metrics import line_order
    # A forward line's "unit" comes back written left wing, center, right wing (`line_order`) for the pages to list.
    lw_c_rw = lambda kind, u: {**u, "unit": "-".join(map(str, line_order.order(season, team_id, u["unit"].split("-"), day)))} if kind == "F" else u
    return [(kind, f"{tag}{i}", lw_c_rw(kind, u)) for kind, tag, count in (("F", "L", 4), ("D", "P", 3))
            for i, u in enumerate(_by_role(_pick(mine.filter(pl.col("kind") == kind), count, share=share and kind == "F"), weight), 1)]


LINE_TOI_WEIGHT = 0.25  # forward lines: ice time counts a quarter as much as scoring (both as z-scores across the club's lines)


def _by_role(chosen: list[dict], weight: dict[str, tuple[float, float]]) -> list[dict]:
    """Number the chosen lines (or pairs) so the first is the one fans and NHL.com call the first line.

    Forward lines: by their players' points a game (this season pulled toward last season, `_player_weight`), with
    the 5-on-5 plus power-play ice time of the line's two busiest players as a second cue at a quarter of the
    weight, each as a z-score across the club's lines. Ice time alone missed clubs that roll four lines (KJ,
    2026-12-18: Carolina's Aho line, with Carrier moved up from the fourth line, ranked second behind the Hall line
    by minutes; NHL.com had it first). Against NHL.com's projected first lines in 819 previews (2026-27 to Dec 18):
    this rule 86% (first half of the season 90%, second 83%; 85% with points alone or with the whole line's ice
    time), ice time alone 78% (82%, 73%), points alone 85%, minutes together (the rule before Oct 13) 60%; OT time,
    late close-game time, opening shifts and last season's ice time added nothing. Carolina's misses went from 13 of
    25 to 1. A learned model over 30 such cues (ratings, power-play unit, zone starts, results together, key moments)
    did no better on games it hadn't seen. Two checks that don't lean on NHL.com: home coaches' line matching against
    the visitors' first line reads clearer (odd/even home games r 0.78 vs 0.67) and a matchup-call backtest over this
    season held 64% of 232 calls (58% of 175 before). Following NHL.com's own last projection would match it 92%, but
    the same backtest held only 56% (labels jumped whenever a projection was or wasn't saved), so it is not used.

    Defense pairs: by ice time, then points; points did not help there (pairs matched NHL.com 76% by ice time, 75%
    with points)."""
    if not weight:
        return chosen
    vals = [[weight.get(p, (0.0, 0.0)) for p in u["unit"].split("-")] for u in chosen]
    toi = [sum(v[0] for v in vs) / len(vs) for vs in vals]
    pts = [sum(v[1] for v in vs) / len(vs) for vs in vals]
    if len(chosen) < 2 or not all(len(u["unit"].split("-")) == 3 for u in chosen):
        order = sorted(range(len(chosen)), key=lambda i: (-toi[i], -pts[i]))
        return [chosen[i] for i in order]

    def z(xs):
        m = sum(xs) / len(xs)
        sd = (sum((x - m) ** 2 for x in xs) / len(xs)) ** 0.5
        return [(x - m) / sd if sd else 0.0 for x in xs]
    core = [sum(sorted(v[0] for v in vs)[-2:]) / 2 for vs in vals]  # the line's two busiest players: a winger moved up from the fourth line doesn't drag it down
    score = [a + LINE_TOI_WEIGHT * b for a, b in zip(z(pts), z(core))]
    order = sorted(range(len(chosen)), key=lambda i: (-score[i], -toi[i]))
    return [chosen[i] for i in order]


def usual(season: int) -> dict[int, dict]:
    """Per team: numbered lines and pairs over the recent window, the last game's groups, and peer ratings."""
    gu = pl.read_parquet(TABLES / str(season) / "game_units.parquet")
    teams = {}
    for (tid,), t in gu.group_by("team_id"):
        dates = t.select("game_id", "date").unique().sort("date", "game_id")
        window = dates.tail(WINDOW_GAMES)["game_id"].to_list()
        last = dates["game_id"][-1]
        sub = t.filter(pl.col("game_id").is_in(window))
        age = {g: len(window) - 1 - k for k, g in enumerate(window)}
        sub = sub.with_columns(wsec=pl.col("sec") * DECAY ** pl.col("game_id").replace_strict(age))
        # A group's "proper" games: the games where it was one of that night's lines or pairs (picked the same way as
        # the listed ones, from that game alone). Its ice time a game is averaged over those games only.
        proper = []
        for (gid, kind), g in sub.group_by("game_id", "kind"):
            proper += [{"game_id": gid, "kind": kind, "unit": u["unit"]} for u in _pick(g, 4 if kind == "F" else 3, share=kind == "F" and eleven(season, gid, tid))]
        proper = pl.DataFrame(proper, schema={"game_id": pl.Int64, "kind": pl.String, "unit": pl.String}).with_columns(proper=pl.lit(True))
        sub = sub.join(proper, on=["game_id", "kind", "unit"], how="left").with_columns(pl.col("proper").fill_null(False))
        recent = sub.group_by("kind", "unit").agg(
            pl.exclude("game_id", "date", "team_id", "proper").sum(), gp=pl.col("proper").sum(), sec_gp=pl.col("sec").filter(pl.col("proper")).sum(),
            in_last=(pl.col("proper") & (pl.col("game_id") == last)).any())
        in_last = t.filter(pl.col("game_id") == last)
        weight = _player_weight(season, tid, age)
        shape = shapes(season).get((last, tid))
        share = eleven(season, last, tid)
        # With 11 forwards and 7 defensemen last game, the groups come from the players who dressed in it: older
        # games' trios would fill the fourth line with a forward now scratched.
        dressed = {int(p) for u in in_last["unit"].to_list() for p in u.split("-")} if share else None
        entry = {"games": len(window), "last_game": last, "units": [], "last": [], "settled": {},
                 "shape": {"f": shape[0], "d": shape[1], "eleven": sum(eleven(season, g, tid) for g in window), "of": len(window)} if shape else None,
                 "seventh": None}
        for kind, count, tag in (("F", 4, "L"), ("D", 3, "P")):
            pool = recent.filter(pl.col("kind") == kind)
            if dressed is not None:
                pool = pool.filter(pl.col("unit").map_elements(lambda u: all(int(p) in dressed for p in u.split("-")), return_dtype=pl.Boolean))
            # Lines are chosen by recent ice time together, each older game counting half as much as the one after it:
            # coaches change lines, and the latest combinations are the best guess for the next game. They are then
            # numbered by their players' ice time (`_by_role`).
            picked = _pick(pool, count, by="wsec", share=share and kind == "F")
            if kind == "D" and shape and shape[1] >= 7:
                extra = seventh(in_last.filter(pl.col("kind") == "D"), picked)
                if extra:
                    extra["gp"] = int(sub.filter((pl.col("kind") == "D") & pl.col("unit").str.contains(str(extra["player"])))["game_id"].n_unique())
                    entry["seventh"] = extra
            for i, u in enumerate(_by_role(picked, weight)):
                u["sec_pg"] = u["sec_gp"] / u["gp"] if u["gp"] else None
                u["new"] = len(window) > 1 and u["gp"] == 1 and u["in_last"]  # a line for the first time last game
                entry["units"].append({"label": f"{tag}{i + 1}", **u})
            # How settled the lineup is: the four most-used groups' share of all the team's 5v5 time in trios (or pairs).
            every = recent.filter(pl.col("kind") == kind)
            total = every["sec"].sum()
            entry["settled"][kind] = sum(u["sec"] for u in _pick(every, count, share=share and kind == "F")) / total if total else None
            entry["last"] += [{"label": f"{tag}{i + 1}", "unit": u["unit"], "sec": u["sec"], "shared": u.get("shared")}
                              for i, u in enumerate(_by_role(_pick(in_last.filter(pl.col("kind") == kind), count, share=share and kind == "F"), weight))]
        teams[tid] = entry

    # Rate each unit against the same-numbered unit on other teams, after pulling small samples toward that group's average.
    by_label = defaultdict(list)
    for tid, entry in teams.items():
        for u in entry["units"]:
            by_label[u["label"]].append(u)
    for label, group in by_label.items():
        mins = sum(u["sec"] for u in group) / 60
        mean_f, mean_a = sum(u["xgf"] for u in group) / mins * 60, sum(u["xga"] for u in group) / mins * 60
        for u in group:
            m = u["sec"] / 60
            u["minutes"] = round(m, 1)
            u["xgf60"] = (u["xgf"] / m * 60 * m + mean_f * SHRINK_MINUTES) / (m + SHRINK_MINUTES) if m else mean_f
            u["xga60"] = (u["xga"] / m * 60 * m + mean_a * SHRINK_MINUTES) / (m + SHRINK_MINUTES) if m else mean_a
            u["share"] = 100 * u["xgf60"] / (u["xgf60"] + u["xga60"])
            fo = u["oz_fo"] + u["dz_fo"]
            u["oz"] = 100 * u["oz_fo"] / fo if fo else None
        for stat, higher in (("xgf60", True), ("xga60", False), ("share", True), ("sec_pg", True), ("oz", True)):
            vals = [u[stat] for u in group if u[stat] is not None]
            for u in group:
                if u[stat] is None:
                    u[f"{stat}_pct"] = None
                    continue
                below = sum(v < u[stat] for v in vals) if higher else sum(v > u[stat] for v in vals)
                u[f"{stat}_pct"] = round(100 * (below + 0.5) / len(vals))
    for kind in ("F", "D"):
        vals = [e["settled"][kind] for e in teams.values() if e["settled"][kind] is not None]
        for e in teams.values():
            v = e["settled"][kind]
            e["settled"][f"{kind}_rank"] = None if v is None else 1 + sum(x > v for x in vals)
            e["settled"][f"{kind}_median"] = sorted(vals)[len(vals) // 2] if vals else None
    return teams


FACED_MIN_SEC = 600  # ten minutes together before a line gets a line score


def faced(season: int, teams: dict[int, dict], ratings: pl.DataFrame) -> None:
    """Line scores that allow for the opponents each line has been out against (the Competition switch).

    For each listed line and pair, every 5-on-5 stretch of the window's games with the whole group on the ice: the five
    opposing skaters' summed ratings (rapm.chained), offense and defense, averaged over the group's time together and
    compared with an average 5-on-5 stretch. Chances created get back what good defenders took off them, chances
    allowed lose what good attackers added: `xgf60_c = xgf60 + (opp_def - avg)`, `xga60_c = xga60 - (opp_off - avg)`.
    The line score is the adjusted chances created per chance allowed against the average for that line number
    (100 = an average first line, for a first line; 120 = 20% more for every chance allowed). Adds `faced` to each
    unit, in place."""
    from pipeline.metrics import rapm

    off = dict(zip(ratings["player_id"].to_list(), ratings["off"].to_list()))
    dfn = dict(zip(ratings["player_id"].to_list(), ratings["def"].to_list()))
    st = rapm.stretches(season)
    home = dict(pl.read_parquet(TABLES / str(season) / "games.parquet").select("game_id", "home_id").iter_rows())
    windows = {}
    gu =pl.read_parquet(TABLES / str(season) / "game_units.parquet").select("game_id", "team_id", "date").unique()
    for (tid,), t in gu.group_by("team_id"):
        windows[tid] = set(t.sort("date", "game_id").tail(WINDOW_GAMES)["game_id"].to_list())
    # League average opposition over all 5-on-5 time (the same for both sides of every stretch).
    tot = sum_off = sum_def = 0.0
    acc: dict[tuple[int, str], list[float]] = {}  # (team, unit) -> seconds, opp off x sec, opp def x sec
    want: dict[int, dict[int, list[tuple[frozenset, str]]]] = {}
    for tid, e in teams.items():
        groups = [(frozenset(int(p) for p in u["unit"].split("-")), u["unit"]) for u in e["units"]]
        for g in windows.get(tid, ()):
            want.setdefault(g, {})[tid] = groups
    for gid, hs, as_, d in zip(st["game_id"].to_list(), st["home_skaters"].to_list(), st["away_skaters"].to_list(), st["duration"].to_list()):
        o_h, d_h = sum(off.get(p, 0.0) for p in hs), sum(dfn.get(p, 0.0) for p in hs)
        o_a, d_a = sum(off.get(p, 0.0) for p in as_), sum(dfn.get(p, 0.0) for p in as_)
        tot += 2 * d
        sum_off += (o_h + o_a) * d
        sum_def += (d_h + d_a) * d
        for tid, groups in want.get(gid, {}).items():
            mine, oo, od = (set(hs), o_a, d_a) if home.get(gid) == tid else (set(as_), o_h, d_h)
            for ids, key in groups:
                if ids <= mine:
                    a = acc.setdefault((tid, key), [0.0, 0.0, 0.0])
                    a[0] += d
                    a[1] += oo * d
                    a[2] += od * d
    mu_off, mu_def = (sum_off / tot, sum_def / tot) if tot else (0.0, 0.0)
    by_label = defaultdict(list)
    for tid, e in teams.items():
        for u in e["units"]:
            a = acc.get((tid, u["unit"]))
            if not a or a[0] < FACED_MIN_SEC:
                u["faced"] = None
                continue
            o, dd = a[1] / a[0] - mu_off, a[2] / a[0] - mu_def
            f, ag = u["xgf60"] + dd, max(0.01, u["xga60"] - o)
            u["faced"] = {"sec": a[0], "opp_off": o, "opp_def": dd, "xgf60": f, "xga60": ag, "share": 100 * f / (f + ag)}
            by_label[u["label"]].append(u["faced"])
    for label, group in by_label.items():
        mean = sum(x["xgf60"] / x["xga60"] for x in group) / len(group)
        for x in group:
            x["score"] = 100 * x["xgf60"] / x["xga60"] / mean
        for stat, higher in (("xgf60", True), ("xga60", False), ("share", True), ("score", True), ("opp_off", True)):
            vals = [x[stat] for x in group]
            for x in group:
                below = sum(v < x[stat] for v in vals) if higher else sum(v > x[stat] for v in vals)
                x[f"{stat}_pct"] = round(100 * (below + 0.5) / len(vals))


def special_usage(season: int) -> pl.DataFrame:
    """Per player and team: share of the team's power-play and penalty-kill time he was on for, in games he dressed."""
    d = TABLES / str(season)
    games = pl.read_parquet(d / "games.parquet").filter(pl.col("game_type") == REGULAR)
    ids = {g["game_id"]: (g["home_id"], g["away_id"]) for g in games.iter_rows(named=True)}
    dressed = pl.read_parquet(d / "toi_check.parquet").filter(~pl.col("goalie") & (pl.col("shift_toi") > 0)).select("game_id", "player_id")
    player = defaultdict(lambda: defaultdict(float))
    team = defaultdict(lambda: defaultdict(float))
    for s in pl.read_parquet(d / "stints.parquet").iter_rows(named=True):
        gid = s["game_id"]
        if gid not in ids or not (s["home_goalie"] and s["away_goalie"]):
            continue
        for home in (True, False):
            own, opp = (s["n_home"], s["n_away"]) if home else (s["n_away"], s["n_home"])
            kind = "pp" if (own, opp) == (5, 4) else "pk" if (own, opp) == (4, 5) else None
            if kind is None:
                continue
            tid = ids[gid][0 if home else 1]
            team[(gid, tid)][kind] += s["duration"]
            for pid in s["home_skaters"] if home else s["away_skaters"]:
                player[(gid, tid, pid)][kind] += s["duration"]
    team_of = {}
    for r in pl.read_parquet(d / "players.parquet").iter_rows(named=True):
        team_of[(r["game_id"], r["player_id"])] = r["team_id"]
    tot = defaultdict(lambda: defaultdict(float))
    for r in dressed.iter_rows(named=True):
        gid, pid = r["game_id"], r["player_id"]
        tid = team_of.get((gid, pid))
        if tid is None or gid not in ids:
            continue
        k = (tid, pid)
        tot[k]["gp"] += 1
        for kind in ("pp", "pk"):
            tot[k][kind] += player.get((gid, tid, pid), {}).get(kind, 0.0)
            tot[k][f"team_{kind}"] += team.get((gid, tid), {}).get(kind, 0.0)
    return pl.DataFrame([{"team_id": k[0], "player_id": k[1], "gp": int(v["gp"]), "pp_share": v["pp"] / v["team_pp"] if v["team_pp"] else 0.0,
                          "pk_share": v["pk"] / v["team_pk"] if v["team_pk"] else 0.0, "pp_min": v["pp"] / 60, "pk_min": v["pk"] / 60} for k, v in tot.items()])


def depth_table(season: int) -> pl.DataFrame:
    """Per team-game: how much of the forwards' 5v5 ice time went to the six least-used forwards that night, and how
    many forwards dressed (`fwds`). With 11 forwards the bottom six are only five players, so that share is low by
    design; the depth trait counts 12-forward games only (`team_style.per_game`)."""
    d = TABLES / str(season)
    st = pl.read_parquet(d / "stints.parquet").filter((pl.col("n_home") == 5) & (pl.col("n_away") == 5) & pl.col("home_goalie").is_not_null() & pl.col("away_goalie").is_not_null())
    pos = pl.read_parquet(d / "players.parquet").select("game_id", "player_id", "team_id", "pos")
    long = pl.concat([st.select("game_id", "duration", pl.col(c).alias("player_id")).explode("player_id") for c in ("home_skaters", "away_skaters")])
    toi = long.group_by("game_id", "player_id").agg(pl.col("duration").sum().alias("sec")).join(pos, on=["game_id", "player_id"]).filter(pl.col("pos").is_in(["C", "L", "R"]))
    toi = toi.with_columns(rank=pl.col("sec").rank("ordinal", descending=True).over("game_id", "team_id"))
    out = toi.group_by("game_id", "team_id").agg(pl.col("sec").filter(pl.col("rank") > 6).sum().cast(pl.Float64).alias("bottom6_sec"), pl.col("sec").sum().cast(pl.Float64).alias("fwd_sec"))
    dressed = pos.group_by("game_id", "team_id").agg(fwds=pl.col("pos").is_in(["C", "L", "R"]).sum().cast(pl.Int64))
    out = out.join(dressed, on=["game_id", "team_id"], how="left")
    out.write_parquet(d / "depth.parquet")
    return out


def _faceoff_specialist(draws: dict, stays: dict, swaps: list, toi: dict) -> dict | None:
    """A player sent out mainly to take power-play draws, who then changes for a regular.

    He must take a large share of the team's power-play faceoffs, stay out for much shorter stretches than the
    regulars, and usually be replaced one-for-one in the middle of the power play.
    """
    total = sum(draws.values())
    if total < 8:
        return None
    regulars = sorted(toi, key=lambda p: -toi[p])[:6]
    # Check every heavy draw-taker, not just the busiest: over a full season the top centre takes the most draws
    # and is a regular, while the specialist sits second.
    for pid in sorted(draws, key=lambda p: -draws[p]):
        if draws[pid] / total < 0.25:
            break
        mine = [x for x in stays.get(pid, []) if x > 0]
        others = [x for p in regulars if p != pid for x in stays.get(p, []) if x > 0]
        exits = [on for off, on, _ in swaps if off == pid]
        if not mine or not others or len(exits) < max(3, 0.3 * len(mine)):
            continue
        avg, usual = sum(mine) / len(mine), sum(others) / len(others)
        if avg > 0.65 * usual:
            continue
        by = defaultdict(int)
        for on in exits:
            by[on] += 1
        return {"player": pid, "draw_pct": round(100 * draws[pid] / total), "draws": draws[pid], "avg_stay": round(avg), "usual_stay": round(usual),
                "replaced_by": sorted(by.items(), key=lambda kv: -kv[1])[:3], "exits": len(exits)}
    return None


def _quarterback_units(spans: list, toi: dict, is_d: dict, *, total_sec: float, specialist: dict | None = None, swaps: list = ()) -> tuple[list[frozenset], list[int], dict]:
    """Two power-play units, each anchored on its quarterback. Returns (member sets, anchors, stand-ins).

    If the team uses a faceoff specialist, his time is credited to the regular who replaces him with each unit,
    and he is reported alongside that player rather than as a member.
    """
    if not toi:
        return [], [], {}

    def pick_anchor(times: dict, pool_sec: float, exclude: set) -> int | None:
        cands = {p: t for p, t in times.items() if p not in exclude}
        if not cands:
            return None
        dmen = {p: t for p, t in cands.items() if is_d.get(p)}
        # Use a defenseman when one clearly runs things; a five-forward unit is anchored on its busiest player.
        if dmen and max(dmen.values()) >= 0.25 * pool_sec:
            return max(dmen, key=dmen.get)
        return max(cands, key=cands.get)

    a1 = pick_anchor(toi, total_sec, set())
    off = defaultdict(float)
    off_sec = 0.0
    for sec, on in spans:
        if a1 not in on:
            off_sec += sec
            for p in on:
                off[p] += sec
    a2 = pick_anchor(off, off_sec, {a1}) if off_sec else None
    anchors = [a for a in (a1, a2) if a is not None]
    spec = specialist["player"] if specialist else None
    members, stand_for = [], {}
    for k, a in enumerate(anchors):
        other = anchors[1 - k] if len(anchors) == 2 else None
        shared = defaultdict(float)
        for sec, on in spans:
            if a in on and other not in on:
                for p in on:
                    if p != a:
                        shared[p] += sec
        if spec is not None and spec in shared:
            # Who comes on for the specialist while this quarterback is out?
            incoming = defaultdict(int)
            for off_p, on_p, after in swaps:
                if off_p == spec and a in after and other not in after:
                    incoming[on_p] += 1
            if incoming:
                heir = max(incoming, key=incoming.get)
                shared[heir] += shared.pop(spec)
                stand_for[(k, heir)] = spec
            else:
                shared.pop(spec)
        mates = sorted((p for p in shared if p not in anchors), key=lambda p: -shared[p])[:4]
        members.append(frozenset([a, *mates]))
    stand_for = {key: v for key, v in stand_for.items() if key[1] in members[key[0]]}
    return members, anchors, stand_for


def special_units(season: int) -> dict[int, dict]:
    """Power-play and penalty-kill units over the recent window, with player roles and a shot map.

    Power play: a unit is built around its quarterback, the defenseman running it from the blue line (the way a fan
    tells the units apart). PP1's quarterback is the defenseman with the most power-play time; PP2's is the one with
    the most time while the first is off. Each unit is its quarterback plus the four skaters most often out with him.
    A forward who stays out for both units is listed on both. Each moment is credited to the unit whose quarterback
    is on the ice. Penalty kill: the two forwards and two defensemen who kill most, then the next two of each.
    """
    seasons = [season - 1, season]
    d = TABLES / str(season)
    games = pl.read_parquet(d / "games.parquet").filter(pl.col("game_type") == REGULAR)
    ids = {g["game_id"]: (g["home_id"], g["away_id"]) for g in games.iter_rows(named=True)}
    stints = pl.read_parquet(d / "stints.parquet")
    have = set(stints["game_id"].unique().to_list())
    recent = {}
    for tid in set(games["home_id"]) | set(games["away_id"]):
        mine = games.filter((pl.col("home_id") == tid) | (pl.col("away_id") == tid)).sort("date", "game_id")["game_id"].to_list()
        recent[tid] = set([g for g in mine if g in have][-WINDOW_GAMES:])

    is_d = {r["player_id"]: r["pos"] == "D" for r in pl.read_parquet(d / "players.parquet").iter_rows(named=True)}
    spans = defaultdict(list)  # (team, kind) -> [(seconds, skaters)]
    swaps = defaultdict(list)  # team -> [(player off, player on, skaters after)] for one-for-one changes mid power play
    stays = defaultdict(lambda: defaultdict(list))  # team -> player -> lengths of each unbroken power-play appearance
    open_run, last_pp = {}, {}
    for s in stints.sort("game_id", "start").iter_rows(named=True):
        gid = s["game_id"]
        if gid not in ids or not (s["home_goalie"] and s["away_goalie"]):
            last_pp.pop(ids.get(gid, (None, None))[0], None)
            last_pp.pop(ids.get(gid, (None, None))[1], None)
            continue
        for home in (True, False):
            own, opp = (s["n_home"], s["n_away"]) if home else (s["n_away"], s["n_home"])
            kind = "pp" if (own, opp) == (5, 4) else "pk" if (own, opp) == (4, 5) else None
            tid = ids[gid][0 if home else 1]
            if kind and gid in recent[tid]:
                spans[(tid, kind)].append((s["duration"], frozenset(s["home_skaters"] if home else s["away_skaters"])))
            if gid not in recent[tid]:
                continue
            now = frozenset(s["home_skaters"] if home else s["away_skaters"]) if kind == "pp" else None
            prev = last_pp.get(tid)
            carried = prev is not None and prev[0] == gid and prev[1] == s["start"]
            runs = open_run.setdefault(tid, {})
            if now is None or not carried:
                for pid, sec in runs.items():
                    stays[tid][pid].append(sec)
                runs.clear()
            if now is not None:
                if carried:
                    off, on = prev[2] - now, now - prev[2]
                    if len(off) == 1 and len(on) == 1:
                        swaps[tid].append((next(iter(off)), next(iter(on)), now))
                    for pid in off:
                        stays[tid][pid].append(runs.pop(pid, 0.0))
                for pid in now:
                    runs[pid] = runs.get(pid, 0.0) + s["duration"]
                last_pp[tid] = (gid, s["end"], now)
            else:
                last_pp.pop(tid, None)

    # Who takes the power-play faceoffs.
    draws = defaultdict(lambda: defaultdict(int))
    fo = pl.read_parquet(d / "events.parquet").filter(pl.col("type") == "faceoff")
    for e in fo.iter_rows(named=True):
        gid = e["game_id"]
        if gid not in ids or not (e["home_goalie"] and e["away_goalie"]):
            continue
        for home in (True, False):
            own, opp = (e["home_on"], e["away_on"]) if home else (e["away_on"], e["home_on"])
            tid = ids[gid][0 if home else 1]
            if (len(own), len(opp)) == (5, 4) and gid in recent[tid]:
                taker = e["p1"] if e["p1"] in own else e["p2"] if e["p2"] in own else None
                if taker:
                    draws[tid][taker] += 1

    # Role tags read each player's own power-play shots and assists over this season and last, but only with the team
    # he plays for now: a player who has changed teams is judged on his new role, not his old one.
    current = pl.read_parquet(d / "players.parquet").join(games.select("game_id", "date"), on="game_id").sort("date", "game_id").unique("player_id", keep="last")
    now_team = dict(zip(current["player_id"].to_list(), current["team_id"].to_list()))
    ind = defaultdict(lambda: defaultdict(float))
    shots = defaultdict(list)
    chances = defaultdict(list)  # (team, kind) -> [(xg, skaters)] in the window
    for yr in seasons:
        dd = TABLES / str(yr)
        g2 = pl.read_parquet(dd / "games.parquet").filter(pl.col("game_type") == REGULAR)
        id2 = {g["game_id"]: (g["home_id"], g["away_id"]) for g in g2.iter_rows(named=True)}
        ppos = {(r["game_id"], r["player_id"]): r["pos"] for r in pl.read_parquet(dd / "players.parquet").iter_rows(named=True)}
        ev = pl.read_parquet(dd / "events.parquet").filter(pl.col("type").is_in([*UNBLOCKED, "blocked-shot"])).join(pl.read_parquet(dd / "shots_xg_own.parquet"), on=["game_id", "event_id"], how="left").sort("game_id", "sort")
        for e in ev.iter_rows(named=True):
            gid, home = e["game_id"], e["is_home"]
            if gid not in id2 or home is None or penalty_shot(e["situation_code"]) or not (e["home_goalie"] and e["away_goalie"]):
                continue
            own, opp = (e["home_on"], e["away_on"]) if home else (e["away_on"], e["home_on"])
            if (len(own), len(opp)) != (5, 4):
                continue
            tid, opp_tid = id2[gid][0 if home else 1], id2[gid][1 if home else 0]
            xg = e["xg"] or 0.0
            mine = now_team.get(e["p1"], tid) == tid
            p = ind[e["p1"]] if mine else defaultdict(float)  # with another team: not counted toward his tags
            p["att"] += 1
            p["ixg"] += xg
            if e["x_norm"] is not None:
                p["close"] += ((89 - e["x_norm"]) ** 2 + e["y_norm"] ** 2) ** 0.5 <= 15
                p["located"] += 1
            p["is_d"] = ppos.get((gid, e["p1"])) == "D"
            if e["type"] == "goal" and e["p2"] and now_team.get(e["p2"], tid) == tid:
                ind[e["p2"]]["a1"] += 1
            if e["type"] in UNBLOCKED and e["x_norm"] is not None:
                shots[tid].append({"x": int(e["x_norm"]), "y": int(e["y_norm"]), "xg": round(xg, 3), "game_id": gid, "p": e["p1"]})
            if yr == season and e["type"] in UNBLOCKED:
                if gid in recent.get(tid, ()):
                    chances[(tid, "pp")].append((xg, frozenset(own)))
                if gid in recent.get(opp_tid, ()):
                    chances[(opp_tid, "pk")].append((xg, frozenset(opp)))

    def owner(members: list[frozenset], on: frozenset) -> int | None:
        counts = [len(m & on) for m in members]
        return None if not members or max(counts) == 0 else counts.index(max(counts))

    out, pool = {}, {"pp": [0.0, 0.0], "pk": [0.0, 0.0]}
    for tid in recent:
        entry = {"games": len(recent[tid]), "pp": [], "pk": [], "shots": sorted(shots.get(tid, []), key=lambda s: s["game_id"])[-140:]}
        for kind, size in (("pp", 5), ("pk", 4)):
            toi = defaultdict(float)
            for sec, on in spans[(tid, kind)]:
                for pid in on:
                    toi[pid] += sec
            ranked = sorted(toi, key=lambda p: -toi[p])
            anchors, stand_for = [], {}
            if kind == "pk":
                # A kill is two forwards and two defensemen, so rank each position separately.
                fwd = [p for p in ranked if not is_d.get(p, False)]
                dmen = [p for p in ranked if is_d.get(p, False)]
                members = [frozenset(fwd[i * 2:(i + 1) * 2] + dmen[i * 2:(i + 1) * 2]) for i in range(2) if len(fwd) >= (i + 1) * 2 and len(dmen) >= (i + 1) * 2]
            else:
                specialist = _faceoff_specialist(draws[tid], stays[tid], swaps[tid], toi)
                members, anchors, stand_for = _quarterback_units(spans[(tid, kind)], toi, is_d, total_sec=sum(sec for sec, _ in spans[(tid, kind)]), specialist=specialist, swaps=swaps[tid])
                entry["faceoff"] = specialist
            total = sum(sec for sec, _ in spans[(tid, kind)])
            secs, xgs = [0.0] * len(members), [0.0] * len(members)

            def credit(on):
                if kind == "pp":
                    there = [a in on for a in anchors]
                    if sum(there) == 1:
                        return there.index(True)
                return owner(members, on)

            for sec, on in spans[(tid, kind)]:
                if (k := credit(on)) is not None:
                    secs[k] += sec
            for xg, on in chances[(tid, kind)]:
                if (k := credit(on)) is not None:
                    xgs[k] += xg
            pool[kind][0] += sum(xgs)
            pool[kind][1] += sum(secs)
            for k, m in enumerate(members):
                players = sorted(m, key=lambda p: (is_d.get(p, False) if kind == "pk" else p != anchors[k], -toi[p]))
                roles = {}
                if kind == "pp":
                    if is_d.get(anchors[k]):
                        roles[anchors[k]] = "Quarterback"
                    shooters = sorted((p for p in players if p not in roles), key=lambda p: -(ind.get(p, {}).get("ixg", 0.0)))
                    if ind.get(shooters[0], {}).get("att", 0) >= 8:
                        roles[shooters[0]] = "Trigger"
                    passers = sorted((p for p in players if p not in roles), key=lambda p: -(ind.get(p, {}).get("a1", 0.0)))
                    if passers and ind.get(passers[0], {}).get("a1", 0) >= 3:
                        roles[passers[0]] = "Distributor"
                    for pid in players:
                        q = ind.get(pid)
                        if pid in roles or not q or q["att"] < 8:
                            continue
                        if q.get("is_d") and pid != anchors[k]:
                            roles[pid] = "Point"
                        elif q["located"] and q["close"] / q["located"] >= 0.4:
                            roles[pid] = "Net-front"
                both = [p for p in players if kind == "pp" and sum(p in mm for mm in members) > 1]
                entry[kind].append({"label": f"{kind.upper()}{k + 1}", "players": players, "roles": {str(p): roles.get(p) for p in players}, "both": both,
                                    "after_draw": {str(p): stand_for[(k, p)] for p in players if kind == "pp" and (k, p) in stand_for}, "minutes": round(secs[k] / 60, 1), "seconds": round(secs[k]),
                                    "share": round(100 * secs[k] / total) if total else 0, "_xg": xgs[k], "_sec": secs[k]})
        out[tid] = entry
    for kind, higher in (("pp", True), ("pk", False)):
        mean = pool[kind][0] / pool[kind][1] * 3600
        for e in out.values():
            for u in e[kind]:
                m = u.pop("_sec") / 60
                u["rate"] = round((u.pop("_xg") + mean / 60 * 20) / (m + 20) * 60, 2)  # 20 minutes of league-average weight
        for i in range(2):
            vals = [e[kind][i]["rate"] for e in out.values() if len(e[kind]) > i]
            for e in out.values():
                if len(e[kind]) > i:
                    v = e[kind][i]["rate"]
                    below = sum(x < v for x in vals) if higher else sum(x > v for x in vals)
                    e[kind][i]["pct"] = round(100 * (below + 0.5) / len(vals))
    return out


def matchups(season: int, usual_units: dict[int, dict]) -> dict[int, dict]:
    """Who each line and pair plays against at 5v5: share of its ice time spent facing each opposing forward line.

    Both teams' groups are their usual numbered lines; a group on the ice counts as a given line when at least two of
    its three forwards (or both defensemen, else one) belong to it. Split by all games, home and road, because the
    home coach changes last and so chooses the matchups.
    """
    d = TABLES / str(season)
    games = pl.read_parquet(d / "games.parquet").filter(pl.col("game_type") == REGULAR)
    ids = {g["game_id"]: (g["home_id"], g["away_id"]) for g in games.iter_rows(named=True)}
    pos = {(r["game_id"], r["player_id"]): r["pos"] for r in pl.read_parquet(d / "players.parquet").iter_rows(named=True)}
    sets = {tid: {u["label"]: {int(x) for x in u["unit"].split("-")} for u in e["units"]} for tid, e in usual_units.items()}

    def label(tid: int, players: set, kind: str) -> str | None:
        return label_of(sets.get(tid, {}), players, kind)

    acc = defaultdict(lambda: defaultdict(float))  # (team, venue) -> (own label, opp label) -> seconds
    played = defaultdict(set)
    for s in pl.read_parquet(d / "stints.parquet").iter_rows(named=True):
        gid = s["game_id"]
        if gid not in ids or not (s["n_home"] == 5 and s["n_away"] == 5 and s["home_goalie"] and s["away_goalie"]):
            continue
        sides = {}
        for home, skaters in ((True, s["home_skaters"]), (False, s["away_skaters"])):
            tid = ids[gid][0 if home else 1]
            fwd = {p for p in skaters if pos.get((gid, p)) in ("C", "L", "R")}
            dmen = {p for p in skaters if pos.get((gid, p)) == "D"}
            sides[home] = (tid, label(tid, fwd, "L") if len(fwd) == 3 else None, label(tid, dmen, "P") if len(dmen) == 2 else None)
        for home in (True, False):
            tid, own_f, own_d = sides[home]
            _, opp_f, _ = sides[not home]
            if opp_f is None:
                continue
            for venue in ("all", "home" if home else "road"):
                played[(tid, venue)].add(gid)
                for own in (own_f, own_d):
                    if own:
                        acc[(tid, venue)][(own, opp_f)] += s["duration"]
    out = {}
    cols = ["L1", "L2", "L3", "L4"]
    for tid in usual_units:
        entry = {}
        for venue in ("all", "home", "road"):
            cells = acc.get((tid, venue), {})
            block = {"games": len(played.get((tid, venue), ())), "rows": []}
            for kind, rows in (("L", cols), ("P", ["P1", "P2", "P3"])):
                total = sum(v for (own, _), v in cells.items() if own[0] == kind)
                expected = [sum(v for (own, opp), v in cells.items() if own[0] == kind and opp == c) / total * 100 if total else 0.0 for c in cols]
                for r in rows:
                    row_sec = sum(cells.get((r, c), 0.0) for c in cols)
                    block["rows"].append({"label": r, "minutes": round(row_sec / 60, 1), "seconds": round(row_sec), "share": [round(100 * cells.get((r, c), 0.0) / row_sec) if row_sec else None for c in cols],
                                          "expected": [round(x) for x in expected]})
            entry[venue] = block
        out[tid] = entry
    return out


KILL_MIN_SEC = 30  # kills shorter than this (a quick goal, an offsetting call) say little about who starts them


def pk_roles(season: int) -> dict[int, dict]:
    """Penalty-kill roles over each team's recent window, instead of fixed units (PK groupings are loose: the most common
    exact foursome covers only about 11% of a team's shorthanded time). A kill is one unbroken shorthanded stretch.

    Starter: in at least 40% of the team's kills and on the ice when most of them begin (usually the defensive-zone draw).
    Second wave: in at least 40% of kills but usually comes on after the first change.
    Spot duty: in 10-40% of kills, at 20+ seconds a kill. "Takes the draw": wins or loses the opening faceoff in at least half the kills he starts.
    """
    d = TABLES / str(season)
    games = pl.read_parquet(d / "games.parquet").filter(pl.col("game_type") == REGULAR)
    ids = {g["game_id"]: (g["home_id"], g["away_id"]) for g in games.iter_rows(named=True)}
    stints = pl.read_parquet(d / "stints.parquet").filter(pl.col("game_id").is_in(list(ids))).sort("game_id", "start")
    have = set(stints["game_id"].unique().to_list())
    recent = {}
    for tid in set(games["home_id"]) | set(games["away_id"]):
        mine = games.filter((pl.col("home_id") == tid) | (pl.col("away_id") == tid)).sort("date", "game_id")["game_id"].to_list()
        recent[tid] = set([g for g in mine if g in have][-WINDOW_GAMES:])
    pos = {(r["game_id"], r["player_id"]): r["pos"] for r in pl.read_parquet(d / "players.parquet").iter_rows(named=True)}
    draws = {}
    for e in pl.read_parquet(d / "events.parquet").filter(pl.col("type") == "faceoff").iter_rows(named=True):
        draws.setdefault((e["game_id"], e["sec"]), (e["p1"], e["p2"]))

    kills = []  # (team, game, start, end, [(seconds, skaters)])
    for (gid,), g in stints.group_by("game_id", maintain_order=True):
        for home in (True, False):
            tid = ids[gid][0 if home else 1]
            if gid not in recent[tid]:
                continue
            cur = None
            for s in g.iter_rows(named=True):
                own, opp = (s["n_home"], s["n_away"]) if home else (s["n_away"], s["n_home"])
                short = s["home_goalie"] is not None and s["away_goalie"] is not None and 3 <= own < opp
                on = s["home_skaters"] if home else s["away_skaters"]
                if short and cur is not None and s["start"] == cur[3]:
                    cur[4].append((s["duration"], on))
                    cur[3] = s["end"]
                elif short:
                    if cur:
                        kills.append(cur)
                    cur = [tid, gid, s["start"], s["end"], [(s["duration"], on)]]
                else:
                    if cur:
                        kills.append(cur)
                    cur = None
            if cur:
                kills.append(cur)

    out: dict[int, dict] = {}
    for tid, gid, start, end, parts in kills:
        if end - start < KILL_MIN_SEC:
            continue
        team = out.setdefault(tid, {"kills": 0, "players": defaultdict(lambda: {"kills": 0, "starts": 0, "sec": 0.0, "draws": 0, "pos": None})})
        team["kills"] += 1
        first = set(parts[0][1])
        opener = draws.get((gid, start))
        seen = set()
        for sec, on in parts:
            for p in on:
                rec = team["players"][p]
                rec["sec"] += sec
                rec["pos"] = rec["pos"] or pos.get((gid, p))
                if p not in seen:
                    seen.add(p)
                    rec["kills"] += 1
                    if p in first:
                        rec["starts"] += 1
                        if opener and p in opener:
                            rec["draws"] += 1
    result = {}
    for tid, team in out.items():
        n = team["kills"]
        rows = []
        for pid, r in team["players"].items():
            share = r["kills"] / n
            if share < 0.10 or r["sec"] / r["kills"] < 20:
                continue  # also skips players who only hop on as the penalty runs out
            start_rate = r["starts"] / r["kills"]
            role = ("starter" if start_rate >= 0.5 else "second") if share >= 0.4 else "spot"
            rows.append({"id": pid, "d": r["pos"] == "D", "kills_in": r["kills"], "starts": r["starts"], "sec": round(r["sec"]), "per_kill": round(r["sec"] / r["kills"]),
                         "role": role, "draw": r["starts"] >= 3 and r["draws"] >= 0.5 * r["starts"]})
        order = {"starter": 0, "second": 1, "spot": 2}
        rows.sort(key=lambda x: (order[x["role"]], x["d"], -x["sec"]))
        result[tid] = {"kills": n, "players": rows}
    return result


DEPLOY_MIN_DRAWS = 60  # each group's 5-on-5 attacking- or defensive-zone faceoffs before a team is ranked


def deployment(season: int) -> dict[int, dict]:
    """How much a coach shelters his top forwards: the share of 5-on-5 attacking- and defensive-zone faceoffs that the
    night's three busiest forwards (by 5-on-5 ice time) start in the attacking zone, minus the same share for the bottom six.

    Tested 2023-25: the gap repeats from one half of a season to the other (r 0.80-0.84) and from year to year (0.63-0.70);
    the league average is about +7 points. Split home and road, since the home coach has the last change.
    """
    d = TABLES / str(season)
    games = pl.read_parquet(d / "games.parquet").filter(pl.col("game_type") == REGULAR).select("game_id", "home_id", "away_id")
    f = (pl.read_parquet(d / "events.parquet", columns=["game_id", "type", "zone", "is_home", "situation_code", "home_on", "away_on"])
         .filter((pl.col("type") == "faceoff") & (pl.col("situation_code") == "1551") & (pl.col("zone") != "N"))
         .join(games, on="game_id")
         .with_columns(home_oz=(pl.col("zone") == "O") == pl.col("is_home")))  # zone is from the winner's side
    if f.is_empty():
        return {}
    rows = pl.concat([
        f.select("game_id", pl.col("home_id").alias("team_id"), pl.col("home_on").alias("on"), pl.col("home_oz").alias("oz"), pl.lit(True).alias("home")),
        f.select("game_id", pl.col("away_id").alias("team_id"), pl.col("away_on").alias("on"), (~pl.col("home_oz")).alias("oz"), pl.lit(False).alias("home")),
    ]).explode("on").rename({"on": "player_id"})
    pg = (pl.read_parquet(d / "player_game.parquet", columns=["game_id", "team_id", "player_id", "pos", "sec5"])
          .filter(~pl.col("pos").is_in(["D", "G"]))
          .with_columns(rk=pl.col("sec5").rank("ordinal", descending=True).over("game_id", "team_id")))
    rows = (rows.join(pg.select("game_id", "team_id", "player_id", "rk"), on=["game_id", "team_id", "player_id"])
            .with_columns(grp=pl.when(pl.col("rk") <= 3).then(pl.lit("top")).when(pl.col("rk") >= 7).then(pl.lit("bottom")).otherwise(None))
            .drop_nulls("grp"))

    def gaps(df: pl.DataFrame) -> dict[int, dict]:
        q = df.group_by("team_id", "grp").agg(oz=pl.col("oz").mean(), n=pl.len())
        out = {}
        for (tid,), g in q.group_by("team_id"):
            by = {r["grp"]: r for r in g.iter_rows(named=True)}
            if "top" in by and "bottom" in by:
                top, bot = by["top"], by["bottom"]
                out[tid] = {"top": top["oz"], "bottom": bot["oz"], "gap": top["oz"] - bot["oz"], "n_top": top["n"], "n_bottom": bot["n"]}
        return out

    every, home, road = gaps(rows), gaps(rows.filter(pl.col("home"))), gaps(rows.filter(~pl.col("home")))
    games_n = dict(rows.group_by("team_id").agg(pl.col("game_id").n_unique()).iter_rows())
    ranked = sorted((t for t, v in every.items() if min(v["n_top"], v["n_bottom"]) >= DEPLOY_MIN_DRAWS), key=lambda t: -every[t]["gap"])
    gaps_ranked = [every[t]["gap"] for t in ranked]
    median = sorted(gaps_ranked)[len(gaps_ranked) // 2] if gaps_ranked else None
    result = {}
    for tid, v in every.items():
        rank = ranked.index(tid) + 1 if tid in ranked else None
        result[tid] = {**v, "games": games_n.get(tid, 0), "rank": rank, "of": len(ranked),
                       "pct": None if rank is None else round(100 * sum(g < v["gap"] for g in gaps_ranked) / max(1, len(gaps_ranked) - 1)),
                       "median": median, "home": home.get(tid), "road": road.get(tid)}
    return result


DEPLOY_K_GAMES = 10  # games of last season's lean that this season's is pulled toward (split-half r 0.8 over 41 games)


def deployment_blend(season: int) -> dict[int, dict]:
    """This season's lean pulled toward the team's own from last season (year to year r 0.63-0.70), ranked on the blend."""
    now, before = deployment(season), deployment(season - 1)
    out = {}
    for tid, v in now.items():
        last = before.get(tid)
        k = DEPLOY_K_GAMES if last else 0
        blend = (v["games"] * v["gap"] + k * (last["gap"] if last else 0)) / (v["games"] + k)
        out[tid] = {**v, "last": None if last is None else last["gap"], "blend": blend}
    order = sorted(out, key=lambda t: -out[t]["blend"])
    values = sorted(o["blend"] for o in out.values())
    for i, tid in enumerate(order):
        out[tid]["blend_rank"] = i + 1
        out[tid]["blend_pct"] = round(100 * sum(x < out[tid]["blend"] for x in values) / max(1, len(values) - 1))
    out_median = values[len(values) // 2] if values else None
    for o in out.values():
        o["blend_median"] = out_median
    return out


@lru_cache(maxsize=4)
def shift_starts(season: int) -> pl.DataFrame:
    """Every 5-on-5 shift that began with a faceoff in either end (Role card, Sora 2026-10-28): one row per game,
    team and skater with how many started in the attacking zone (`oz`) and the defensive zone (`dz`), and whether the
    team was at home. A shift start is a skater who came on for the draw, i.e. was not on the ice just before it, so
    it is his coach's choice; faceoffs his own play caused while he stayed out (his shot saved, an icing against him)
    are not counted. Neutral-zone draws are left out. Tested 2024-26: the share repeats from one half of a season to
    the other (see ZONE_MIN_STARTS)."""
    d = TABLES / str(season)
    games = pl.read_parquet(d / "games.parquet").filter(pl.col("game_type") == REGULAR).select("game_id", "home_id", "away_id")
    fo = (pl.read_parquet(d / "events.parquet", columns=["game_id", "sec", "type", "zone", "is_home"])
          .filter((pl.col("type") == "faceoff") & (pl.col("zone") != "N"))
          .unique(["game_id", "sec"], keep="first")
          .select("game_id", pl.col("sec").alias("start"), home_oz=(pl.col("zone") == "O") == pl.col("is_home")))  # zone is from the winner's side
    st = pl.read_parquet(d / "stints.parquet").join(games.select("game_id"), on="game_id").sort("game_id", "start")
    st = st.with_columns(
        prev_h=pl.col("home_skaters").shift(1).over("game_id"), prev_a=pl.col("away_skaters").shift(1).over("game_id"),
        prev_end=pl.col("end").shift(1).over("game_id"))
    st = st.filter((pl.col("n_home") == 5) & (pl.col("n_away") == 5) & pl.col("home_goalie").is_not_null() & pl.col("away_goalie").is_not_null()).join(
        fo, on=["game_id", "start"]).join(games, on="game_id")
    rows = []
    for r in st.iter_rows(named=True):
        joined = r["prev_end"] == r["start"]
        for side, team, oz in (("h", r["home_id"], r["home_oz"]), ("a", r["away_id"], not r["home_oz"])):
            now = r["home_skaters" if side == "h" else "away_skaters"]
            before = set((r[f"prev_{side}"] or []) if joined else [])
            for p in now:
                if p not in before:
                    rows.append((r["game_id"], team, p, side == "h", int(oz), int(not oz)))
    schema = {"game_id": pl.Int64, "team_id": pl.Int64, "player_id": pl.Int64, "home": pl.Boolean, "oz": pl.Int64, "dz": pl.Int64}
    if not rows:
        return pl.DataFrame(schema=schema)
    return pl.DataFrame(rows, schema=schema, orient="row").group_by("game_id", "team_id", "player_id", "home").agg(pl.col("oz", "dz").sum())


def usage(season: int, usual_units: dict[int, dict], only: set[int] | None = None) -> dict[int, dict]:
    """How each listed line and pair is used at 5-on-5 with both goalies in, over the whole season (role tags, KJ
    2027-01-02): time against the opponents' top two forward lines (`top`, against what rotation would give: the team's
    overall share of time against those lines), and shifts begun by coming on for a faceoff in either end (`oz`, `dz`;
    the coach's choice, as in `shift_starts`). A forward line counts when two of its three are on (`label_of`), so a
    trio put together lately carries the season of the pair at its heart; a pair counts only with both defensemen on.
    `only` limits the games (used to test how well the figures repeat)."""
    d = TABLES / str(season)
    games = pl.read_parquet(d / "games.parquet").filter(pl.col("game_type") == REGULAR)
    ids = {g["game_id"]: (g["home_id"], g["away_id"]) for g in games.iter_rows(named=True) if only is None or g["game_id"] in only}
    pos = {(r["game_id"], r["player_id"]): r["pos"] for r in pl.read_parquet(d / "players.parquet").iter_rows(named=True)}
    sets = {tid: {u["label"]: {int(x) for x in u["unit"].split("-")} for u in e["units"]} for tid, e in usual_units.items()}
    fo = (pl.read_parquet(d / "events.parquet", columns=["game_id", "sec", "type", "zone", "is_home"])
          .filter((pl.col("type") == "faceoff") & (pl.col("zone") != "N")).unique(["game_id", "sec"], keep="first"))
    home_oz = {(g, s): (z == "O") == h for g, s, z, h in fo.select("game_id", "sec", "zone", "is_home").iter_rows()}

    def groups(tid: int, gid: int, skaters) -> tuple[str | None, str | None]:
        fwd = {p for p in skaters if pos.get((gid, p)) in ("C", "L", "R")}
        dmen = {p for p in skaters if pos.get((gid, p)) == "D"}
        f = label_of(sets.get(tid, {}), fwd, "L") if len(fwd) == 3 else None
        pair = next((lab for lab, m in sets.get(tid, {}).items() if lab[0] == "P" and m == dmen), None) if len(dmen) == 2 else None
        return f, pair

    sec = defaultdict(float)  # (team, label, venue) -> seconds
    vs_top = defaultdict(float)  # (team, label, venue) -> seconds against the other club's L1 or L2
    vs_one = defaultdict(float)  # (team, label, venue) -> seconds against the other club's L1 (its stars' line)
    starts = defaultdict(lambda: [0, 0])  # (team, label, venue) -> [attacking-zone, defensive-zone] shift starts
    prev = {}
    st = pl.read_parquet(d / "stints.parquet").sort("game_id", "start")
    for s in st.iter_rows(named=True):
        gid = s["game_id"]
        before = prev.get(gid)
        prev[gid] = s
        if gid not in ids or not (s["n_home"] == 5 and s["n_away"] == 5 and s["home_goalie"] and s["away_goalie"]):
            continue
        side = {}
        for home, skaters in ((True, s["home_skaters"]), (False, s["away_skaters"])):
            side[home] = (ids[gid][0 if home else 1], groups(ids[gid][0 if home else 1], gid, skaters), skaters)
        oz_home = home_oz.get((gid, s["start"]))
        joined = before is not None and before["end"] == s["start"]
        for home in (True, False):
            tid, own, skaters = side[home]
            opp_f = side[not home][1][0]
            venue = "home" if home else "road"
            for lab in own:
                if lab is None:
                    continue
                for v in ("all", venue):
                    if opp_f is not None:
                        sec[(tid, lab, v)] += s["duration"]
                        if opp_f in ("L1", "L2"):
                            vs_top[(tid, lab, v)] += s["duration"]
                        if opp_f == "L1":
                            vs_one[(tid, lab, v)] += s["duration"]
            if oz_home is None:
                continue
            was = set((before["home_skaters" if home else "away_skaters"] or []) if joined else [])
            came = [p for p in skaters if p not in was]
            f, pair = groups(tid, gid, came) if len(came) >= 2 else (None, None)
            if f is None and len(came) >= 2:  # two of the line's forwards coming on together also counts
                fwd = {p for p in came if pos.get((gid, p)) in ("C", "L", "R")}
                f = label_of(sets.get(tid, {}), fwd, "L") if len(fwd) >= 2 else None
            oz = oz_home if home else not oz_home
            for lab in (f, pair):
                if lab:
                    for v in ("all", venue):
                        starts[(tid, lab, v)][0 if oz else 1] += 1
    out = {}
    for tid, e in usual_units.items():
        rot = {}
        for kind in ("L", "P"):
            for v in ("all", "home", "road"):
                tot = sum(sec[(tid, u["label"], v)] for u in e["units"] if u["label"][0] == kind)
                rot[(kind, v)] = sum(vs_top[(tid, u["label"], v)] for u in e["units"] if u["label"][0] == kind) / tot if tot else None
                rot[(kind, "one", v)] = sum(vs_one[(tid, u["label"], v)] for u in e["units"] if u["label"][0] == kind) / tot if tot else None
                o = sum(starts[(tid, u["label"], v)][0] for u in e["units"] if u["label"][0] == kind)
                z = sum(starts[(tid, u["label"], v)][1] for u in e["units"] if u["label"][0] == kind)
                rot[(kind, "oz", v)] = o / (o + z) if o + z else None
        out[tid] = {}
        for u in e["units"]:
            lab, kind = u["label"], u["label"][0]
            row = {"oz": starts[(tid, lab, "all")][0], "dz": starts[(tid, lab, "all")][1], "team_oz": rot[(kind, "oz", "all")]}
            for v in ("all", "home", "road"):
                s_ = sec[(tid, lab, v)]
                row[v] = {"sec": s_, "top": vs_top[(tid, lab, v)] / s_ if s_ else None, "rotation": rot[(kind, v)],
                          "one": vs_one[(tid, lab, v)] / s_ if s_ else None, "one_rotation": rot[(kind, "one", v)],
                          "oz": starts[(tid, lab, v)][0], "dz": starts[(tid, lab, v)][1], "team_oz": rot[(kind, "oz", v)]}
            out[tid][lab] = row
    return out


ROLE_MIN_SEC = 1800  # half an hour at 5-on-5 at home before a group's matchups say anything about its role
ROLE_MIN_STARTS = 40  # shifts begun at an end-zone faceoff before its zone lean does (split-half r 0.92 for lines at ~40)
ROLE_TOP = 6  # points more time against the other club's top two lines than rotation gives, at home
ROLE_ZONE = 12  # points more (or fewer) attacking-zone starts than the club's other lines or pairs
ROLE_EASY = -10  # points less time against top lines: facing depth
STARS_LEAN = 8  # points more time against the other club's top line than rotation gives, at home
ROLE_OWN_END = 8  # a top group facing top lines is a shutdown group once its zone starts lean this far to its own end


def role(label: str, top: float | None, zone: float | None) -> str | None:
    """One role tag for a line or pair from how it is used (KJ, 2027-01-02): `top` and `zone` in points against the
    club's own rotation (home games) and zone mix (all games), None when the sample is too small. Tested on 2026-27 to
    Jan 1: both halves of the season agree (r 0.67 lines / 0.70 pairs for home matchups, 0.92 / 0.79 for zone starts)."""
    if top is not None and top >= ROLE_TOP:
        # Top lines and pairs face the other club's best as a matter of course: they are a shutdown group only when
        # the coach also keeps sending them out in their own end. Depth groups matched up like that are shutdown
        # groups unless they mostly start in the attacking end.
        if label in ("L1", "L2", "P1", "P2"):
            return "shutdown" if zone is not None and zone <= -ROLE_OWN_END else "best"
        return "best" if zone is not None and zone > ROLE_OWN_END else "shutdown"
    if zone is not None and zone <= -ROLE_ZONE:
        return "defensive"
    if zone is not None and zone >= ROLE_ZONE:
        return "sheltered" if top is not None and top <= ROLE_EASY else "offensive"
    if top is not None and top <= ROLE_EASY and zone is not None and zone >= ROLE_ZONE / 2:
        return "sheltered"
    return None


def roles(season: int, usual_units: dict[int, dict]) -> dict[int, dict[str, dict]]:
    """Per team and listed line or pair: its role tag and the figures behind it (see `usage`, `role`)."""
    use = usage(season, usual_units)
    out = {}
    for tid, groups in use.items():
        out[tid] = {}
        for lab, r in groups.items():
            a, h, n = r["all"], r["home"], r["oz"] + r["dz"]
            # Matchups from home games only, where the coach has the last change (KJ, 2027-01-02): home-only shares
            # repeat from one half of the season to the other as well as all games do (r 0.67 lines / 0.70 pairs),
            # road shares hardly at all (0.16 / 0.41). Zone starts repeat either way, so they count every game.
            top = 100 * (h["top"] - h["rotation"]) if h["top"] is not None and h["rotation"] is not None and h["sec"] >= ROLE_MIN_SEC else None
            oz = r["oz"] / n if n else None
            zone = 100 * (oz - r["team_oz"]) if n >= ROLE_MIN_STARTS and r["team_oz"] is not None else None
            rd = r["road"]
            out[tid][lab] = {"role": role(lab, top, zone), "top": top, "zone": zone, "sec": h["sec"], "vs_top": h["top"], "rotation": h["rotation"],
                             "road_top": rd["top"] if rd["sec"] >= ROLE_MIN_SEC else None, "road_rotation": rd["rotation"],
                             "oz": r["oz"], "dz": r["dz"], "team_oz": r["team_oz"],
                             "vs_one": h["one"], "one_rotation": h["one_rotation"], "stars": False}
        # On the stars (KJ, 2027-01-02: "whatever lines are tasked with the stars"): the forward line and the pair that
        # see the most of the other club's top line at home, against rotation, when that lean is 8+ points (half-season
        # r 0.70 lines / 0.71 pairs for the lean).
        for kind in ("L", "P"):
            lean = [(100 * (r["vs_one"] - r["one_rotation"]), lab) for lab, r in out[tid].items() if lab[0] == kind
                    and r["vs_one"] is not None and r["one_rotation"] is not None and r["sec"] >= ROLE_MIN_SEC]
            if lean and max(lean)[0] >= STARS_LEAN:
                out[tid][max(lean)[1]]["stars"] = True
    return out


CORE_RATIO = 0.6  # a trio together for under 60% of its closest pair's time: the pair is the line's core
CORE_MIN_SEC = 1800  # half an hour together over the window
CORE_GAP = 1.5  # and clearly ahead of the line's next-closest pair


def cores(season: int, usual_units: dict[int, dict]) -> dict[int, dict[str, dict]]:
    """For forward lines whose third spot keeps changing (KJ, 2027-01-02): the two forwards at its heart. Over the same
    recent window as the lines, each pair's 5-on-5 time together with any third forward; when the listed trio has been
    together for under `CORE_RATIO` of its closest pair's time, that pair is its core, provided it is clearly ahead of
    the line's other pairs. Also lists who has filled the third spot beside them (3:00 or more)."""
    gu = pl.read_parquet(TABLES / str(season) / "game_units.parquet").filter(pl.col("kind") == "F")
    out = {}
    for (tid,), t in gu.group_by("team_id"):
        e = usual_units.get(tid)
        if not e:
            continue
        window = t.select("game_id", "date").unique().sort("date", "game_id").tail(WINDOW_GAMES)["game_id"].to_list()
        rows = t.filter(pl.col("game_id").is_in(window)).group_by("unit").agg(pl.col("sec").sum())
        trio = dict(zip(rows["unit"].to_list(), rows["sec"].to_list()))
        duo = defaultdict(float)
        thirds = defaultdict(lambda: defaultdict(float))
        for unit, sec in trio.items():
            ps = [int(p) for p in unit.split("-")]
            for i in range(3):
                pair = frozenset(ps[:i] + ps[i + 1:])
                duo[pair] += sec
                thirds[pair][ps[i]] += sec
        out[tid] = {}
        for u in e["units"]:
            if u["label"][0] != "L":
                continue
            ps = [int(p) for p in u["unit"].split("-")]
            pairs = sorted(((duo[frozenset(ps[:i] + ps[i + 1:])], frozenset(ps[:i] + ps[i + 1:])) for i in range(3)), key=lambda x: -x[0])
            (best, pair), (second, _) = pairs[0], pairs[1]
            here = trio.get(u["unit"], 0.0)
            if best < CORE_MIN_SEC or here >= CORE_RATIO * best or best < CORE_GAP * second:
                continue
            others = sorted(((s, p) for p, s in thirds[pair].items() if s >= 180), key=lambda x: -x[0])
            out[tid][u["label"]] = {"pair": sorted(pair), "sec": best, "trio_sec": here, "thirds": [{"id": p, "sec": s} for s, p in others]}
    return out
