"""Scoring per 60 (export/stats.rates): the league's own season totals by situation, per 60 minutes of ice time there."""
from pipeline.export import stats


def test_rates_per_situation():
    summary = {"points": 44, "goals": 17, "assists": 27, "shots": 87, "evPoints": 25, "ppPoints": 15, "shPoints": 4,
               "timeOnIcePerGame": 1181.375, "gamesPlayed": 32}
    toi = {"timeOnIce": 37804, "evTimeOnIce": 27071, "ppTimeOnIce": 7601, "shTimeOnIce": 3132}
    r = stats.rates(summary, toi)
    assert r["shtoit"] == 3132 and r["shp60"] == 4.6  # Aho, 2026-27 through Dec 13: 4 points in 52:12 shorthanded
    assert r["p60"] == 4.19 and r["ppp60"] == 7.1 and r["evp60"] == 3.32


def test_no_ice_time_gives_no_rate():
    summary = {"points": 0, "goals": 0, "assists": 0, "shots": 0, "evPoints": 0, "ppPoints": 0, "shPoints": 0,
               "timeOnIcePerGame": 600, "gamesPlayed": 2}
    r = stats.rates(summary, {"timeOnIce": 1200, "evTimeOnIce": 1200, "ppTimeOnIce": 0, "shTimeOnIce": 0})
    assert r["ppp60"] is None and r["shp60"] is None and r["p60"] == 0.0
    assert stats.rates(summary, {})["toit"] == 1200  # no time-on-ice row: average times games
