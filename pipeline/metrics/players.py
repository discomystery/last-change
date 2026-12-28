"""Skater ratings against others at his position (forwards with forwards, defensemen with defensemen).

Each trait is a rate built from per-game sums in player_game. Small samples are pulled toward the position
average by an amount set from split-half reliability (odd vs even games of past seasons), the same way team
traits are. "blend" also leans on the player's own previous season; "season" uses this season only.
Likely ranges are 80% bootstrap ranges over games. Percentiles compare with regulars at the same position.
"""
import numpy as np
import polars as pl

from pipeline.config import CURRENT_SEASON, FULL_SEASONS, TABLES

Z80 = 1.2816

COLS = ["sec", "sec5", "sec_pp", "icf5", "ixg5", "ixg_pp", "ixg_net", "iff_net", "g_net", "a1_5", "a1_pp", "on_xgf_adj", "on_xga_adj",
        "t_xgf_adj", "t_xga_adj", "t_sec5", "hits", "hits_adj", "takes", "takes_adj", "blocks", "blocks_adj", "gives", "gives_adj", "fow", "fol",
        "pen_taken", "pen_drawn", "sec_pk", "sh_xgf", "fo_xw", "on_xgf", "on_xga"]
C = {c: i for i, c in enumerate(COLS)}
GROUP = {"C": "F", "L": "F", "R": "F", "D": "D"}
SUB = {"C": "C", "L": "W", "R": "W", "D": "D"}
# Traits where centres and wingers really differ (standardized gap of 0.3 or more over 2024-26 regulars): these compare
# centres with centres and wingers with wingers. Everything else compares all forwards together.
SPLIT = {"shooting", "chances", "blocks"}
# How much of last season to carry for a player who has changed teams, per trait. Measured 2023-24 to 2025-26: the
# slope of next season on this season for forwards who moved, divided by the slope for those who stayed. Personal
# habits (shooting, hitting, penalties) carry fully; traits that depend on linemates and role carry partly.
CARRY_IF_MOVED = {"powerPlay": 0.35, "finishing": 0.45, "playmaking": 0.5, "faceoffs": 0.6}
RAPM_LAMBDA = 40000.0  # ridge penalty in seconds of 5v5 play, chosen by cross-validation on held-out 2025-26 games
POOL_GAMES = {"blend": 20, "season": 3}  # games (this season, plus last in blend mode) to count as a regular at the position
BOOTSTRAPS = 200
MAX_K_FACTOR = 4.0  # never let the prior outweigh four seasons of a regular's sample


def _rate(num: str, den: str, mult: float = 3600.0):
    return lambda s: mult * s[..., C[num]] / s[..., C[den]]


def _faceoffs(s):
    """Share of draws he would win against average opposition in even spots: 50 plus his wins above what an average
    faceoff player would have won against the same opponents, at the same manpower and end of the ice (faceoffs.py)."""
    return 50 + 100 * (s[..., C["fow"]] - s[..., C["fo_xw"]]) / (s[..., C["fow"]] + s[..., C["fol"]])


def _faceoffs_recorded(s):
    return 100 * s[..., C["fow"]] / (s[..., C["fow"]] + s[..., C["fol"]])


def _finishing(s):
    return 100 * (s[..., C["g_net"]] - s[..., C["ixg_net"]]) / s[..., C["iff_net"]]


def _faceoff_weight(s):
    return s[..., C["fow"]] + s[..., C["fol"]]


# key -> (value function, weight column or function, higher is better, minimum weight for the pool in blend / season)
TRAITS = {
    "shooting": (_rate("icf5", "sec5"), "sec5", True, None),
    "chances": (_rate("ixg5", "sec5"), "sec5", True, None),
    "finishing": (_finishing, "iff_net", True, None),
    "playmaking": (_rate("a1_5", "sec5"), "sec5", True, None),
    "powerPlay": (_rate("ixg_pp", "sec_pp"), "sec_pp", True, {"blend": 3600, "season": 600}),
    "shThreat": (_rate("sh_xgf", "sec_pk"), "sec_pk", True, {"blend": 1800, "season": 300}),
    "hits": (_rate("hits_adj", "sec"), "sec", True, None),
    "blocks": (_rate("blocks_adj", "sec"), "sec", True, None),
    "takeaways": (_rate("takes_adj", "sec"), "sec", True, None),
    "drawsPenalties": (_rate("pen_drawn", "sec"), "sec", True, None),
    "discipline": (_rate("pen_taken", "sec"), "sec", False, None),
    "faceoffs": (_faceoffs, _faceoff_weight, True, {"blend": 200, "season": 40}),
}
# As recorded, for the Recorded switch. Faceoffs: the plain share of draws won, as NHL.com shows it.
RAW = {"hits": _rate("hits", "sec"), "blocks": _rate("blocks", "sec"), "takeaways": _rate("takes", "sec"), "faceoffs": _faceoffs_recorded}
INDEXED = set(RAW)


