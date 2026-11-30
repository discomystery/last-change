"""The fuller preview's wording rules (pipeline/export/preview_more.py) and its timing words (stories.when_before)."""
from pipeline.export import preview_more as pm
from pipeline.export.stories import when_before


class W:
    def the(self, t):
        return {"FLA": "the Panthers", "WPG": "the Jets"}[t]

    def poss(self, t):
        return self.the(t) + "’"

    def place(self, t):
        return {"FLA": "Florida", "WPG": "Winnipeg"}[t]

    def place_verb(self, t, sing, plural):
        return f"{self.place(t)} {sing}"


def dims(**kw):
    return {"dims": {k: {"blend": {"pct": p, "rank": r}} for k, (p, r) in kw.items()}}


def test_three_top_ranks_in_one_family_read_as_an_identity():
    fp = {"FLA": dims(physical=(98, 1), forecheck=(98, 1), rough=(97, 1))}
    s = pm.style("FLA", pm._picks("FLA", fp), W())
    assert s.startswith("The Panthers are the league’s most physical team: first in")


def test_one_identity_a_team_and_its_rank_is_not_repeated():
    fp = {"FLA": dims(forecheck=(99, 1), physical=(97, 2))}
    s = pm.style("FLA", pm._picks("FLA", fp), W())
    assert s.count("than anyone") + s.count("league’s") == 1
    assert "first in forecheck" not in s


def test_a_low_rank_is_never_told():
    fp = {"WPG": dims(rough=(3, 31), pace=(10, 29))}
    s = pm.style("WPG", pm._picks("WPG", fp), W())
    assert "31st" not in s and "29th" not in s


def test_strengths_and_weaknesses_take_one_but():
    fp = {"WPG": dims(qualityAllowed=(97, 1), suppression=(5, 31))}
    s = pm.style("WPG", pm._picks("WPG", fp), W())
    assert s.startswith("The Jets keep dangerous shots away better than anyone, but give up a lot of shots: only one team gives up more shots")
    assert s.count(" but ") == 1


def test_a_figure_mid_list_goes_in_brackets_and_replaces_the_rank():
    fp = {"WPG": dims(volume=(95, 2), longShifts=(4, 30))}
    stats = {"volume": {"hi": ("32.7 shots a game", "second most")}}
    s = pm.style("WPG", pm._picks("WPG", fp), W(), stats)
    assert "(32.7 shots a game, second most)" in s or "32.7 shots a game (second most)" in s
    assert "second in shot volume" not in s


def test_bouncy_habits_are_left_out():
    fp = {"WPG": dims(rebounds=(1, 32), turnover=(99, 1))}
    assert pm._picks("WPG", fp) == []


def test_a_shared_habit_is_said_once(monkeypatch):
    monkeypatch.setattr(pm, "scoring", lambda *a: None)
    monkeypatch.setattr(pm, "stat_words", lambda *a: {})
    fp = {"FLA": dims(icing=(98, 1), physical=(97, 2)), "WPG": dims(icing=(90, 4), pace=(5, 31))}
    s = pm.how_they_play("WPG", "FLA", fp, 2026, "2026-10-30", W())
    assert s.startswith("The Panthers and the Jets both rarely ice the puck.")
    assert s.count("ice the puck") == 1


def test_what_the_styles_mean_together():
    fp = {"FLA": dims(pp=(95, 2)), "WPG": dims(pk=(10, 29))}
    lines = pm.consequences("WPG", "FLA", fp, W(), set())
    assert lines[0][1] == "the Panthers’ power play could do real damage when the Jets are shorthanded"
    assert pm.consequences("WPG", "FLA", fp, W(), {"pp"}) == []  # a call already says it


def test_a_call_is_told_in_the_pairing_words():
    assert pm.meet_line("duel", "pp", "FLA", "WPG", W()) == "The Panthers’ power play against the Jets’ penalty killers is strength against strength."
    assert pm.meet_line("edge", "pp", "FLA", "WPG", W()) is None


def test_consequences_join_the_paragraph(monkeypatch):
    monkeypatch.setattr(pm, "scoring", lambda *a: None)
    monkeypatch.setattr(pm, "stat_words", lambda *a: {})
    fp = {"FLA": dims(pp=(95, 2), forecheck=(96, 2)), "WPG": dims(pk=(10, 29), longShifts=(10, 29))}
    s = pm.how_they_play("WPG", "FLA", fp, 2026, "2026-10-30", W(), key=(1,))
    assert "could do real damage when" in s and "forecheck could keep" in s
    # each meeting line rides on the habit it comes from, right after that club's list (Sora, 2026-10-30)
    assert "They also get pinned in their own end on long shifts, so the Panthers’ forecheck could keep them pinned" in s
    assert "power plays, and that could do real damage when the Jets are shorthanded" in s


