"""How many draws an average faceoff player would have won in each player's spots, for the adjusted faceoff score.

A plain win share punishes a centre whose draws are hard: the shorthanded centre wins only about 46% of draws, the
power-play centre about 55%, and some centres keep drawing against the league's best. So every regular-season faceoff
of this season and last goes into one logistic model (seconds don't matter here, each draw is one row): a rating for
each player who takes draws (+1 for the home man, -1 for the visitor), plus home ice, the home side's manpower
(power play / penalty kill) and the zone, ridge-penalized (C = 0.1, chosen on held-out half-seasons of 2023-26).

For each draw, the expected win for a player is the chance that an AVERAGE faceoff player (the draw-weighted mean rating)
wins against this opponent, at this end of the ice, at this manpower, home or away. Summed per game that is `fo_xw`;
a player's adjusted win share is 50 + 100 * (won - fo_xw) / draws.

Tested 2023-24 to 2025-26, fitting on one half of each season's games and predicting the other half's draws: the
ratings beat plain win shares (shrunk toward 50%, with their scale fitted) in all six halves (log loss 0.6835 vs
0.6853; no player information at all: 0.6922). Jordan Staal over 2025-27: 55.8% as recorded, 56.3% adjusted, 29th ->
14th of 192 forwards; defensive centres rise, scoring centres who rarely kill penalties fall.

STICK HAND AND DOT (KJ, 2026-12-28, thread "Research faceoff win expectations by location"): at a side dot a player is on
his strong side when the dot is on his stick-hand side, looking up ice (a lefty on his left dot). Strong against weak wins
56.6% (2023-26, even strength), about 7 points a side, and coaches lean on it (two regular centres of opposite hands on the
ice: the strong-side one takes the draw 88% of the time). One context column, home strong minus visitor strong, improved
held-out log loss by 0.0035-0.0037 (2024-25, 2025-26), twice what the player ratings add; the dot's side beyond hand adds
nothing. A player whose hand we don't know counts as neither. `draws` keeps every draw with each taker's expected win, side
and dot, for the player page's "In the circle" card and the post-game faceoff table.
"""
from functools import cache
import gzip
import json

import numpy as np
import polars as pl
import scipy.sparse as sp
from sklearn.linear_model import LogisticRegression

from pipeline.config import RAW, REGULAR, TABLES

C = 0.1


@cache
def hands(season: int) -> dict[int, str]:
    """Each player's stick hand ("L"/"R"): the daily roster listings, else his saved NHL tracking or career page."""
    out: dict[int, str] = {}
    for folder in (RAW / "careers", RAW / "edge" / str(season - 1), RAW / "edge" / str(season)):
        for f in folder.glob("*.json.gz") if folder.exists() else ():
            try:
                d = json.loads(gzip.open(f).read())
            except (OSError, ValueError):
                continue
            h = (d.get("landing") or d.get("player") or {}).get("shootsCatches")
            if h in ("L", "R"):
                out[int(f.name.split(".")[0])] = h
    for s in (season - 1, season):
        p = TABLES / str(s) / "rosters.parquet"
        if p.exists():
            for pid, h in pl.read_parquet(p, columns=["date", "player_id", "shoots"]).sort("date").select("player_id", "shoots").iter_rows():
                if h in ("L", "R"):
                    out[pid] = h
    return out


def _draws(season: int, hand: dict[int, str] | None = None) -> pl.DataFrame:
    d = TABLES / str(season)
    if not (d / "events.parquet").exists():
        return pl.DataFrame()
    games = pl.read_parquet(d / "games.parquet").filter(pl.col("game_type") == REGULAR).select("game_id")
    ev = pl.read_parquet(d / "events.parquet", columns=["game_id", "type", "is_home", "p1", "p2", "zone", "situation_code", "x_norm", "y_norm"])
    f = ev.filter((pl.col("type") == "faceoff") & pl.col("p1").is_not_null() & pl.col("p2").is_not_null() & pl.col("is_home").is_not_null()).join(games, on="game_id")
    # The play-by-play files a faceoff under the winner: p1 won, p2 lost, is_home and zone are the winner's.
    code = pl.col("situation_code").fill_null("1551")
    away_n, home_n = code.str.slice(1, 1).cast(pl.Int32, strict=False), code.str.slice(2, 1).cast(pl.Int32, strict=False)
    goalies = (code.str.slice(0, 1) == "1") & (code.str.slice(3, 1) == "1")  # a pulled goalie's extra man isn't a power play
    # The dot from the home player's side, looking up ice (x_norm/y_norm face the winner's attack; +y is his left).
    hy = pl.when(pl.col("is_home")).then(pl.col("y_norm")).otherwise(-pl.col("y_norm"))
    hx = pl.when(pl.col("is_home")).then(pl.col("x_norm")).otherwise(-pl.col("x_norm"))
    f = f.select(
        "game_id",
        hp=pl.when(pl.col("is_home")).then(pl.col("p1")).otherwise(pl.col("p2")),
        ap=pl.when(pl.col("is_home")).then(pl.col("p2")).otherwise(pl.col("p1")),
        y=pl.col("is_home"),
        hz=pl.when(pl.col("is_home")).then(pl.col("zone")).otherwise(pl.col("zone").replace({"O": "D", "D": "O"})),
        hdot=pl.when(hx.is_null()).then(None).when((hx.abs() < 10) & (hy.abs() < 10)).then(pl.lit("C")).when(hy > 0).then(pl.lit("L")).otherwise(pl.lit("R")),
        pp=goalies & (home_n > away_n), pk=goalies & (home_n < away_n))
    hand = hands(season) if hand is None else hand
    hh = pl.col("hp").replace_strict(hand, default=None)
    ah = pl.col("ap").replace_strict(hand, default=None)
    side_dot = pl.col("hdot").is_in(["L", "R"])
    away_dot = pl.col("hdot").replace({"L": "R", "R": "L"})  # the same dot is on the other side for the player facing him
    return f.with_columns(
        hs=pl.when(side_dot & hh.is_not_null()).then(pl.when(hh == pl.col("hdot")).then(1).otherwise(-1)).otherwise(0),
        as_=pl.when(side_dot & ah.is_not_null()).then(pl.when(ah == away_dot).then(1).otherwise(-1)).otherwise(0),
    ).with_columns(side=((pl.col("hs") == 1).cast(pl.Int8) - (pl.col("as_") == 1).cast(pl.Int8)).cast(pl.Float64))


