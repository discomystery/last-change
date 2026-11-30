"""The post-game story's chronology (export/timeline.py)."""
from pipeline.export import timeline


class W:
    nick = {"MTL": "Canadiens", "NYR": "Rangers"}
    places = {"MTL": "Montréal", "NYR": "NY Rangers"}

    def the(self, t):
        return f"the {self.nick[t]}"

    def poss(self, t):
        return self.the(t) + "’"

    def place(self, t):
        return self.places[t] if not self.places[t].startswith("NY ") else self.the(t)


NAMES = {1: "Alex Newhook", 2: "Cole Caufield", 3: "Adam Fox", 4: "Will Cuylle", 5: "Nick Suzuki"}


def _game(goals, end="REG", **kw):
    said = set()

    def name(pid):
        if pid in said:
            return NAMES[pid].split(" ")[-1]
        said.add(pid)
        return NAMES[pid]
    hs = as_ = 0
    out = []
    for per, sec, home, p1, st in goals:
        hs, as_ = hs + home, as_ + (not home)
        out.append({"period": per, "sec": sec, "home": home, "p1": p1, "p2": None, "p3": None, "strength": st, "hs": hs, "as": as_,
                    "extra": st == "en", "goalie": False, "zone": "O", "own_extra": False})
    winner = "NYR" if hs > as_ else "MTL"
    return timeline.Game(goals=out, winner=winner, loser="MTL" if winner == "NYR" else "NYR", home="NYR", away="MTL", end=end, W=W(),
                         name=name, last=lambda p: NAMES[p].split(" ")[-1], said=said, N=NAMES, pk=lambda pool, *k: pool[0], **kw)


def test_goals_are_told_in_order_and_runs_merge():
    # MTL at NYR, 2026-04-02 as it went: two quick MTL goals, two NYR goals to tie, Caufield's second 47 s later
    gm = _game([(2, 130, False, 1, "ev"), (2, 234, False, 2, "ev"), (3, 500, True, 3, "ev"), (3, 785, True, 4, "ev"), (3, 832, False, 2, "ev")])
    out = timeline.paragraph(gm)
    assert out == ["Alex Newhook and Cole Caufield scored less than two minutes apart early in the second to put the Canadiens up 2-0.",
                   "Adam Fox scored midway through the third, and Will Cuylle followed less than five minutes after that to tie it 2-2.",  # a second pair, built differently  # no "luck ran out" when the go-ahead came right back
                   "Caufield struck again 47 seconds later to put the Canadiens ahead for good."]


def test_first_goal_rides_on_the_goal_and_a_late_cut_says_held_on():
    gm = _game([(1, 300, True, 3, "pp"), (2, 100, True, 4, "ev"), (3, 1100, False, 5, "ev")])
    gm.attach = {0: {"pre": "scored his first NHL goal"}}
    out = timeline.paragraph(gm)
    assert out[0] == "Adam Fox scored his first NHL goal on the power play early in the first to open the scoring for the Rangers."
    assert out[1] == "Will Cuylle made it 2-0 early in the second, and that one stood up as the winner."  # the official winner in a 2-1 game
    assert out[2] == "Nick Suzuki pulled the Canadiens within one with less than two minutes left, but the Rangers held on."


def test_empty_net_and_overtime_beats():
    gm = _game([(1, 500, False, 1, "ev"), (3, 1150, False, 2, "en")])
    assert timeline.paragraph(gm)[-1].endswith("Cole Caufield sealed it into the empty net with just under a minute left.")
    ot = _game([(2, 100, True, 3, "ev"), (3, 400, False, 1, "ev"), (4, 75, True, 4, "ev")], end="OT")
    assert timeline.paragraph(ot)[-1] == "Will Cuylle won it a little over a minute into overtime."


def test_only_goal_and_hat_trick_words():
    assert timeline.paragraph(_game([(2, 700, True, 3, "sh")])) == ["Adam Fox scored the only goal of the game shorthanded midway through the second."]
    gm = _game([(1, 100, True, 3, "ev"), (2, 100, False, 1, "ev"), (2, 900, True, 3, "ev"), (3, 1000, True, 3, "ev")])
    text = " ".join(timeline.paragraph(gm))
    assert "struck again" in text and any(x in text for x in ("completed his hat trick with less than four minutes left to make it 3-1.", "added insurance with less than four minutes left.", "made it 3-1 with less than four minutes left, and that was that."))


