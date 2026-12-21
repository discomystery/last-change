"""The home page's game rows (Sora, 2026-10-18: league leaders broke when every result row failed)."""
import re
from pathlib import Path

from pipeline.export import home, stories


def test_story_helpers_exist():
    # home.py borrows private helpers from stories.py; a rename there emptied every result row once (#202).
    used = set(re.findall(r"\bstories\.(\w+)", Path(home.__file__).read_text()))
    assert used and not [n for n in used if not hasattr(stories, n)]


def test_blown_lead():
    g = lambda hs, as_: {"hs": hs, "as": as_}
    goals = [g(1, 0), g(2, 0), g(2, 1), g(2, 2), g(3, 2)]
    assert home._blown(goals, True) == "2-0"
    assert home._blown(goals[:3] + [g(3, 1)], True) is None


def test_rematch_names_late_rounds():
    from pipeline.export.home import _rematch, NOTE_MAX
    w, chip, note = _rematch({"round": "Stanley Cup Final"}, 12)
    assert (w, chip) == (16, "Stanley Cup Final rematch") and len(note[0]) <= NOTE_MAX
    assert _rematch({"round": "conference final"}, 8)[1:] == ("Conference final rematch", "Conference final rematch")
    assert _rematch({"round": "first round"}, 8) == (8, "Playoff rematch", "Playoff rematch")


def test_form_from_preview():
    # the game-to-watch card shows both clubs' last ten from the preview's `lately` (KJ, 2026-12-21)
    g = {"date": "2026-12-20", "opp": "NYR", "home": True, "gf": 3, "ga": 2, "end": "OT", "res": "W"}
    pv = {"lately": {"CAR": {"n": 1, "games": [g], "record": {"w": 1, "l": 0, "otl": 0}}, "VGK": {"n": 0, "games": [], "record": {}}}}
    assert home._form(pv) == {"CAR": {"res": [["W", "NYR", True, 3, 2, "OT"]], "rec": "1-0-0"}}
    assert home._form({}) is None