def test_a_power_play_meets_a_dangerous_kill():
    fp = {"FLA": dims(pp=(90, 3), physical=(97, 2)), "WPG": dims(pk=(20, 26), powerKill=(95, 2), quality=(5, 31))}
    lines = [(t, k) for _, t, k in pm.consequences("WPG", "FLA", fp, W(), set())]
    assert lines[0][1] == {("FLA", "pp"), ("WPG", "pk")}


def test_a_line_pairs_only_with_the_habit_on_its_own_side(monkeypatch):
    """The Rangers' power play against the Oilers' kill is not told beside the Oilers' own power play."""
    monkeypatch.setattr(pm, "scoring", lambda *a: None)
    monkeypatch.setattr(pm, "stat_words", lambda *a: {})
    fp = {"WPG": dims(pp=(97, 1), depth=(2, 32)), "FLA": dims(physical=(97, 2), inClose=(95, 2))}
    line = ("The Panthers’ power play could do real damage when the Jets are shorthanded.", pm.partners({"pp"}, "FLA", "WPG"))
    s = pm.how_they_play("WPG", "FLA", fp, 2026, "2026-10-30", W(), gists=[line], key=(1,))
    assert "also have the league’s most dangerous power play, so" not in s and "power play could do real damage" in s


def test_depth_at_the_low_end_reads_as_stars():
    fp = {"WPG": dims(depth=(2, 32), pace=(90, 4))}
    s = pm.style("WPG", pm._picks("WPG", fp), W())
    assert "lean on their stars more than any team in the league" in s and "bottom six" not in s


def test_a_line_whose_habits_were_not_told_gets_no_lead_in(monkeypatch):
    monkeypatch.setattr(pm, "scoring", lambda *a: None)
    monkeypatch.setattr(pm, "stat_words", lambda *a: {})
    fp = {"FLA": dims(physical=(97, 2)), "WPG": dims(pace=(5, 31))}
    s = pm.how_they_play("WPG", "FLA", fp, 2026, "2026-10-30", W(), gists=[("The Panthers’ power play could do real damage.", {"pp", "pk"})], key=(1,))
    assert "That means" not in s and "Put that together" not in s


def test_earlier_games_are_told_by_day():
    assert when_before("2026-10-29", "2026-10-30") == "last night"
    assert when_before("2026-10-27", "2026-10-30") == "on Tuesday"
    assert when_before("2026-10-21", "2026-10-30") == "on Oct 21"
    assert when_before("2026-10-29", None) == "last time out"


def test_a_rank_rides_on_its_habit():
    fp = {"WPG": dims(longShifts=(92, 3), quality=(2, 32))}
    s = pm.style("WPG", pm._picks("WPG", fp), W())
    assert s == "The Jets rarely get pinned in their own end (third in the league), but take a lot of low-quality shots: no team averages a lower chance of scoring per shot"


def test_a_shared_habit_one_club_leads_is_said_once(monkeypatch):
    monkeypatch.setattr(pm, "scoring", lambda *a: None)
    monkeypatch.setattr(pm, "stat_words", lambda *a: {})
    fp = {"FLA": dims(pace=(75, 8), physical=(97, 2)), "WPG": dims(pace=(95, 2), quality=(5, 31))}
    s = pm.how_they_play("WPG", "FLA", fp, 2026, "2026-10-30", W(), key=(1,))
    assert "Both teams like to play fast, especially the Jets, so" in s and "fastest" not in s
    tips = {}
    s = pm.how_they_play("WPG", "FLA", fp, 2026, "2026-10-30", W(), key=(1,), tips=tips)
    assert "especially the Jets (2nd), so" in s and "low-quality shots (31st)" in s
    assert tips["list"][0].startswith("31st of 32 in shot quality") and tips["list"][-1].startswith("2nd of 32 in pace")


def test_a_power_play_line_names_the_kill_it_faces(monkeypatch):
    """Two clubs dangerous shorthanded are told together with both ranks, and the power-play line says it is the kill,
    not the shorthanded threat, that it could hurt (Sora, 2026-10-30)."""
    monkeypatch.setattr(pm, "scoring", lambda *a: None)
    monkeypatch.setattr(pm, "stat_words", lambda *a: {})
    fp = {"FLA": dims(powerKill=(98, 1), pp=(73, 9), qualityAllowed=(2, 32)),
          "WPG": dims(powerKill=(95, 2), pk=(27, 24), quality=(10, 29))}
    line = ("The Panthers’ power play could do real damage when the Jets are shorthanded.", pm.partners({"pp"}, "FLA", "WPG"))
    tips = {}
    s = pm.how_they_play("WPG", "FLA", fp, 2026, "2026-10-30", W(), gists=[line], key=(1,), tips=tips)
    assert s.startswith("The Panthers (1st) and the Jets (2nd) both create chances on the penalty kill.")
    assert "power play (9th) could do real damage against the Jets’ penalty kill (24th)" in s
    assert "going the other way" not in s and len(tips["list"]) == s.count("th)") + s.count("st)") + s.count("nd)") + s.count("rd)")


