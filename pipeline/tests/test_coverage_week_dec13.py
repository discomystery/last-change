"""Wording rules from the week of Dec 13-19 (outside-coverage notes)."""
from pipeline.export import previews, recaps, stories, timeline


def test_lone_surname_counts_as_second_subject():
    text = "Nikita Kucherov scored first, and Hedman struck late. Kucherov added an empty-net goal."
    assert "Kucherov added" in stories.one_subject(text)


def test_relief_only_for_goalies_who_did_not_start():
    assert stories._relief({"started": True}) == ""
    assert stories._relief({"started": False}) == " in relief"


def test_teammates_on_the_same_streak_share_one_item():
    N = {1: "Macklin Celebrini", 2: "Ivar Stenberg"}
    run = ("SJS", "a point in twelve straight games")
    items = [
        {"tag": "Streak", "text": "Macklin Celebrini has a point in twelve straight games.", "score": 60, "pid": 1, "run": run},
        {"tag": "Streak", "text": "Ivar Stenberg has a point in twelve straight games.", "score": 58, "pid": 2, "run": run},
        {"tag": "Against them", "text": "Macklin Celebrini has a point in five straight games against the Canucks.", "score": 50},
        {"tag": "Milestone", "text": "Someone else.", "score": 40},
    ]
    out = stories._merge_runs(items, N)
    assert [i["tag"] for i in out] == ["Streak", "Against them", "Milestone"]  # dropped later, when items are picked
    assert out[0]["text"] == "Macklin Celebrini and Ivar Stenberg each have a point in twelve straight games."
    assert out[0]["score"] == 61


def test_healthy_scratches_never_out_items():
    nhl = {"teams": {"CAR": {"scratched": [5, 6]}, "NYR": {"scratched": [7]}, "BOS": {}}}
    assert stories.projected_scratches(nhl) == {5, 6, 7}
    assert stories.projected_scratches(None) == set()


def test_no_should_in_penalty_context():
    assert all("should" not in s for s in previews.PEN_MORE)


def test_penalty_box_time_is_not_an_exit():
    assert recaps.Season.BOX_SLACK == 300