def _weight(trait: str, s: np.ndarray) -> np.ndarray:
    w = TRAITS[trait][1]
    return w(s) if callable(w) else s[..., C[w]]


def load(season: int, need: tuple[str, ...] = ()) -> pl.DataFrame:
    path = TABLES / str(season) / "player_game.parquet"
    # Rebuild when missing or built by an older version that lacks a column we now need (saved past seasons).
    if not path.exists() or not set(COLS) | set(need) <= set(pl.read_parquet_schema(path)):
        from pipeline.metrics import player_game
        player_game.build(season)
    return pl.read_parquet(path).filter(pl.col("pos") != "G").sort("player_id", "game_id")


def _matrices(pg: pl.DataFrame) -> dict[int, np.ndarray]:
    return {pid: g.select(COLS).to_numpy() for (pid,), g in pg.group_by("player_id", maintain_order=True)}


def _groups(pg: pl.DataFrame, table: dict[str, str] = GROUP) -> dict[int, str]:
    """Each player's position group (or, with SUB, centre / wing / defense): the one he played most games at."""
    top = pg.group_by("player_id", "pos").len().sort("len", descending=True).unique("player_id", keep="first")
    return {r["player_id"]: table[r["pos"]] for r in top.iter_rows(named=True)}


def _teams(pg: pl.DataFrame, latest: bool = False) -> dict[int, int]:
    """Each player's team in a season: the one he played the most games for, or with latest=True the one he plays for now."""
    t = pg.group_by("player_id", "team_id").agg(pl.len().alias("n"), pl.col("game_id").max().alias("last"))
    t = t.sort("last", descending=True) if latest else t.sort(["n", "last"], descending=True)
    return dict(zip(*t.unique("player_id", keep="first").select("player_id", "team_id").to_dict(as_series=False).values()))


def peer(group: str, sub: str, trait: str) -> str:
    """Who a player is compared with for one trait: F, D, or for SPLIT traits C or W."""
    return sub if group == "F" and trait in SPLIT else group


def _value(trait: str, s: np.ndarray) -> np.ndarray:
    with np.errstate(divide="ignore", invalid="ignore"):
        return TRAITS[trait][0](s)


def stabilization() -> dict[str, dict[str, dict]]:
    """Per position group and trait: the weight (seconds, shots or draws) at which a sample is half signal."""
    halves = {g: {t: ([], [], []) for t in TRAITS} for g in ("F", "D")}
    for season in FULL_SEASONS:
        pg = load(season)
        grp = _groups(pg)
        for pid, m in _matrices(pg).items():
            if len(m) < 40:
                continue
            odd, even = m[::2].sum(axis=0), m[1::2].sum(axis=0)
            for t in TRAITS:
                a, b = _value(t, odd), _value(t, even)
                w = min(_weight(t, odd), _weight(t, even))
                if np.isfinite(a) and np.isfinite(b) and w > 0:
                    halves[grp[pid]][t][0].append(a)
                    halves[grp[pid]][t][1].append(b)
                    halves[grp[pid]][t][2].append(w)
    out = {}
    for g, traits in halves.items():
        out[g] = {}
        for t, (a, b, w) in traits.items():
            if len(a) < 30:
                continue  # e.g. faceoffs for defensemen: too few take them to rate
            r = float(np.corrcoef(a, b)[0, 1])
            half = float(np.median(w))
            k = half * (1 - r) / r if r > 0.02 else half * MAX_K_FACTOR * 2
            out[g][t] = {"r": round(r, 3), "k": round(min(k, half * 2 * MAX_K_FACTOR), 1), "half": round(half, 1)}
    return out


def _pct(v: float, pool: np.ndarray, higher: bool) -> float:
    if not np.isfinite(v) or len(pool) == 0:
        return float("nan")
    below = (pool < v).sum() + 0.5 * (pool == v).sum()
    p = below / len(pool) if higher else 1 - below / len(pool)
    return float(np.clip(100 * p, 1, 99))


