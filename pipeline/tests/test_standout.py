"""Post-game "What stood out": the live page's notes told after the fact, kept once, and earlier notes shown only when
the end of the game no longer told them."""
import gzip
import json

from pipeline.export import standout
from pipeline.live import flags

TEAMS = ({"abbr": "TBL", "nick": "Lightning", "place": "Tampa Bay"}, {"abbr": "NSH", "nick": "Predators", "place": "Nashville"})


def notes():
    return {"pace": [], "teams": [],
            "faceoffs": [{"id": 1, "n": 14, "won": 3, "xw": 7.4, "lo": 0.01, "hi": 0.99}],
            "shooters": [{"id": 2, "h": 0, "sog": 0, "x": 2.8, "lo": 0.05, "hi": 1}],
            "goalies": [{"id": 3, "h": 1, "sa": 29, "ga": 4, "xga": 2.3, "gsax": -1.7}],
            "lines": {"thru": 3600, "periods": 3, "final": True, "teams": [
                {"h": 0, "groups": [], "apart": [{"label": "L1", "ids": [4, 5, 6], "sec": 5}]}]}}


def test_live_wording_and_after_the_fact_wording():
    names = {1: "Al One", 2: "Bo Two", 3: "Cy Three"}
    short = {4: "Kucherov", 5: "Point", 6: "Cirelli"}
    now = {i["key"]: i["text"] for i in flags.items(notes(), 3000, names, short, TEAMS)}
    then = {i["key"]: i["text"] for i in flags.items(notes(), 3600, names, short, TEAMS, past=True)}
    assert now.keys() == then.keys() == {"fo:1", "sh:2", "gk:3", "apart:0:L1"}
    assert now["fo:1"].startswith("Al One has won 3 of 14") and then["fo:1"].startswith("Al One won 3 of 14")
    assert "usually have won about 7.4" in then["fo:1"]
    assert then["sh:2"] == "Bo Two didn’t get a shot on goal. With the ice time he had, he’d usually have had about 2.8."
    assert then["gk:3"].endswith("with the chances he faced.") and "has stopped" in now["gk:3"]
    # a nickname not ending in s takes ’s
    assert then["apart:0:L1"].startswith("The Lightning’s usual first line (Kucherov, Point and Cirelli) all played")


def test_page_keeps_earlier_notes_only_at_their_latest_point():
    it = lambda key, text: {"tag": "T", "key": key, "text": text, "score": 80}
    snap = {"game_id": 7, "final": {"items": [it("gk:3", "end")], "pace": [{"k": "goals"}, {"k": "sog"}]},
            "breaks": [{"label": "After the first period", "items": [it("gk:3", "1st gk"), it("fo:1", "1st fo"), it("sh:2", "1st sh")]},
                       {"label": "After the second period", "items": [it("fo:1", "2nd fo")]}]}
    page = standout.page(snap)
    assert [i["text"] for i in page["items"]] == ["end"]
    assert page["breaks"] == [{"label": "After the first period", "items": [{"tag": "T", "text": "1st sh"}]},
                              {"label": "After the second period", "items": [{"tag": "T", "text": "2nd fo"}]}]
    assert page["pace"] == [{"k": "sog"}]


def test_frozen_snapshots_are_never_rebuilt(tmp_path, monkeypatch):
    monkeypatch.setattr(standout, "KEEP", tmp_path / "keep")
    monkeypatch.setattr(standout, "OUT", tmp_path / "out")
    monkeypatch.setattr(standout, "freeze", lambda season: [])
    p = standout._path(2026, 7)
    p.parent.mkdir(parents=True)
    p.write_bytes(gzip.compress(json.dumps({"game_id": 7, "final": {"items": [{"tag": "T", "key": "k", "text": "kept"}], "pace": []},
                                            "breaks": []}).encode()))
    assert standout.run(2026) == {"frozen": 0, "games": 1}
    assert json.loads((tmp_path / "out" / "7.json").read_text())["items"][0]["text"] == "kept"


def test_no_snapshot_with_a_reference_that_knows_the_game(monkeypatch):
    from pipeline.live import reference
    monkeypatch.setattr(reference, "load", lambda: {"season": 2026})  # no `thru`: can't tell, so nothing is frozen
    assert standout.freeze(2026) == []
