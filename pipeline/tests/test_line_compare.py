"""Post-game "Line by line": a line is on when two of its three forwards are, and its counts follow its time."""
import polars as pl

from pipeline.export import line_compare as L

F = [1, 2, 3, 4, 5, 6]      # home forwards: L1 = 1-2-3, L2 = 4-5-6
D = [11, 12, 13, 14]        # home defense: P1 = 11-12, P2 = 13-14
AWAY = [21, 22, 23, 24, 25]
POS = {**{p: "C" for p in F}, **{p: "D" for p in D}, **{p: "C" for p in AWAY[:3]}, **{p: "D" for p in AWAY[3:]}}
SETS = {200: {"L1": {1, 2, 3}, "L2": {4, 5, 6}, "P1": {11, 12}, "P2": {13, 14}}, 100: {}}


def _stint(start, end, home):
    return {"game_id": 1, "period": 1, "start": start, "end": end, "duration": end - start, "home_skaters": home,
            "away_skaters": AWAY, "n_home": 5, "n_away": 5, "home_goalie": 30, "away_goalie": 31}


def test_two_of_three_counts_and_together_needs_all():
    stints = pl.DataFrame([_stint(0, 60, [1, 2, 3, 11, 12]), _stint(60, 100, [1, 2, 6, 13, 14]), _stint(100, 160, [1, 4, 5, 11, 14])])
    shots = pl.DataFrame([
        {"game_id": 1, "type": "goal", "is_home": True, "home_on": [1, 2, 3, 11, 12], "away_on": AWAY, "xg": 0.3, "p1": 2, "p2": 11, "p3": 1},
        {"game_id": 1, "type": "blocked-shot", "is_home": False, "home_on": [1, 2, 6, 13, 14], "away_on": AWAY, "xg": 0.0, "p1": None, "p2": None, "p3": None},
        {"game_id": 1, "type": "shot-on-goal", "is_home": False, "home_on": [1, 4, 5, 11, 14], "away_on": AWAY, "xg": 0.1, "p1": None, "p2": None, "p3": None},
    ])
    T = L._tally(1, stints, shots, SETS, POS, (100, 200))
    l1, l2, team = L._row(T, 1, "L1"), L._row(T, 1, "L1"), L._row(T, 1, "team")
    assert l1["sec"] == 100 and T[(1, "L1", "together")] == 60          # 1-2-6 is still L1, but not all three together
    assert L._row(T, 1, "L2")["sec"] == 60                              # 1-4-5: two of L2's three
    assert (l1["cf"], l1["ca"], l1["sf"], l1["sa"], l1["gf"]) == (1, 1, 1, 0, 1)  # the blocked shot is an attempt, not on goal
    assert team["sec"] == 160 and team["cf"] + team["ca"] == 3
    assert L._row(T, 1, "P1")["sec"] == 120                              # 11-14 counts for P1 (first match), one of two
    assert L._row(T, 0, "team")["xga"] == 0.3
    # points only for goals the group was on for, and only to its own players
    assert L._pts(T, 1, "L1", [1, 2, 6]) == [[0, 1], [1, 0], [0, 0]]
    assert L._pts(T, 1, "L2", [4, 5, 1]) == [[0, 0], [0, 0], [0, 0]]
    assert L._pts(T, 1, "P1", [11, 14]) == [[0, 1], [0, 0]]


def test_takeaway_needs_a_clear_gap():
    rows = [{"label": f"L{i}", "names": ["A", "B", "C"], "sec": 600, "xgf": f, "xga": a}
            for i, (f, a) in enumerate([(0.5, 0.45), (0.4, 0.42), (0.3, 0.3)], 1)]
    assert L._takeaway(rows, "Carolina").startswith("None of Carolina’s lines")
    rows[0]["xgf"] = 1.2
    assert "A, B and C had the best of the chances, 1.20 to 0.45" in L._takeaway(rows, "the Islanders")
