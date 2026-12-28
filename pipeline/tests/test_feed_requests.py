"""The NHL stats API and records site changed what they accept in December 2026 (see ingest/client.py, records.py)."""
import json
from urllib.parse import parse_qsl

from pipeline.ingest import client, records
from pipeline.quality import official


def test_season_filter_is_in_the_accepted_order():
    assert client.season_exp(2, 20262027) == "gameTypeId=2 and seasonId<=20262027 and seasonId>=20262027"
    assert client.season_exp(2, 20252026, 19171918, franchise=26) == \
        "franchiseId=26 and gameTypeId=2 and seasonId<=20252026 and seasonId>=19171918"


def test_query_string_is_compact_and_complete():
    q = client.stats_query({"cayenneExp": client.season_exp(2, 20262027)}, [{"property": "playerId", "direction": "ASC"}], 100)
    assert " " not in q and "+" not in q
    keys = [k for k, _ in parse_qsl(q)]
    assert keys == ["isAggregate", "isGame", "start", "limit", "sort", "cayenneExp"]
    assert dict(parse_qsl(q))["sort"] == '[{"property":"playerId","direction":"ASC"}]'


def test_records_lists_are_paged(monkeypatch):
    data = [{"id": i} for i in range(2500)]

    class Res:
        def __init__(self, body): self.body = body
        def json(self): return self.body

    def fake(url):
        q = dict(parse_qsl(url.split("?", 1)[1]))
        start, limit = int(q["start"]), int(q["limit"])
        return Res({"data": data[start:start + min(limit, 1000)], "total": len(data)})

    monkeypatch.setattr(records, "get", fake)
    assert [r["id"] for r in records._query_all("franchise-season-results", cayenneExp="gameTypeId=2")] == list(range(2500))


def test_stale_reports_are_flagged(tmp_path, monkeypatch):
    monkeypatch.setattr(official, "RAW", tmp_path)
    abbr = {1: "CAR", 2: "WPG", 3: "EDM"}
    ours = {"CAR": {"gp": 40}, "WPG": {"gp": 39}, "EDM": {"gp": 40}}
    fresh = {1: {"gamesPlayed": 40}, 2: {"gamesPlayed": 38}, 3: {"gamesPlayed": 40}}
    assert official.stale_feeds(official.CURRENT_SEASON, fresh, abbr, ours) == []
    stale = {1: {"gamesPlayed": 36}, 2: {"gamesPlayed": 36}, 3: {"gamesPlayed": 40}}
    assert "stopped updating" in official.stale_feeds(official.CURRENT_SEASON, stale, abbr, ours)[0]["what"]
    (tmp_path / "records").mkdir()
    (tmp_path / "records" / "franchises.json").write_text(json.dumps({"seasons": {"20002001": {}}}))
    assert "franchise map" in official.stale_feeds(official.CURRENT_SEASON, fresh, abbr, ours)[0]["what"]
