"""Story and preview rules from the week of Nov 29 to Dec 5 (outside-coverage notes)."""
from pipeline.export import outlook, timeline
from pipeline.ingest import nhl_previews
from pipeline.tests.test_timeline import _game


def test_two_empty_netters_by_two_scorers_are_one_clause():
    gm = _game([(1, 300, True, 3, "ev"), (3, 1110, True, 4, "en"), (3, 1170, True, 5, "en")])
    text = " ".join(timeline.paragraph(gm))
    assert "Will Cuylle and Nick Suzuki then added empty-net goals, the first with a minute and a half left, and it finished 3-0." in text
    assert "added the empty-netter" not in text and "added an empty-net goal" not in text


def test_a_quick_answer_that_cuts_the_lead_reads_answered():
    gm = _game([(1, 300, True, 3, "ev"), (1, 600, False, 1, "ev"), (2, 300, True, 4, "ev"), (2, 900, True, 5, "ev"), (3, 100, True, 3, "ev"),
                (3, 155, False, 2, "ev")])
    text = " ".join(timeline.paragraph(gm))
    assert "Cole Caufield answered 55 seconds later to " in text
    assert ", 55 seconds later" not in text


def test_a_two_man_advantage_goal_says_so():
    gm = _game([(1, 300, True, 3, "pp"), (2, 300, True, 4, "ev")])
    gm.goals[0]["two"] = True
    assert "on a 5-on-3" in " ".join(timeline.paragraph(gm))


def test_a_shot_drought_with_a_goal_inside_is_told_after_it():
    d = {"team": "MTL", "start": 1200 + 100, "end": 1200 + 1100, "gap": 1000, "other": 9, "pp": 0, "ot": False, "rare": None}
    gm = _game([(1, 300, True, 3, "ev"), (2, 500, True, 4, "ev"), (3, 700, True, 5, "ev")], droughts=[d])
    out = timeline.paragraph(gm)
    at = lambda s: next(i for i, x in enumerate(out) if s in x)
    assert at("without a shot on goal") > at("Will Cuylle")


def test_status_report_injury_returns_and_suspension_returns_are_read():
    people = {1: ("CHI", "Wyatt", "Kaiser"), 2: ("ANA", "Lucas", "Carlsson"), 3: ("SJS", "Kiefer", "Sherwood"), 4: ("ANA", "Troy", "Terry")}
    aliases = {"CHI": ["Chicago", "Blackhawks"], "ANA": ["Anaheim", "Ducks"], "SJS": ["San Jose", "Sharks"]}
    facts = nhl_previews.status_facts(
        "Kaiser returns to the lineup after serving a three-game suspension. Carlsson will return after missing five games. "
        "Sherwood was activated off injured reserve and will play. Terry could return after missing two games.", aliases, people)
    got = {(f["kind"], f["players"][0]): f for f in facts}
    assert got[("suspension", 1)]["state"] == "returns" and got[("suspension", 1)]["games"] == 3
    assert got[("back", 2)]["games"] == 5 and got[("back", 3)]["ir"]
    assert ("back", 4) not in got  # a maybe is not a fact


def test_the_lean_passes_over_a_player_nhl_com_projects_to_dress():
    lu = {"without": "Pastrňák", "maybe": False, "sure": True,
          "cands": [{"id": 8, "name": "Pastrňák", "maybe": False, "sure": True}, {"id": 9, "name": "Lindholm", "maybe": True, "sure": True}]}
    got = outlook._expected(lu, {8})
    assert got["without"] == "Lindholm" and got["maybe"]
    assert outlook._expected(lu, {8, 9})["without"] is None
    assert outlook._expected(lu, None) is lu