def test_shootout_decider_is_the_goal_the_loser_could_not_match():
    # the winner's LAST goal was named before; here the loser's one goal came after the winner's second
    tries = [{"tid": 1, "pid": 11, "scored": True}, {"tid": 2, "pid": 21, "scored": False},
             {"tid": 1, "pid": 12, "scored": True}, {"tid": 2, "pid": 22, "scored": True},
             {"tid": 1, "pid": 13, "scored": False}, {"tid": 2, "pid": 23, "scored": False}]
    pid, how, scorers = timeline.so_winner(tries, 1)
    assert (pid, how, scorers) == (12, "the shootout winner", [11, 12])
    only = [{"tid": 1, "pid": 11, "scored": True}, {"tid": 2, "pid": 21, "scored": False}, {"tid": 1, "pid": 12, "scored": False},
            {"tid": 2, "pid": 22, "scored": False}, {"tid": 1, "pid": 13, "scored": False}, {"tid": 2, "pid": 23, "scored": False}]
    assert timeline.so_winner(only, 1)[:2] == (11, "the only goal of the shootout")
    long = [{"tid": 1, "pid": 10 + i, "scored": False} for i in range(1, 5)]
    long = [x for i in range(1, 5) for x in ({"tid": 1, "pid": 10 + i, "scored": False}, {"tid": 2, "pid": 20 + i, "scored": False})]
    long += [{"tid": 1, "pid": 15, "scored": True}, {"tid": 2, "pid": 25, "scored": False}]
    assert timeline.so_winner(long, 1)[:2] == (15, "the only goal of the shootout")


def test_ordinals():
    assert [timeline.th(n) for n in (1, 2, 3, 11, 12, 21, 102, 1000)] == ["1st", "2nd", "3rd", "11th", "12th", "21st", "102nd", "1,000th"]


def test_short_sentences_join_in_pairs_and_periods_are_not_repeated():
    # Sora's review, 2026-10-19: clipped one-goal sentences in a row read choppy; join pairs, never two joins in a row
    gm = _game([(1, 300, False, 1, "ev"), (1, 700, True, 3, "ev"), (2, 500, True, 4, "ev"), (2, 900, False, 2, "ev")])
    out = timeline.paragraph(gm)
    assert out[0] == "Alex Newhook opened the scoring for the Canadiens early in the first, but Adam Fox tied it 1-1 for the Rangers midway through the period."
    assert len(out) == 3 and "the period" in out[0]


def test_runs_stay_inside_one_period():
    # CAR at CHI: a goal late in the first and two early in the second were told as "three goals in 4:25 late in the first"
    gm = _game([(1, 1150, True, 3, "ev"), (2, 60, True, 4, "ev"), (2, 140, True, 5, "ev")])
    out = " ".join(timeline.paragraph(gm))
    assert "three goals" not in out and "left in the first" in out  # the final minute by the clock (Nov 16)


def test_return_rides_on_his_goal_unless_a_star():
    base = {"kind": "return", "goals": 1, "weight": 60}
    assert timeline.rides_on_goal(base)
    assert not timeline.rides_on_goal({**base, "weight": 88})
    assert not timeline.rides_on_goal({**base, "goals": 0})
    assert not timeline.rides_on_goal({**base, "since": "2025-04-01"})


def test_a_long_stretch_without_a_shot_is_told_where_it_began_with_its_periods_named():
    # Boston at Carolina, 2026-10-27: 20:39 without a shot from 7:41 of the second (Sora, 2026-10-29)
    d = {"team": "MTL", "start": 1200 + 461, "end": 2400 + 500, "gap": 1239, "other": 12, "pp": 0, "ot": False, "rare": "season"}
    gm = _game([(2, 400, True, 3, "ev"), (3, 700, True, 4, "ev")], droughts=[d])
    out = timeline.paragraph(gm)
    assert out[1] == ("The Canadiens went more than 20 minutes without a shot on goal, from early in the second to midway through the third, "
                      "while the Rangers put twelve on net.")  # not "from early in the period": the periods stay named
    assert out[2] == "Most teams don’t go that long without a shot even once a season."
    assert out[3].startswith("Will Cuylle made it 2-0")


