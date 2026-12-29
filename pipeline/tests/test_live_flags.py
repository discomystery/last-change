"""Live page flags (pipeline/live/flags.py): placing a figure among games, score stretches, faceoff expectations."""
from pipeline.live import flags


def test_pct_places_a_value_among_quantiles():
    qs = list(range(0, 101, 5))
    table = [float(q) for q in qs]  # value = percentile
    assert flags._pct(table, 50.0, qs) == 50
    assert flags._pct(table, 97.0, qs) == 97.5
    assert flags._pct(table, -1.0, qs) == 0


def test_segments_follow_the_score():
    ev = [{"type": "goal", "is_home": True, "sec": 100}, {"type": "goal", "is_home": False, "sec": 400}]
    assert flags._segments(ev, 1000) == [(0, 100, 0), (100, 400, 1), (400, 1000, 0)]


def _draw(home_won, zone="N", code="1551", x=0.0, y=0.0):
    return {"type": "faceoff", "is_home": home_won, "p1": 1 if home_won else 2, "p2": 2 if home_won else 1, "x_norm": x, "y_norm": y,
            "zone": zone, "situation_code": code}


def test_faceoff_expectations_add_to_one_per_draw_and_favour_the_better_man():
    ref = {"faceoffs": {"ctx": [0.2, -0.2, 0.0, 0.0, 0.27], "b": 0.0, "mu": 0.0, "hand": {}},
           "players": {"1": [5, 1000, 10, "F", 0.4], "2": [5, 1000, 10, "F", -0.4]}}
    rows = {r["id"]: r for r in flags.faceoffs([_draw(True), _draw(False), _draw(True)], ref)}
    assert rows[1]["n"] == rows[2]["n"] == 3
    assert abs(rows[1]["xw"] + rows[2]["xw"] - 3) < 0.02
    assert rows[1]["xw"] > 1.5 > rows[2]["xw"]


def test_no_items_without_reference():
    assert flags.notes([], {}, 600, None, ("CAR", "TBL"), {}) == {}
