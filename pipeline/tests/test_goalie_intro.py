"""Goalie intros (KJ, 2026-12-28): place in the net, record, and style lines only when both Seasons settings agree."""
from pipeline.config import CURRENT_SEASON, REGULAR
from pipeline.export import intros

TEAMS = {"CAR": {"abbr": "CAR", "place": "Carolina", "nick": "Hurricanes"}}


def _p(season_pct, blend_pct, starts=12):
    return {"id": 1, "last": "Kochetkov", "team": "CAR",
            "goalie": {"season": {"starts": starts, "gsax": 1.0, "pct": season_pct}, "blend": {"starts": 40, "pct": blend_pct}}}


def _run(p, starts, gamelog=()):
    off = {"gp": 12, "w": 8, "l": 3, "otl": 1, "svpct": 0.912, "so": 2, "team": "CAR"}
    return " ".join(intros.goalie_intro(p, None, TEAMS, off, None, starts, [], list(gamelog), {1: "Kochetkov", 2: "Bussi"})["text"])


def test_starter_and_record():
    t = _run(_p({}, {}), [1] * 9 + [2] * 3)
    assert "Kochetkov is Carolina’s starter, with 9 of their 12 starts." in t
    assert "He’s 8-3-1 with a .912 save percentage and two shutouts." in t


def test_split_names_partner():
    t = _run({**_p({}, {}), "id": 2, "last": "Bussi"}, [1] * 7 + [2] * 5)
    assert "shares Carolina’s net with Kochetkov: 5 starts to Kochetkov’s 7." in t


def test_style_only_when_both_settings_agree():
    assert "play the puck" in _run(_p({"handles": 90}, {"handles": 88}), [1] * 12)
    assert "play the puck" not in _run(_p({"handles": 90}, {"handles": 40}), [1] * 12)  # Bussi's case
    assert "play the puck" in _run(_p({"handles": 90}, {"handles": 40}, starts=20), [1] * 20)  # this season stands alone


def test_win_run_hook():
    gl = [{"gt": REGULAR, "yr": CURRENT_SEASON, "dec": "W"}] * 5 + [{"gt": REGULAR, "yr": CURRENT_SEASON, "dec": "L"}]
    first = _run(_p({}, {}), [1] * 12, gl).split(".")[0]
    assert first.startswith("Kochetkov") and "five" in first
