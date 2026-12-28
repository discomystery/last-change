"""In the circle: one skater's faceoffs this season by side of the dot and by dot, for the player page.

KJ, 2026-12-28 (thread "Research faceoff win expectations by location"; he picked option B, "In the circle", with much
shorter help text, plus option C, the rink of dots). For every skater with `MIN_DRAWS` regular-season draws this
season: draws won and taken on his strong side (the dot on his stick side looking up ice), his weak side and at centre
ice, each beside what an average faceoff player would have won in the same draws (`faceoffs.draws` xw: same dots, sides
and opponents), with an 80% range on his win rate; how often his draws were on his strong side, against the middle
half of regular takers (a coaching and line-up choice, shown as a neutral slider); and the nine dots with his record
on each, from his side of the ice (D/N/O zone + L/R looking up ice, C centre). This season only (figures are this
season's under both Seasons settings). Faceoffs come from the play-by-play, so nothing here waits for shift charts.
"""
import math

import numpy as np
import polars as pl

from pipeline.metrics import faceoffs

MIN_DRAWS = 100   # a card only for players who take draws regularly
THIN_SIDE = 40    # a side with fewer draws is faded: one or two draws move its rate a lot
SPOTS = ["DL", "DR", "NL", "NR", "C", "OL", "OR"]


def _cell(part: pl.DataFrame) -> dict:
    n = part.height
    won = int(part["won"].sum()) if n else 0
    xw = float(part["xw"].sum()) if n else 0.0
    out = {"n": n, "won": won, "xw": round(xw, 1)}
    if n:
        p = won / n
        half = 1.2816 * math.sqrt(max(p * (1 - p), 0.0025) / n)
        out |= {"lo": round(100 * max(0.0, p - half), 1), "hi": round(100 * min(1.0, p + half), 1)}
    return out


def run(season: int) -> dict[int, dict]:
    d = faceoffs.draws(season)
    if d.is_empty():
        return {}
    hands = faceoffs.hands(season)
    counts = d.group_by("player_id").agg(n=pl.len(), s=(pl.col("side") == "S").sum(), w=(pl.col("side") == "W").sum())
    regular = counts.filter(pl.col("n") >= MIN_DRAWS)
    shares = (regular["s"] / (regular["s"] + regular["w"])).to_numpy()
    lo, mid, hi = (round(100 * float(np.quantile(shares, q)), 1) for q in (0.25, 0.5, 0.75)) if len(shares) else (None, None, None)
    out = {}
    for row in regular.iter_rows(named=True):
        pid = row["player_id"]
        mine = d.filter(pl.col("player_id") == pid)
        sides = {k: _cell(mine.filter(pl.col("side") == k)) for k in ("S", "W", "C")}
        sw = row["s"] + row["w"]
        share = round(100 * row["s"] / sw, 1) if sw else None
        out[pid] = {"hand": hands.get(pid), "all": _cell(mine), "sides": sides, "thin": THIN_SIDE,
                    "strong": {"share": share, "lo": lo, "mid": mid, "hi": hi, "of": int(regular.height),
                               "rank": int((shares > (row["s"] / sw)).sum()) + 1 if sw else None},
                    "spots": {k: _cell(mine.filter(pl.col("spot") == k)) for k in SPOTS}}
    return out
