"""Preview "Missing" items leave out players NHL.com projects to dress (Panarin and Keller, Nov 23)."""
import polars as pl

from pipeline.export.stories import _missing_regulars


def _per():
    return pl.DataFrame({
        "player_id": [1, 2, 3, 4],
        "gp": [10, 10, 10, 10],
        "toi": [1000.0, 900.0, 800.0, 700.0],
        "pos": ["C", "L", "R", "D"],
        "last": [101, 103, 101, 104],
    })


def test_missed_players_found():
    gone = _missing_regulars(_per(), [101, 102, 103, 104], set(), set())
    assert sorted(p for _, p in gone[3]) == [1, 3]
    assert [p for _, p in gone[1]] == [2]


def test_projected_player_left_out():
    gone = _missing_regulars(_per(), [101, 102, 103, 104], set(), {1})
    assert [p for _, p in gone[3]] == [3]


def test_out_player_left_out():
    gone = _missing_regulars(_per(), [101, 102, 103, 104], {2}, set())
    assert 1 not in gone


def test_new_york_clubs_take_a_plural_verb():
    from pipeline.export.stories import Words
    W = Words({"NYR": "NY Rangers", "VGK": "Vegas"})
    assert W.place_verb("NYR", "has", "have") == "The Rangers have"
    assert W.place_verb("VGK", "has", "have") == "Vegas has"


def test_textcheck_flags_this_weeks_slips():
    from pipeline.export.textcheck import check_text
    assert check_text("Going in, the Rangers has allowed 2.64 goals a game.")
    assert check_text("The third period was a wild one.")
    assert not check_text("The third period brought four goals.")


def test_behind_in_the_third():
    from pipeline.export.stories import behind_in_third
    g = lambda p, t: {"period": p, "team": t}
    side = lambda x: x["team"]
    # STL down 3-2 in the third, then three straight: a comeback, never "hold off"
    stl = [g(1, "DAL"), g(1, "STL"), g(2, "DAL"), g(2, "STL"), g(3, "DAL"), g(3, "STL"), g(3, "STL"), g(3, "STL")]
    assert behind_in_third(stl, side, "STL")
    # behind only in the first: not a third-period comeback
    assert not behind_in_third([g(1, "DAL"), g(2, "STL"), g(2, "STL"), g(3, "STL")], side, "STL")
    # behind going into the third
    assert behind_in_third([g(2, "DAL"), g(3, "STL"), g(3, "STL")], side, "STL")