def test_hometown_matches_the_club_city(monkeypatch):
    from pipeline.export import stories
    monkeypatch.setattr(stories, "birth_city", lambda pid: {1: "Winnipeg", 2: "Raleigh", 3: "Montreal"}.get(pid))

    class Places:
        place = staticmethod(lambda t: {"WPG": "Winnipeg", "CAR": "Carolina", "MTL": "Montréal"}[t])
    assert stories.hometown(1, "WPG", Places) and stories.hometown(2, "CAR", Places) and stories.hometown(3, "MTL", Places)
    assert not stories.hometown(1, "CAR", Places)


def _net(monkeypatch, tmp_path, starters):
    """A club's recent starts (oldest first, goalie 1 or 2) for pm._options."""
    import polars as pl
    from pipeline.export import changes, previews
    monkeypatch.setattr(changes, "_team_ids", lambda season: {"FLA": 13})
    monkeypatch.setattr(previews, "_full_names", lambda ids: {1: "Sergei Bobrovsky", 2: "Daniil Tarasov"})
    monkeypatch.setattr(pm, "TABLES", tmp_path)
    days = [f"2026-10-{d:02d}" for d in range(10, 10 + 2 * len(starters), 2)]
    gg = pl.DataFrame({"game_id": list(range(len(starters))), "team_id": [13] * len(starters), "started": [True] * len(starters),
                       "date": days, "goalie_id": starters, "sa": [30] * len(starters), "ga": [3] * len(starters)})
    return pm._options("FLA", 2026, "2026-10-30", gg, {}, W())


def test_clear_starter_back_after_a_backup_start_is_not_a_guess(monkeypatch, tmp_path):
    s = _net(monkeypatch, tmp_path, [1, 1, 1, 1, 1, 1, 1, 2])
    assert "expect him back in net after Tarasov got the last one" in s and pm.GUESS not in s


def test_clear_starter_who_played_last_may_get_a_rest(monkeypatch, tmp_path):
    s = _net(monkeypatch, tmp_path, [2, 1, 1, 1, 1, 1, 1, 1])
    assert "could turn to Tarasov to give him a rest" in s and s.endswith(pm.GUESS)


def test_shared_net_stays_a_guess(monkeypatch, tmp_path):
    s = _net(monkeypatch, tmp_path, [1, 2, 1, 2, 1, 2])
    assert "split the last six starts" in s and s.endswith(pm.GUESS)


def test_a_club_told_as_they_is_never_them_as_a_subject():
    # MIN at BOS, outside notes Nov 11 and 14: "so the Wild hound the puck, but them sit back"
    ln = "The Wild hound the puck, but the Jets sit back, so the Jets’ forecheck could do damage against the Jets, who give up plenty of them."
    out = pm._them(ln, "WPG", W())
    assert "but they sit back" in out and "their forecheck" in out and out.endswith("against them.")


def test_vs_does_not_start_a_new_sentence():
    from pipeline.export import previews
    assert previews._fmt("strength vs. strength. the Jets lead.") == "Strength vs. strength. The Jets lead."


def test_a_low_end_said_as_more_of_something_reads_its_pill_that_way():
    # NYR at MTL, Nov 16: "lean on their stars as much as almost anyone (2nd lowest)"
    tips = {}
    assert pm.rank_tag("depth", {"rank": 31, "pct": 3}, tips, "lean on their stars") == " (2nd most)"
    assert pm.rank_tag("physical", {"rank": 31, "pct": 3}, tips, "rarely throw hits") == " (2nd lowest)"


def test_a_contrast_of_one_habit_stands_alone(monkeypatch):
    """"They also take a lot of low-quality shots (31st), so the Bruins wait for good looks, but they settle for hopeful
    ones" (outside notes Nov 27 and 28): a contrast that names both clubs is never tied to one club's habit."""
    monkeypatch.setattr(pm, "scoring", lambda *a: None)
    monkeypatch.setattr(pm, "stat_words", lambda *a: {})
    fp = {"WPG": dims(quality=(3, 31), depth=(2, 32), physical=(95, 2)), "FLA": dims(quality=(97, 2), inClose=(95, 2))}
    line = ("The Panthers wait for good looks, but the Jets settle for hopeful ones.", {"quality"})  # an edge call: plain trait names
    s = pm.how_they_play("WPG", "FLA", fp, 2026, "2026-10-30", W(), gists=[line], key=(1,))
    assert "so the Panthers wait" not in s and "but they settle" not in s
    assert "the Panthers wait for good looks, but the Jets settle for hopeful ones" in s.replace("The Panthers", "the Panthers")
