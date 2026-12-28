"""Wording and story rules from the week of Dec 20-26 (outside-coverage notes)."""
from types import SimpleNamespace

from pipeline.export import previews, stories, timeline


def _matchup(unit, opp):
    return {"kind": "matchup", "metric": "matchup_share", "team": "WPG", "opp": "DAL",
            "check": {"team": "WPG", "unit_ids": unit, "opp_ids": opp}}


def test_calls_ruled_out_by_nhl_lineup():
    nhl = {"teams": {"WPG": {"ids": [1, 2, 3, 4], "scratched": []}, "DAL": {"ids": [10, 11, 12], "scratched": [13], "eleven": True}}}
    assert previews._against_projection(_matchup([1, 2, 3], [10, 11, 13]), nhl)  # a scratched Star
    assert previews._against_projection(_matchup([1, 2, 9], [10, 11, 12]), nhl)  # not in the projected lineup
    assert not previews._against_projection(_matchup([1, 2, 3], [10, 11, 12]), nhl)
    assert previews._against_projection({"kind": "edge", "metric": "depth"}, nhl)  # 11 forwards and 7 defensemen
    assert not previews._against_projection({"kind": "edge", "metric": "volume"}, nhl)
    assert not previews._against_projection(_matchup([1, 2, 9], [10, 11, 13]), None)


def _words():
    previews.NICKS.clear()
    previews.NICKS.update({"NSH": "Predators", "NJD": "Devils", "MIN": "Wild", "CAR": "Hurricanes", "PIT": "Penguins", "EDM": "Oilers"})
    W = stories.Words({"NSH": "Nashville", "NJD": "New Jersey", "MIN": "Minnesota", "CAR": "Carolina", "PIT": "Pittsburgh", "EDM": "Edmonton"})
    previews.NICKS.clear()
    return W


def test_scoreless_power_play_that_still_won():
    W = _words()
    nums = {"NSH": {"pp_goals": 0, "pp_opps": 6}, "NJD": {"pp_goals": 0, "pp_opps": 2}}
    first, last = stories.special_teams(nums, [], lambda g: "NSH", "NSH", "NJD", W, str, False)
    assert first == []
    assert last == ["The Predators went 0-for-6 on the power play and won anyway, while the Devils killed every penalty and still lost."]


def test_points_lead_new_but_points_percentage_was_not():
    from pipeline.tests.test_after_the_fact import _row
    W = _words()
    was = stories._table_marks((_row("EDM", "Pacific", 1, 38, 58, "W"), _row("CAR", "Metropolitan", 1, 36, 57),
                                _row("PIT", "Metropolitan", 2, 36, 40)))
    now = stories._table_marks((_row("EDM", "Pacific", 1, 38, 58, "W"), _row("CAR", "Metropolitan", 1, 37, 59),
                                _row("PIT", "Metropolitan", 2, 37, 40)))
    assert stories._standing("CAR", "PIT", now, was, W)[0] == \
        "taking over first in the NHL in points, to go with the best points percentage"


def test_goalie_back_for_the_third_is_told_with_when():
    W = SimpleNamespace(place=lambda t: {"MIN": "Minnesota"}[t])
    gm = SimpleNamespace(W=W, name=lambda pid: {1: "Jesper Wallstedt", 2: "Filip Gustavsson"}[pid])
    first = {"id": 1, "name": "Wallstedt", "ga": 3}
    relief = {"id": 2, "name": "Gustavsson", "toi": "27:00", "came_in": {"sec": 780, "back": True}}
    text = timeline._change(gm, ("MIN", first, relief, False))
    assert text == "Filip Gustavsson came in for Jesper Wallstedt in the first and played 27:00 before Minnesota went back to Jesper Wallstedt for the third."


def test_reliever_with_the_win_says_so():
    W = SimpleNamespace(place=lambda t: "the Islanders")
    gm = SimpleNamespace(W=W, name=lambda pid: {1: "Ilya Sorokin", 2: "Semyon Varlamov"}[pid])
    relief = {"id": 2, "name": "Varlamov", "toi": "14:25", "shots": 5, "saves": 4, "won": True, "came_in": {"sec": 2842, "how": "mid"}}
    text = timeline._change(gm, ("NYI", {"id": 1, "name": "Sorokin", "ga": 2}, relief, False))
    assert text.endswith("stopped four of the five shots he faced and got the win.")