ZONE_MIN_STARTS = 30  # faceoff shift starts before the share is shown; half its spread is habit at about 55 (split-half r 0.72, 2024-26)


def _zone_starts(season: int, team_now: dict[int, int]) -> dict[int, dict]:
    """Where his current club starts his 5-on-5 shifts when they begin with a faceoff in either end (units.shift_starts):
    the attacking-zone share this season and over this season and last, overall, at home (where his coach has the last
    change) and on the road. Only games with his current club count, so it describes how this coach uses him."""
    from pipeline.metrics import units

    parts = [units.shift_starts(s).with_columns(pl.lit(s).alias("season")) for s in (season - 1, season) if (TABLES / str(s) / "stints.parquet").exists()]
    if not parts:
        return {}
    z = pl.concat(parts)
    z = z.filter(pl.col("team_id") == pl.col("player_id").replace_strict(team_now, default=None, return_dtype=pl.Int64))
    out: dict[int, dict] = {}
    for mode, rows in (("blend", z), ("season", z.filter(pl.col("season") == season))):
        agg = rows.group_by("player_id", "home").agg(pl.col("oz", "dz").sum())
        for pid, g in agg.group_by("player_id"):
            by = {r["home"]: (r["oz"], r["dz"]) for r in g.iter_rows(named=True)}
            oz = sum(v[0] for v in by.values())
            dz = sum(v[1] for v in by.values())
            if oz + dz < ZONE_MIN_STARTS:
                continue
            side = lambda h: None if h not in by or sum(by[h]) < ZONE_MIN_STARTS else round(by[h][0] / sum(by[h]), 3)
            out.setdefault(pid[0], {})[mode] = {"share": round(oz / (oz + dz), 3), "oz": int(oz), "dz": int(dz), "home": side(True), "road": side(False)}
    return out


