import numpy as np
import polars as pl

from pipeline.metrics import faceoffs


def _synthetic(n=40000, seed=1):
    rng = np.random.default_rng(seed)
    skill = {1: 0.4, 2: 0.0, 3: 0.0, 4: -0.4, 5: 0.0, 6: 0.0}
    hp, ap = rng.choice(list(skill), n), rng.choice(list(skill), n)
    keep = hp != ap
    hp, ap = hp[keep], ap[keep]
    pp = rng.random(len(hp)) < 0.1
    pk = ~pp & (rng.random(len(hp)) < 0.1)
    side = rng.choice([-1.0, 0.0, 0.0, 1.0], len(hp))
    z = 0.02 + np.array([skill[p] for p in hp]) - np.array([skill[p] for p in ap]) + 0.2 * pp - 0.2 * pk + 0.3 * side
    y = rng.random(len(hp)) < 1 / (1 + np.exp(-z))
    return pl.DataFrame({"hp": hp, "ap": ap, "y": y, "hz": ["N"] * len(hp), "pp": pp, "pk": pk, "side": side})


def test_planted_skills_and_manpower_recovered():
    skill, ctx, _ = faceoffs.fit(_synthetic())
    assert skill[1] > skill[2] + 0.25 and skill[4] < skill[2] - 0.25
    assert ctx[0] > 0.1 and ctx[1] < -0.1  # the power-play side wins more draws, the shorthanded side fewer
    assert 0.2 < ctx[4] < 0.4  # the player on his strong side wins more


def test_strong_side_from_stick_hand(tmp_path, monkeypatch):
    """A lefty on his left dot is on his strong side; the man facing him is on that dot's right side."""
    d = tmp_path / "2026"
    d.mkdir()
    pl.DataFrame({"game_id": [1], "game_type": [2]}).write_parquet(d / "games.parquet")
    # Winner (home, a lefty) on his left dot in his own end; the visitor shoots left too, so he is on his weak side.
    pl.DataFrame({"game_id": [1, 1], "type": ["faceoff", "faceoff"], "is_home": [True, False], "p1": [10, 20], "p2": [20, 10],
                  "zone": ["D", "N"], "situation_code": ["1551", "1551"], "x_norm": [-69, 0], "y_norm": [22, 0]}).write_parquet(d / "events.parquet")
    monkeypatch.setattr(faceoffs, "TABLES", tmp_path)
    f = faceoffs._draws(2026, hand={10: "L", 20: "L"})
    assert f["hdot"].to_list() == ["L", "C"]
    assert f["hs"].to_list() == [1, 0] and f["as_"].to_list() == [-1, 0] and f["side"].to_list() == [1.0, 0.0]