def test_shot_droughts_from_puck_drop_and_to_the_horn():
    a = {"team": "MTL", "start": 0, "end": 1100, "gap": 1100, "other": 3, "pp": 120, "ot": False, "rare": None}
    b = {"team": "NYR", "start": 2400 + 200, "end": 3600, "gap": 1000, "other": 5, "pp": 0, "ot": True, "rare": None}
    assert timeline._drought(_game([]), a) == ["\x01The Canadiens didn’t get their first shot on goal until late in the first, "
                                               "more than 18 minutes into the game, even with a power play in that stretch."]
    assert timeline._drought(_game([]), b) == ["\x01The Rangers didn’t get a shot on goal over the final 16 minutes of regulation."]


def test_a_blowout_does_not_repeat_itself():
    # CAR 7-0 WPG, 2026-11-01 as it went (home = Rangers here): one goal, then three two-goal runs. The story said
    # "and the Jets had no answer" three times and built every run "X and Y scored ... apart ... to make it" (Sora:
    # "really repetitive")
    gm = _game([(1, 200, True, 3, "sh"), (2, 100, True, 4, "ev"), (2, 124, True, 5, "ev"), (2, 600, True, 1, "ev"),
                (2, 690, True, 2, "ev"), (3, 200, True, 3, "ev"), (3, 300, True, 4, "ev")])
    gm.pk = lambda pool, *k: pool[0]
    out = timeline.paragraph(gm)
    text = " ".join(out)
    assert text.count("answer") == 1, text
    runs = [s for s in out if " apart " in s or " followed " in s]
    assert len(runs) >= 2
    assert len({s.split(" ", 2)[1] for s in runs}) == len(runs) or len({s[:12] for s in runs}) == len(runs), runs
    from pipeline.export import textcheck
    repeated = [f for f in textcheck.check_story({"paras": [text]}) if f["why"] == "same phrase twice in one story"]
    assert not repeated, repeated


def test_a_colourful_lead_verb_is_used_once():
    gm = _game([(1, 100, True, 3, "ev"), (1, 900, True, 4, "ev"), (2, 500, True, 5, "ev"), (3, 100, True, 1, "ev"), (3, 700, True, 2, "ev")])
    gm.pk = lambda pool, *k: pool[1] if len(pool) > 1 else pool[0]  # always reach for "stretched the lead"
    text = " ".join(timeline.paragraph(gm))
    assert text.count("stretched the lead") <= 1, text


def test_a_second_first_goal_for_a_new_club_reads_differently_in_game_order():
    gm = _game([(1, 300, True, 3, "ev"), (1, 900, True, 4, "ev"), (2, 300, True, 5, "ev")])
    found = [{"kind": "club_goal", "pid": 5, "team": "NYR", "goal": 2}, {"kind": "club_goal", "pid": 4, "team": "NYR", "goal": 1}]
    att, _ = timeline.attachments(gm, found, {})
    assert att[1]["pre"] == "scored his first goal for the Rangers"
    assert att[2]["pre"] == "scored for the first time since joining the Rangers"


def test_late_tie_keeps_its_own_sentence_and_a_quick_answer_drops_the_closer():
    # CBJ at PHI, Oct 27: a cut with five minutes left and the tie with 11 seconds left were one "run" ending "to tie it"
    gm = _game([(1, 300, False, 1, "ev"), (1, 400, False, 2, "ev"), (3, 904, True, 3, "ev"), (3, 1189, True, 4, "ev"), (4, 150, False, 5, "ev")], end="OT")
    gm.goals[3]["own_extra"] = True
    out = " ".join(timeline.paragraph(gm))
    assert "apart" not in out.split("Adam Fox")[1].split(".")[0]
    assert "With the goalie pulled and 11 seconds left, Will Cuylle tied it" in out
    # NJD at VGK, Oct 30: a 2-1 lead tied 54 seconds later is not "and that was all they would get"
    gm = _game([(1, 100, True, 3, "ev"), (1, 900, False, 1, "ev"), (1, 990, False, 2, "ev"), (1, 1044, True, 4, "ev"), (2, 300, True, 3, "ev")])
    out = " ".join(timeline.paragraph(gm))
    assert "all they would get" not in out and "didn’t score again" not in out


