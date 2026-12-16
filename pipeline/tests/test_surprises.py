from pipeline.export import surprises


def test_classify_tells_a_break_from_a_bigger_version_of_the_habit():
    # Usually 55% of the shots (league middle 50, night-to-night spread 8).
    assert surprises.classify(55, 40, 50, 8) == "break"
    assert surprises.classify(55, 70, 50, 8) == "further"
    assert surprises.classify(58, 51, 50, 8) == "muted"
    assert surprises.classify(50.5, 70, 50, 8) == "unusual"


def test_pick_one_per_kind_and_never_empty():
    c = lambda kind, score: {"kind": kind, "score": score, "tag": "x", "head": kind, "body": ""}
    shown = surprises.pick([c("shots", 3.0), c("shots", 2.5), c("goalie", 2.0), c("lineup", 1.2), c("chances", 0.4)])
    assert [s["kind"] for s in shown] == ["shots", "goalie"]
    quiet = surprises.pick([c("lineup", 1.7), c("chances", 0.4)])  # a twist needs about a one-in-twenty night (SMALL)
    assert [s["kind"] for s in quiet] == ["lineup"] and quiet[0]["mild"]
    assert surprises.pick([c("chances", 0.4)])[0]["kind"] == "form"


def test_a_call_that_held_big_is_not_a_surprise_and_a_flipped_one_names_the_call():
    from pipeline.export import surprises as sr
    held = {"id": "1-1", "kind": "clash", "metric": "quality", "team": "STL", "opp": "SJS", "head": "St. Louis gets to the dangerous areas", "verdict": "held", "check": {}}
    missed = {"id": "1-2", "kind": "edge", "metric": "pp", "team": "BOS", "opp": "WPG", "head": "Boston’s power play outclasses Winnipeg’s",
              "verdict": "missed", "check": {"team": "BOS", "opp": "WPG"}}
    cands = [{"kind": "chances", "score": 2.25, "head": "St. Louis got to the dangerous areas", "body": "b1", "sig": ("quality", "STL", True)},
             {"kind": "special", "score": 2.0, "head": "Winnipeg’s power play came alive", "body": "b2", "sig": ("pp", "WPG", True)},
             {"kind": "shots", "score": 2.0, "head": "San Jose buried St. Louis in shots", "body": "b3", "sig": ("shots", "SJS", True)}]
    kept, beyond = sr.against_calls(cands, [held, missed])
    assert beyond == {"1-1": {"head": "St. Louis got to the dangerous areas", "body": "b1", "score": 2.25}}
    assert [c["head"] for c in kept] == ["Winnipeg’s power play came alive", "San Jose buried St. Louis in shots"]
    assert kept[0]["flipped"] == "Boston’s power play outclasses Winnipeg’s" and "flipped" not in kept[1]
    assert all("sig" not in c for c in sr.pick(kept))


def test_a_known_weakness_getting_worse_is_bad_to_worse_not_out_of_character():
    # Philadelphia's power play: about league average by chances (7.5 vs 7.6) but last in real conversion for years,
    # against Carolina's top kill. A dry night is "bad to worse", told from the power play's side.
    assert surprises.classify(6.7, 1.4, 7.6, 5, standing=-2.7, own=-1.2, opp=-1.5) == "worse"
    # the same night against an average kill, from a power play nobody knows for anything
    assert surprises.classify(7.5, 1.4, 7.6, 5, standing=0.1, own=0.1, opp=0.0) == "unusual"
    # a known strength that went further
    assert surprises.classify(7.0, 12.0, 6.3, 3, standing=1.5, own=1.2, opp=0.3) == "better"
    # a lean that is real but not famous goes "further"; one that flipped breaks the pattern
    assert surprises.classify(7.0, 12.0, 6.3, 3, standing=0.7, own=0.6, opp=0.1) == "further"
    assert surprises.classify(7.0, 2.0, 6.3, 3, standing=1.5, own=1.2, opp=0.3) == "break"
    # an opponent's famous kill smothering an average power play is the kill's "good to better"
    assert surprises.classify(6.5, 1.0, 7.6, 5, standing=-1.1, own=-0.1, opp=-1.0) == "better"


def test_reputation_words():
    assert surprises._rep_words([32, 32, 32, 30, 32]) == ("last in the league", "in four of the last five seasons")
    assert surprises._rep_words([1, 2, 1, 1, 11]) == ("first in the league", "in three of the last five seasons")
    assert surprises._rep_words([2, 3, 1, 3, 2]) == ("in the top three", "in each of the last five seasons")
    assert surprises._rep_words([12, 18, 20, 9, 15]) is None
    assert surprises._and(["A has ranked last in four of the last five seasons", "B has ranked first in three of the last five seasons"]) == \
        "A has ranked last in four of the last five seasons, and B has ranked first in three of them"


