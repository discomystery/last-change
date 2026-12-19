"""Saved games are fetched again 6 hours, then 1, 3, 7 and 14 days after puck drop, so the NHL's later edits come in."""
import gzip
import json
from datetime import datetime, timedelta, timezone

from pipeline.ingest import nhl

START = "2026-12-01T00:00:00Z"
T0 = datetime(2026, 12, 1, tzinfo=timezone.utc)
GID = 2026020400


def _setup(tmp_path, monkeypatch, settled=None):
    monkeypatch.setattr(nhl, "RAW", tmp_path)
    p = nhl.raw_path(2026, "pbp", GID)
    p.parent.mkdir(parents=True)
    with gzip.open(p, "wt") as f:
        json.dump({"plays": []}, f)
    if settled is not None:
        (tmp_path / "2026" / "settled.json").write_text(json.dumps(settled))


def _due(hours):
    return nhl.settle_due(2026, GID, START, now=T0 + timedelta(hours=hours))


def test_each_pass_once(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch)
    assert not _due(5)
    assert _due(6)
    nhl._write_settled(2026, {GID: 1})
    assert not _due(20)
    assert _due(25)
    nhl._write_settled(2026, {GID: 2})
    assert not _due(70) and _due(73)
    nhl._write_settled(2026, {GID: 4})
    assert _due(24 * 14)
    nhl._write_settled(2026, {GID: 5})
    assert not _due(24 * 20)


def test_old_list_counts_as_first_pass(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch, settled=[GID])
    assert nhl._settled(2026) == {GID: 1}
    assert not _due(10)
    assert _due(30)


def test_missed_pass_is_skipped_after_grace(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch, settled={str(GID): 2})
    assert _due(72 + 47)          # three-day pass, still within the grace
    assert not _due(72 + 49)      # past it: wait for the seven-day pass
    assert _due(168)


def test_passes_due_counts_every_threshold():
    assert nhl._passes_due(START, T0 + timedelta(hours=5)) == 0
    assert nhl._passes_due(START, T0 + timedelta(days=4)) == 3
    assert nhl._passes_due(START, T0 + timedelta(days=30)) == 5


def test_resettle_still_forces_a_fetch(tmp_path, monkeypatch):
    _setup(tmp_path, monkeypatch, settled={str(GID): 5})
    nhl.resettle(2026, [GID])
    assert _due(24 * 60)