def run(season: int = CURRENT_SEASON, idle: dict[int, int] | None = None) -> dict:
    """Ratings for everyone who has dressed this season. `idle` (player id -> current team id) adds players a club
    holds who have not dressed yet (injured, in the minors): rated from last season alone, with no games this season."""
    from pipeline.metrics import rapm

    stab = stabilization()
    now_pg, last_pg = load(season), load(season - 1)
    now, last = _matrices(now_pg), _matrices(last_pg)
    grp = {**_groups(last_pg), **_groups(now_pg)}
    sub = {**_groups(last_pg, SUB), **_groups(now_pg, SUB)}
    rng = np.random.default_rng(season)

    # Peer-group averages from last season's full sample (the prior everything is pulled toward).
    mu = {}
    for g, members in (("F", lambda p: grp.get(p) == "F"), ("D", lambda p: grp.get(p) == "D"), ("C", lambda p: sub.get(p) == "C"), ("W", lambda p: sub.get(p) == "W")):
        tot = sum(m.sum(axis=0) for pid, m in last.items() if members(pid))
        base = "D" if g == "D" else "F"
        mu[g] = {t: float(_value(t, tot)) for t in stab[base]}

    def estimate(t: str, g: str, pg_: str, s_now: np.ndarray, s_prev: np.ndarray | None, mode: str, moved: bool = False) -> np.ndarray:
        k = stab[g][t]["k"]
        n, v = _weight(t, s_now), np.nan_to_num(_value(t, s_now))
        prior = mu[pg_][t]
        if mode == "blend" and s_prev is not None:
            n_p, v_p = _weight(t, s_prev), np.nan_to_num(_value(t, s_prev))
            if moved:
                n_p = n_p * CARRY_IF_MOVED.get(t, 1.0)
            prior = (n_p * v_p + k * prior) / (n_p + k)
        return (n * v + k * prior) / (n + k)

    team_now, team_last = _teams(now_pg, latest=True), _teams(last_pg)
    empty = np.zeros((0, len(COLS)))
    for pid, tid in (idle or {}).items():
        if pid not in now and pid in last:
            now[pid] = empty
            team_now[pid] = tid
    players = {}
    for pid, m in now.items():
        g, sb = grp[pid], sub[pid]
        prev = last.get(pid)
        moved = prev is not None and team_last.get(pid) != team_now.get(pid)
        s_now, s_prev = m.sum(axis=0), None if prev is None else prev.sum(axis=0)
        boot_now = rng.multinomial(len(m), np.full(len(m), 1 / len(m)), size=BOOTSTRAPS) @ m if len(m) else np.zeros((BOOTSTRAPS, len(COLS)))
        boot_prev = None if prev is None else rng.multinomial(len(prev), np.full(len(prev), 1 / len(prev)), size=BOOTSTRAPS) @ prev
        p = {"group": g, "sub": sb, "moved_from": team_last.get(pid) if moved else None, "games": len(m), "games_last": 0 if prev is None else len(prev), "sums": {"season": s_now, "last": s_prev}, "est": {}, "boot": {}}
        for mode in ("blend", "season"):
            p["est"][mode], p["boot"][mode] = {}, {}
            for t in stab[g]:
                pg_ = peer(g, sb, t)
                p["est"][mode][t] = float(estimate(t, g, pg_, s_now, s_prev, mode, moved))
                p["boot"][mode][t] = estimate(t, g, pg_, boot_now, boot_prev, mode, moved)
        players[pid] = p

    def both(p: dict, mode: str) -> np.ndarray:
        return p["sums"]["season"] if mode == "season" or p["sums"]["last"] is None else p["sums"]["season"] + p["sums"]["last"]

    def regular(p: dict, mode: str) -> bool:
        return p["games"] + (p["games_last"] if mode == "blend" else 0) >= POOL_GAMES[mode]

    out = {pid: {"group": p["group"], "sub": p["sub"], "moved_from": p["moved_from"], "games": p["games"], "games_last": p["games_last"], "traits": {}} for pid, p in players.items()}
    for mode in ("blend", "season"):
        for t, (_, _, higher, min_w) in TRAITS.items():
            peers: dict[str, list[int]] = {}
            for pid, p in players.items():
                if t in stab[p["group"]]:
                    peers.setdefault(peer(p["group"], p["sub"], t), []).append(pid)
            for pg_, members in peers.items():
                ok = lambda p: regular(p, mode) and (min_w is None or float(_weight(t, both(p, mode))) >= min_w[mode])
                # Everyone is placed against the spread of regulars over this season and last. A this-season-only
                # estimate is pulled toward average, so early on it sits near the middle until the games add up.
                ok_ref = lambda p: regular(p, "blend") and (min_w is None or float(_weight(t, both(p, "blend"))) >= min_w["blend"])
                pool = np.array([players[pid]["est"]["blend"][t] for pid in members if ok_ref(players[pid])])
                mean = float(pool.mean()) if len(pool) else float("nan")
                raw_pool = np.array([float(RAW[t](both(players[pid], "blend"))) for pid in members if ok_ref(players[pid])]) if t in RAW else None
                raw_mean = float(raw_pool.mean()) if raw_pool is not None and len(raw_pool) else 0.0
                for pid in members:
                    p = players[pid]
                    v = p["est"][mode][t]
                    lo, hi = np.nanpercentile(p["boot"][mode][t], [10, 90])
                    a, b = sorted((_pct(lo, pool, higher), _pct(hi, pool, higher)))
                    rec = {"v": round(v, 3), "pct": round(_pct(v, pool, higher)), "lo": round(a), "hi": round(b), "ok": bool(ok(p)), "of": int(len(pool)), "vs": pg_,
                           "rank": int((pool > v).sum() + 1 if higher else (pool < v).sum() + 1)}
                    if t in RAW:
                        s_ = both(p, mode)
                        with np.errstate(divide="ignore", invalid="ignore"):
                            raw = float(RAW[t](s_)) if s_[C["sec"]] > 0 else 0.0
                        if not np.isfinite(raw):
                            raw = raw_mean  # never took a draw: shown at the average, greyed out like the rating
                        rec |= {"index": round(100 * v / mean) if mean else None, "raw": round(raw, 2), "raw_pct": round(_pct(raw, raw_pool, higher))}
                    out[pid]["traits"].setdefault(t, {})[mode] = rec

    # Isolated 5-on-5 impact (offense and defense) and the competition each player faces, from rapm.py.
    fits = {"blend": rapm.chained(season), "season": rapm.run([season], RAPM_LAMBDA)}
    ratings = fits["blend"]
    comp = {"blend": rapm.competition([season - 1, season], ratings), "season": rapm.competition([season], ratings)}
    for mode, fit_ in fits.items():
        est = {r["player_id"]: r for r in fit_.iter_rows(named=True)}
        for key, col in (("offImpact", "off"), ("defImpact", "def")):
            # As recorded (the Competition switch): his team's chances for or against per 60 with him on the ice at
            # 5-on-5, whoever he played with or against.
            on, higher_raw = ("on_xgf", True) if key == "offImpact" else ("on_xga", False)
            on_rate = lambda s_: 3600 * float(s_[C[on]]) / float(s_[C["sec5"]]) if s_[C["sec5"]] > 0 else float("nan")
            for g in ("F", "D"):
                members = [pid for pid, p in players.items() if p["group"] == g and pid in est]
                ref = {r["player_id"]: r[col] for r in fits["blend"].iter_rows(named=True)}
                pool = np.array([ref[pid] for pid in members if pid in ref and regular(players[pid], "blend")])
                raw_pool = np.array([on_rate(both(players[pid], "blend")) for pid in members if regular(players[pid], "blend")])
                raw_pool = raw_pool[np.isfinite(raw_pool)]
                for pid in members:
                    v, sd = est[pid][col], est[pid][f"{col}_sd"]
                    a, b = sorted((_pct(v - Z80 * sd, pool, True), _pct(v + Z80 * sd, pool, True)))
                    rec = {"v": round(v, 3), "pct": round(_pct(v, pool, True)), "lo": round(a), "hi": round(b), "ok": regular(players[pid], mode),
                           "of": int(len(pool)), "vs": g, "rank": int((pool > v).sum() + 1), "sd": round(sd, 3)}
                    raw = on_rate(both(players[pid], mode))
                    if np.isfinite(raw) and len(raw_pool):
                        rec |= {"raw": round(raw, 2), "raw_pct": round(_pct(raw, raw_pool, higher_raw))}
                    out[pid]["traits"].setdefault(key, {})[mode] = rec
        # Power-play impact: the same idea on 5-on-4 play (rapm.power_play), for players with real power-play time.
        pp = rapm.power_play(list(range(rapm.FIRST_SEASON, season + 1)) if mode == "blend" else [season], fit_)
        est_pp = {r["player_id"]: r for r in pp.iter_rows(named=True)}
        if mode == "blend":
            ref_pp = {pid: r["pp"] for pid, r in est_pp.items()}
        min_w = TRAITS["powerPlay"][3]
        for g in ("F", "D"):
            members = [pid for pid, p in players.items() if p["group"] == g and pid in est_pp]
            pool = np.array([ref_pp[pid] for pid in members if pid in ref_pp and regular(players[pid], "blend") and float(both(players[pid], "blend")[C["sec_pp"]]) >= min_w["blend"]])
            if not len(pool):
                continue
            for pid in members:
                v, sd = est_pp[pid]["pp"], est_pp[pid]["pp_sd"]
                a, b = sorted((_pct(v - Z80 * sd, pool, True), _pct(v + Z80 * sd, pool, True)))
                ok = regular(players[pid], mode) and float(both(players[pid], mode)[C["sec_pp"]]) >= min_w[mode]
                out[pid]["traits"].setdefault("ppImpact", {})[mode] = {"v": round(v, 3), "pct": round(_pct(v, pool, True)), "lo": round(a), "hi": round(b), "ok": ok,
                                                                       "of": int(len(pool)), "vs": g, "rank": int((pool > v).sum() + 1), "sd": round(sd, 3)}
        c = comp[mode]
        for g in ("F", "D"):
            members = [pid for pid, p in players.items() if p["group"] == g and pid in c]
            pools = {k: np.array([c[pid][k] for pid in members if regular(players[pid], mode) and c[pid][k] is not None]) for k in ("all", "home", "road")}
            for pid in members:
                out[pid].setdefault("competition", {})[mode] = {k: None if c[pid][k] is None else {"v": round(c[pid][k], 3), "pct": round(_pct(c[pid][k], pools[k], True))} for k in ("all", "home", "road")}
    for pid, z in _zone_starts(season, team_now).items():
        if pid in out:
            out[pid]["zone_starts"] = z
    for mode in ("blend", "season"):
        for g in ("F", "D"):
            have = [pid for pid, p in players.items() if p["group"] == g and (out[pid].get("zone_starts") or {}).get(mode)]
            pool = np.array([out[pid]["zone_starts"][mode]["share"] for pid in have if regular(players[pid], mode)])
            for pid in have:
                z = out[pid]["zone_starts"][mode]
                z["pct"] = round(_pct(z["share"], pool, True)) if len(pool) else None
    for pid, p in players.items():
        out[pid]["totals"] = {"season": {c_: float(p["sums"]["season"][i]) for c_, i in C.items()},
                              "last": None if p["sums"]["last"] is None else {c_: float(p["sums"]["last"][i]) for c_, i in C.items()}}
    return {"season": season, "stabilization": stab, "means": mu, "players": out}