def test_comeback_go_ahead_says_first_time_or_back_ahead():
    # down 2-0, tied, then ahead: they never led, so "ahead for the first time", not "to complete the comeback" (Nov 1)
    gm = _game([(1, 300, False, 1, "ev"), (1, 900, False, 2, "ev"), (1, 1100, True, 3, "ev"), (2, 100, True, 4, "ev"), (2, 1100, True, 5, "ev"),
                (3, 300, True, 4, "ev"), (3, 1000, True, 3, "ev")])
    text = " ".join(timeline.paragraph(gm))
    assert "Nick Suzuki put the Rangers ahead for the first time late in the period." in text
    # led 1-0, fell behind 3-1, then in front again
    gm = _game([(1, 300, True, 3, "ev"), (1, 700, False, 1, "ev"), (1, 1000, False, 2, "ev"), (2, 100, False, 1, "ev"), (2, 300, True, 4, "ev"),
                (2, 500, True, 3, "ev"), (2, 1150, True, 5, "ev"), (3, 300, True, 4, "ev"), (3, 1000, True, 3, "ev")])
    text = " ".join(timeline.paragraph(gm))
    assert "Nick Suzuki put the Rangers back ahead with just under a minute left in the second" in text and "complete the comeback" not in text


def test_a_close_regulation_winner_says_whose_goal_won_it():
    # a tying goal and the winner 90 s apart late in a 3-2 game are not one "scored ... apart" run (Kartye, Nov 5)
    gm = _game([(1, 300, False, 1, "ev"), (2, 300, True, 3, "ev"), (2, 900, False, 2, "ev"), (3, 820, True, 4, "ev"), (3, 910, True, 5, "ev")])
    out = timeline.paragraph(gm)
    assert "Nick Suzuki put the Rangers ahead for good" in out[-1] and " apart " not in out[-1]


def test_a_goalie_replaced_at_the_break_after_two_is_not_pulled():
    # DET at TBL, Nov 7: Tarasov came in for the second after Gibson gave up two
    gm = _game([(1, 300, True, 3, "ev"), (1, 900, True, 4, "ev")])
    gm.W.places["DET"] = "Detroit"
    c = ("DET", {"id": 1, "name": "John Gibson", "ga": 2}, {"id": 2, "name": "Daniil Tarasov", "came_in": {"sec": 1200}}, "break")
    # and no reason either way (SEA at EDM, outside notes Nov 27: Grubauer left hurt after two)
    assert timeline._change(gm, c) == "Cole Caufield replaced Alex Newhook in net for Detroit to start the second."


def test_a_reliever_gets_his_saves_and_no_rest_of_the_period():
    # PIT at BUF, outside notes Nov 27: "turned to Alex Lyon for the rest of the second" (he played into the third),
    # and his 17 of 18 went untold
    gm = _game([(1, 300, True, 3, "ev"), (1, 900, True, 4, "ev")])
    gm.W.places["DET"] = "Detroit"
    c = ("DET", {"id": 1, "name": "John Gibson", "ga": 4}, {"id": 2, "name": "Daniil Tarasov", "came_in": {"sec": 1500}, "shots": 18, "saves": 17}, True)
    out = timeline._change(gm, c)
    assert "rest of" not in out and out.endswith("stopped 17 of the 18 shots he faced.")
    c[2].update(shots=2, saves=2)
    assert timeline._change(gm, c).endswith("stopped both shots he faced.")


def test_a_first_point_rides_on_the_goal_he_set_up():
    # "Viggo Björck picked up his first NHL point." opened a story before any goal had been told (Nov 5)
    gm = _game([(1, 300, True, 3, "ev"), (2, 500, True, 4, "ev")])
    gm.goals[1]["p2"] = 5
    att, told = timeline.attachments(gm, [{"kind": "first_point", "pid": 5, "team": "NYR"}], {})
    assert 5 in told and att[1]["tail"] == "with \x005\x00 picking up his first NHL point on the goal"


