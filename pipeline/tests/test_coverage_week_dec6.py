"""Wording fixes from the week of Dec 6-12 (weekly blurb tuning)."""
from pipeline.export import grammar, stories, timeline


def test_accented_second_subject_keeps_the_name():
    text = ("Tristan Jarry made 30 saves, and Artūrs Šilovs stopped 20 of 22. "
            "Tristan Jarry has won seven straight starts.")
    assert "He has won" not in stories.one_subject(text)


def test_with_clause_counts_as_a_second_subject():
    text = "Jordan Kyrou scored twice, with Jason Robertson assisting on both. Jordan Kyrou left in the third."
    assert "He left" not in stories.one_subject(text)


def test_single_subject_still_becomes_he():
    text = "Sean Walker scored twice. Walker opened the scoring early."
    assert stories.one_subject(text).endswith("He opened the scoring early.")


def test_comeback_article_follows_the_nickname():
    assert grammar.article("Oilers comeback") == "an Oilers comeback"
    assert grammar.article("Jets comeback") == "a Jets comeback"


def test_injury_news_after_the_game_for_next_day_reports():
    assert timeline.injury_news({"status": "day", "days": 1, "injury": "upper body", "timeline": "day to day"}).startswith(
        " After the game, he")
    assert timeline.injury_news({"status": "ir", "days": 2, "injury": "lower body", "timeline": None}).startswith(
        " Two days later, he")