def test_a_goalie_only_steals_one_when_he_saved_more_than_the_winning_margin():
    places = {"CAR": "Carolina", "PHI": "Philadelphia"}
    gl = lambda ga, xga: {"team": "CAR", "name": "F. Andersen", "ga": ga, "xga": xga, "gsax": xga - ga, "shots": 30, "started": True}
    won = {"CAR": True, "PHI": False}
    # won 7-2 with seven goals at even strength or better: saving 1.5 more than expected stole nothing
    blowout = {"CAR": 7, "PHI": 2, "goals": {"CAR": 7, "PHI": 2}, "non_en": {"CAR": 7, "PHI": 2}}
    assert "stole" not in surprises.goalie_night(gl(2, 3.5), places, blowout, won)["head"]
    # won 2-1 plus an empty-netter (3-1): the margin without it is one goal, so 2.5 saved above expected stole it
    close = {"CAR": 3, "PHI": 1, "goals": {"CAR": 3, "PHI": 1}, "non_en": {"CAR": 2, "PHI": 1}}
    c = surprises.goalie_night(gl(1, 3.5), places, close, won)
    assert c["head"] == "F. Andersen stole one" and "not counting empty-net goals" in c["body"]
    # no goals against is a shutout, and it is told as one
    shut = {"CAR": 4, "PHI": 0, "goals": {"CAR": 4, "PHI": 0}, "non_en": {"CAR": 4, "PHI": 0}}
    s = surprises.goalie_night(gl(0, 1.2), places, shut, won)
    assert s["head"] == "A shutout for F. Andersen" and "stopped all 30 shots" in s["body"]


def test_a_skater_leaving_turns_a_short_bench_or_a_new_line_into_something_the_team_had_to_do():
    places = {"MIN": "Minnesota", "VGK": "Vegas"}
    depth = surprises.team_stat("depth", "MIN", "VGK", 36.0, 42.0, 42.0, places)
    trio = {"kind": "lineup", "score": 1.2, "tag": "Broke the pattern", "head": "Vegas tried a different line", "body": "",
            "_trio": ("VGK", "A, B, D", 600, {1, 2, 4})}
    sturm = {"id": 9, "name": "Nico Sturm", "pos": "C", "sec": 1066, "ejected": False}
    top = {"id": 3, "name": "C Three", "pos": "R", "sec": 1500, "ejected": False}
    out = surprises.forced([dict(depth), dict(trio)], {"MIN": [sturm], "VGK": [top]}, {"VGK": [[1, 2, 3]]}, places)
    assert out[0]["head"] == "Minnesota had to shorten their bench" and out[0]["tag"] == "Out of the ordinary"
    assert out[0]["body"].startswith("After Nico Sturm left late in the first period, Minnesota’s bottom-six forwards played 36%")
    assert "about once every" in out[0]["body"] and out[0]["score"] == depth["score"]
    assert out[1]["head"] == "Vegas had to shuffle their lines" and "_trio" not in out[1]
    assert out[1]["body"].startswith("After C Three left in the second period, A, B, D played 10:00")
    # a defenseman leaving explains no bench; nobody leaving leaves the card as it was
    d = {**sturm, "pos": "D"}
    assert surprises.forced([dict(depth)], {"MIN": [d]}, {}, places)[0]["head"] == "Minnesota shortened their bench"
    assert surprises.forced([dict(trio)], {}, {"VGK": [[1, 2, 3]]}, places)[0]["head"] == "Vegas tried a different line"
    assert surprises.when_left(2400) == "after the second period" and surprises.when_left(100) == "early in the first period"
    assert surprises.left_clause([{**sturm, "ejected": True}]) == "After Nico Sturm was ejected late in the first period"


def test_good_looks_on_a_handful_of_shots_are_not_a_defense_picked_apart():
    # CAR at CBJ, 2026-12-15 (KJ): Columbus's shots were far better than usual, but Carolina held them to 33 attempts,
    # so their chances added up to an ordinary night. That is told as a trade of volume for quality, never as Carolina's
    # defense picked apart, and it can only top up the list.
    places = {"CBJ": "Columbus", "CAR": "Carolina"}
    few = {"cf": 33, "cf_exp": 44.0, "xg": 2.0, "xg_exp": 1.9, "scale": 0.74}
    c = surprises.team_stat("quality", "CBJ", "CAR", 0.112, 0.065, 0.063, places, 0.071, vol=few)
    assert c["head"] == "Columbus got good looks, but not many of them" and "apart" not in c["head"]
    assert c["body"].startswith("Carolina held Columbus to 33 shot attempts at 5-on-5, when about 44 would be usual against Carolina.")
    assert "about what they would usually get against Carolina" in c["body"] and c["score"] < surprises.BIG
    # the same quality with the chances adding up too keeps the usual card
    many = {**few, "cf": 50, "cf_exp": 44.0, "xg": 3.6, "scale": 1.2}
    assert "but not many" not in surprises.team_stat("quality", "CBJ", "CAR", 0.112, 0.065, 0.063, places, 0.071, vol=many)["head"]
    # a pile of poor shots that still added up is not a defense that took the good looks away
    pile = {"cf": 60, "cf_exp": 45.0, "xg": 1.9, "xg_exp": 2.0, "scale": 1.3}
    d = surprises.team_stat("quality", "CBJ", "CAR", 0.046, 0.065, 0.063, places, 0.065, vol=pile)
    assert d["head"] == "Columbus got their shots, but few good ones" and d["body"].startswith("Columbus piled up 60")