def _context(f: pl.DataFrame) -> np.ndarray:
    """The home side's situation: power play, penalty kill, offensive-zone draw, defensive-zone draw, and stick hand
    (+1 when only the home man is on his strong side, -1 when only the visitor is)."""
    side = f["side"].to_numpy() if "side" in f.columns else np.zeros(f.height)
    return np.column_stack([f["pp"].to_numpy(), f["pk"].to_numpy(), (f["hz"] == "O").to_numpy(), (f["hz"] == "D").to_numpy(), side]).astype(float)


def fit(f: pl.DataFrame) -> tuple[dict[int, float], np.ndarray, float]:
    """Player ratings (logit), context weights and the intercept (home ice)."""
    ids = sorted(set(f["hp"].to_list()) | set(f["ap"].to_list()))
    idx = {p: i for i, p in enumerate(ids)}
    n = f.height
    h = np.array([idx[p] for p in f["hp"]])
    a = np.array([idx[p] for p in f["ap"]])
    X = sp.csr_matrix((np.r_[np.ones(n), -np.ones(n)], (np.r_[np.arange(n), np.arange(n)], np.r_[h, a])), shape=(n, len(ids)))
    X = sp.hstack([X, sp.csr_matrix(_context(f))]).tocsr()
    m = LogisticRegression(C=C, max_iter=2000).fit(X, f["y"].to_numpy())
    coef = m.coef_[0]
    return dict(zip(ids, coef[: len(ids)])), coef[len(ids):], float(m.intercept_[0])


@cache
def draws(season: int) -> pl.DataFrame:
    """Every regular-season draw of the season, one row per taker: game_id, player_id, won, xw (the chance an average
    faceoff player would win it in his place), side (S strong, W weak, C centre ice, None when his hand or the spot is
    unknown) and spot (D/N/O + L/R from his side looking up ice, or C)."""
    now = _draws(season)
    if now.is_empty():
        return pl.DataFrame(schema={"game_id": pl.Int64, "player_id": pl.Int64, "won": pl.Boolean, "xw": pl.Float64, "side": pl.Utf8, "spot": pl.Utf8})
    both = pl.concat([x for x in (_draws(season - 1), now) if not x.is_empty()])
    skill, ctx_w, b = fit(both)
    # The average faceoff player: every draw counts both of the players in it.
    takers = pl.concat([both["hp"], both["ap"]])
    mu = float(np.mean([skill[p] for p in takers]))
    s_h = np.array([skill[p] for p in now["hp"]])
    s_a = np.array([skill[p] for p in now["ap"]])
    base = b + _context(now) @ ctx_w
    sig = lambda z: 1 / (1 + np.exp(-z))
    home_xw = sig(base + mu - s_a)        # an average player in the home player's spot (with the home player's hand)
    away_xw = 1 - sig(base + s_h - mu)    # an average player in the visiting player's spot
    side = lambda c: pl.when(pl.col("hdot") == "C").then(pl.lit("C")).when(pl.col(c) == 1).then(pl.lit("S")).when(pl.col(c) == -1).then(pl.lit("W")).otherwise(None)
    zone_flip = pl.col("hz").replace({"O": "D", "D": "O"})
    spot = lambda z, dot: pl.when(pl.col("hdot") == "C").then(pl.lit("C")).when(pl.col("hdot").is_null()).then(None).otherwise(z + dot)
    home = now.select("game_id", player_id=pl.col("hp"), won=pl.col("y"), xw=pl.Series(home_xw), side=side("hs"), spot=spot(pl.col("hz"), pl.col("hdot")))
    away = now.select("game_id", player_id=pl.col("ap"), won=~pl.col("y"), xw=pl.Series(away_xw), side=side("as_"),
                      spot=spot(zone_flip, pl.col("hdot").replace({"L": "R", "R": "L"})))
    return pl.concat([home, away])


def expected(season: int) -> pl.DataFrame:
    """game_id, player_id, fo_xw: draws an average faceoff player would have won in this player's draws that game."""
    d = draws(season)
    if d.is_empty():
        return pl.DataFrame(schema={"game_id": pl.Int64, "player_id": pl.Int64, "fo_xw": pl.Float64})
    return d.group_by("game_id", "player_id").agg(fo_xw=pl.col("xw").sum())
