"""Who guarded whom (metrics/guarding.py): attention follows where the home team's heavy defenders went."""
from pipeline.metrics import guarding as G


def _st(home, away, sec):
    return {"home_skaters": home, "away_skaters": away, "duration": sec, "home_goalie": 1, "away_goalie": 2}


def test_heavy_defender_shadowing_the_star_shows_up():
    # Home: 10 (heavy D, 3 pts) shadows away star 100; 11-14 are ordinary (1 pt).
    home_heavy, home_light = [10, 11, 12, 13, 14], [15, 16, 17, 18, 19]
    star, depth = [100, 101, 102, 103, 104], [105, 106, 107, 108, 109]
    stints = [_st(home_heavy, star, 60)] * 10 + [_st(home_light, depth, 60)] * 10
    pts = {p: 1.0 for p in home_heavy + home_light}
    pts[10] = 3.0
    off = {100: 0.5, 105: 0.1}
    pos = {p: "D" if p in (10, 15) else "C" for p in home_heavy + home_light}
    c = G.card(stints, pts, off, pos)
    top = c["threats"][0]
    assert top["id"] == 100 and top["att"] > 110
    assert top["guards"][0]["id"] in (10, 11, 12, 13, 14)
    assert c["bands"][0] > c["bands"][-1]


def test_too_little_time_gives_no_card():
    assert G.card([_st([1, 2, 3, 4, 5], [6, 7, 8, 9, 10], 100)], {}, {}) is None