def test_insurance_that_became_the_official_winner_is_not_a_second_winner():
    # DET at STL, outside notes Nov 10: "put the Blues ahead for good" then "... and that one stood up as the winner"
    gm = _game([(1, 300, False, 1, "ev"), (2, 300, True, 3, "ev"), (2, 420, True, 4, "ev"), (3, 900, True, 5, "ev"), (3, 1150, False, 2, "ev")])
    text = " ".join(timeline.paragraph(gm))
    assert "stood up as the winner" not in text and "that insurance goal turned out to be the winner" in text


def test_a_period_named_later_in_a_sentence_does_not_rename_an_earlier_one():
    # DET at FLA, Nov 12: "17 seconds into the period, and ... dropped the gloves early in the second"
    out = timeline._periods(["Raymond pushed the lead to 3-1 just 17 seconds into the second, and they dropped the gloves early in the second."])
    assert out == ["Raymond pushed the lead to 3-1 just 17 seconds into the second, and they dropped the gloves early in the period."]


def test_an_empty_net_goal_the_other_side_answered():
    gm = _game([(1, 300, True, 3, "ev"), (2, 300, True, 4, "ev"), (3, 1100, True, 5, "en"), (3, 1150, False, 2, "ev")])
    text = " ".join(timeline.paragraph(gm))
    assert "didn’t stop" not in text and "still answered" not in text


def test_a_power_play_goal_keeps_its_own_sentence_beside_an_even_strength_one():
    # VAN at VGK, Nov 15: "Pettersson and Karlsson scored four and a half minutes apart" dropped the power play
    gm = _game([(1, 300, True, 3, "pp"), (1, 500, True, 4, "ev"), (3, 600, False, 5, "ev")])
    text = " ".join(timeline.paragraph(gm))
    assert "apart" not in text and "on the power play" in text


def test_a_run_that_spills_into_the_next_part_of_the_period_is_placed_by_both_ends():
    # EDM at PHI, Nov 15: 12:13 to 17:12 read "midway through the second"
    gm = _game([(1, 100, True, 3, "ev"), (2, 733, False, 1, "ev"), (2, 1032, False, 2, "ev"), (3, 900, True, 4, "ev"), (3, 1000, True, 5, "ev")], end="REG")
    text = " ".join(timeline.paragraph(gm))
    assert "in the second half of the second" in text and "midway through the second" not in text


def test_a_late_overtime_winner_gives_the_clock():
    # CHI at CGY, Nov 21: Rinzel won it with 15 seconds left in overtime
    assert timeline.when({"period": 4, "sec": 285}) == "with 15 seconds left in overtime"
    assert timeline.when({"period": 4, "sec": 120}).endswith("into overtime")


def test_one_sides_big_period_is_theirs():
    # EDM at CAR, Nov 21: "seven goals in the second period alone" hid the Hurricanes' five
    gm = _game([(2, 60, True, 3, "ev"), (2, 200, False, 1, "ev"), (2, 400, True, 4, "ev"), (2, 700, True, 5, "ev"),
                (2, 1000, False, 2, "ev"), (2, 1100, True, 3, "ev"), (2, 1150, True, 4, "ev")])
    text = " ".join(timeline.paragraph(gm))
    assert "The Rangers scored five times in the second." in text and "period alone" not in text


def test_the_side_that_stopped_scoring_is_named():
    # CBJ at TOR, Nov 21: "Blueger stretched the lead to 3-1, but they didn’t score again"
    gm = _game([(1, 300, False, 1, "ev"), (1, 600, False, 2, "ev"), (3, 300, True, 3, "ev"), (3, 600, True, 4, "ev"), (3, 900, True, 5, "ev")])
    text = " ".join(timeline.paragraph(gm))
    # "they" only when the sentence already named that side and not the other one
    sent = next(x for x in text.split(". ") if "score again" in x or "would get" in x)
    assert "Canadiens" in sent and "Rangers" not in sent
