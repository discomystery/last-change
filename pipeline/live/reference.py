"""What the live feed compares a game in progress with (KJ, 2026-12-28, thread "Build richer live game pages": flags
for what is out of the ordinary while a game is on). Built by each full update into data/models/live_ref.json, which
the live site's workflow downloads beside the live chance model, so the live loop needs no tables.

- `minutes`: every regular-season game of this season and last, as running totals at the end of each minute of
  regulation (both teams together: shots on goal, shot attempts, expected goals, goals, hits, penalties; and the gap
  in shots on goal), kept as 21 quantiles a minute, so a game's figure at 27:40 can be placed among all games at 27:40.
- `score`: shots on goal and expected goals a team makes per 60 when trailing or leading by 1, 2, 3+, against its
  rate overall (trailing teams shoot more), from team_game.
- `teams`: each club's shots on goal and expected goals for and against per 60 this season, pulled toward the league
  with ten games' worth of ice time.
- `players`: each skater's shots on goal per 60 (this season, plus last season at half weight, pulled toward his
  position with an hour of ice time) and ice time a game; his faceoff rating.
- `faceoffs`: the faceoff model's context weights, home ice and average taker (metrics/faceoffs.py), and stick hands.
- `lines`: each club's usual lines and pairs (units.usual, numbered as team and preview pages number them), every trio
  and pair it has used this season (games together, 5-on-5 time, offensive- and defensive-zone faceoffs on the ice).
- `guard`: each skater's defensive points a minute and offensive threat (metrics/guarding.py) and each club's home
  habit, for the live "Who guarded whom" card.
"""
import json
from collections import defaultdict

import numpy as np
import polars as pl

from pipeline.config import CURRENT_SEASON, DATA, REGULAR, TABLES

PATH = DATA / "models" / "live_ref.json"
QS = list(range(0, 101, 5))
UNBLOCKED = {"shot-on-goal", "missed-shot", "goal"}
TEAM_K = 10 * 3600  # ten games of ice time
PLAYER_K = 3600  # an hour of ice time
UNIT_MIN_SEC = 60  # a trio or pair counts as having played together in a game after a minute at 5-on-5


def _games(season: int) -> pl.DataFrame:
    p = TABLES / str(season) / "games.parquet"
    if not p.exists():
        return pl.DataFrame()
    return pl.read_parquet(p).filter((pl.col("game_type") == REGULAR) & pl.col("state").is_in(["OFF", "FINAL"]))


def minutes(seasons: list[int]) -> dict:
    """Quantiles of each running total at the end of each minute of regulation, over every game of those seasons."""
    rows = []
    for s in seasons:
        g = _games(s)
        if g.is_empty():
            continue
        ev = pl.read_parquet(TABLES / str(s) / "events.parquet",
                             columns=["game_id", "event_id", "period", "sec", "type", "is_home", "reason"]).join(g.select("game_id"), on="game_id")
        ev = ev.filter(pl.col("period") <= 3)
        xg = pl.read_parquet(TABLES / str(s) / "shots_xg_own.parquet", columns=["game_id", "event_id", "xg"])
        ev = ev.join(xg, on=["game_id", "event_id"], how="left")
        rows.append(ev.select(
            "game_id", minute=(pl.col("sec") // 60).cast(pl.Int32),
            sog=pl.col("type").is_in(["shot-on-goal", "goal"]).cast(pl.Int32),
            sog_h=(pl.col("type").is_in(["shot-on-goal", "goal"]) & pl.col("is_home").fill_null(False)).cast(pl.Int32),
            att=(pl.col("type").is_in(list(UNBLOCKED)) | ((pl.col("type") == "blocked-shot") & (pl.col("reason").fill_null("") != "teammate-blocked"))).cast(pl.Int32),
            xg=pl.when(pl.col("type").is_in(list(UNBLOCKED))).then(pl.col("xg").fill_null(0.0)).otherwise(0.0),
            goals=(pl.col("type") == "goal").cast(pl.Int32),
            hits=(pl.col("type") == "hit").cast(pl.Int32),
            pens=(pl.col("type") == "penalty").cast(pl.Int32)))
    if not rows:
        return {}
    ev = pl.concat(rows)
    per = ev.group_by("game_id", "minute").agg(pl.exclude("game_id", "minute").sum())
    ids = ev["game_id"].unique().sort()
    grid = pl.DataFrame({"game_id": ids}).join(pl.DataFrame({"minute": pl.Series(range(60), dtype=pl.Int32)}), how="cross")
    per = grid.join(per, on=["game_id", "minute"], how="left").fill_null(0).sort("game_id", "minute")
    cum = per.with_columns(pl.exclude("game_id", "minute").cum_sum().over("game_id"))
    cum = cum.with_columns(gap=(2 * pl.col("sog_h") - pl.col("sog")).abs())
    out = {"games": int(ids.len()), "q": QS}
    for stat in ("sog", "att", "xg", "goals", "hits", "pens", "gap"):
        table = []
        for m in range(60):
            v = cum.filter(pl.col("minute") == m)[stat].to_numpy()
            table.append([round(float(x), 2) for x in np.percentile(v, QS)])
        out[stat] = table
    return out


def score_effects(season: int) -> dict:
    """Per 60 when trailing/leading by 1, 2, 3+ (from the team's side), against its rate over all game states."""
    frames = [pl.read_parquet(TABLES / str(s) / "team_game.parquet") for s in (season - 1, season) if (TABLES / str(s) / "team_game.parquet").exists()]
    t = pl.concat(frames).filter(~pl.col("strength").is_in(["EN", "EA", "PS"]))
    allr = t.select(sf=pl.col("sf").sum() / pl.col("sec").sum(), xg=pl.col("xgf").sum() / pl.col("sec").sum()).row(0)
    by = t.group_by("score_state").agg(sf=pl.col("sf").sum() / pl.col("sec").sum(), xg=pl.col("xgf").sum() / pl.col("sec").sum())
    return {str(r["score_state"]): [round(r["sf"] / allr[0], 3), round(r["xg"] / allr[1], 3)] for r in by.iter_rows(named=True)}


def teams(season: int) -> dict:
    t = pl.read_parquet(TABLES / str(season) / "team_game.parquet").filter(pl.col("strength") != "PS")
    g = _games(season)
    abbr = {**dict(zip(g["home_id"], g["home"])), **dict(zip(g["away_id"], g["away"]))}
    per = t.group_by("team_id").agg(pl.col("sec", "sf", "sa", "xgf", "xga").sum(), gp=pl.col("game_id").n_unique())
    lg = per.select((pl.col("sf").sum() / pl.col("sec").sum() * 3600).alias("sf"), (pl.col("xgf").sum() / pl.col("sec").sum() * 3600).alias("xg")).row(0)
    out = {"league": {"sf60": round(lg[0], 2), "xg60": round(lg[1], 3)}}
    from pipeline.config import SITE_DATA
    tj = SITE_DATA / "teams.json"
    words = {t["abbr"]: t for t in json.loads(tj.read_text())} if tj.exists() else {}
    for r in per.iter_rows(named=True):
        sh = lambda v, m: round((v + m / 3600 * TEAM_K) / (r["sec"] + TEAM_K) * 3600, 3)
        out[abbr.get(r["team_id"], str(r["team_id"]))] = {"id": r["team_id"], "gp": r["gp"], "sf60": sh(r["sf"], lg[0]), "sa60": sh(r["sa"], lg[0]),
                                                          "xgf60": sh(r["xgf"], lg[1]), "xga60": sh(r["xga"], lg[1]),
                                                          "place": words.get(abbr.get(r["team_id"]), {}).get("place"),
                                                          "nick": words.get(abbr.get(r["team_id"]), {}).get("nick")}
    return out


def players(season: int, skill: dict[int, float]) -> dict:
    """{player id: [shots on goal per 60, ice time a game in seconds, games, position F/D, faceoff rating or None]}."""
    def load(s):
        p = TABLES / str(s) / "player_game.parquet"
        if not p.exists():
            return None
        return pl.read_parquet(p).filter(pl.col("pos") != "G").group_by("player_id").agg(
            pl.col("sec", "sog").sum(), gp=pl.col("game_id").n_unique(), pos=pl.col("pos").last())
    now, last = load(season), load(season - 1)
    if now is None:
        return {}
    pos_rate = {}
    for f in (True, False):
        sub = now.filter((pl.col("pos") == "D") != f)
        pos_rate[f] = float(sub["sog"].sum() / max(1, sub["sec"].sum()))
    prev = {r["player_id"]: r for r in last.iter_rows(named=True)} if last is not None else {}
    out = {}
    for r in now.iter_rows(named=True):
        f = r["pos"] != "D"
        p = prev.get(r["player_id"], {"sec": 0, "sog": 0})
        rate = (r["sog"] + 0.5 * p["sog"] + pos_rate[f] * PLAYER_K) / (r["sec"] + 0.5 * p["sec"] + PLAYER_K) * 3600
        fo = skill.get(r["player_id"])
        out[str(r["player_id"])] = [round(rate, 2), round(r["sec"] / r["gp"]), r["gp"], "F" if f else "D", None if fo is None else round(fo, 3)]
    return out


def faceoffs(season: int) -> tuple[dict, dict[int, float]]:
    from pipeline.metrics import faceoffs as FO
    both = pl.concat([x for x in (FO._draws(season - 1), FO._draws(season)) if not x.is_empty()])
    skill, ctx_w, b = FO.fit(both)
    takers = pl.concat([both["hp"], both["ap"]])
    mu = float(np.mean([skill[p] for p in takers]))
    hands = FO.hands(season)
    ids = set()
    p = TABLES / str(season) / "players.parquet"
    if p.exists():
        ids = set(pl.read_parquet(p, columns=["player_id"])["player_id"].to_list())
    count = takers.value_counts()
    draws = {str(k): int(v) for k, v in zip(count[count.columns[0]], count["count"]) if k in ids}
    return ({"ctx": [round(float(w), 4) for w in ctx_w], "b": round(b, 4), "mu": round(mu, 4),
             "hand": {str(k): v for k, v in hands.items() if k in ids}, "draws": draws}, skill)


def lines(season: int) -> dict:
    """Per club abbreviation: usual numbered lines and pairs, and every trio and pair it has used this season."""
    from pipeline.metrics import units
    g = _games(season)
    abbr = {**dict(zip(g["home_id"], g["home"])), **dict(zip(g["away_id"], g["away"]))}
    gu = pl.read_parquet(TABLES / str(season) / "game_units.parquet")
    used = gu.filter(pl.col("sec") >= UNIT_MIN_SEC).group_by("team_id", "kind", "unit").agg(
        gp=pl.col("game_id").n_unique(), sec=pl.col("sec").sum(), oz=pl.col("oz_fo").sum(), dz=pl.col("dz_fo").sum(),
        xgf=pl.col("xgf").sum(), xga=pl.col("xga").sum(), gf=pl.col("gf").sum(), ga=pl.col("ga").sum())
    games = gu.group_by("team_id").agg(gp=pl.col("game_id").n_unique())
    gp = dict(zip(games["team_id"], games["gp"]))
    # Each player's own share of offensive-zone faceoffs (of O and D ones) with him on, over his trios or pairs this season.
    by_player: dict[int, list[float]] = defaultdict(lambda: [0.0, 0.0])
    for r in gu.iter_rows(named=True):
        for pid in r["unit"].split("-"):
            by_player[int(pid)][0] += r["oz_fo"]
            by_player[int(pid)][1] += r["dz_fo"]
    usual = units.usual(season)
    roster = {}
    rp = TABLES / str(season) / "rosters.parquet"
    if rp.exists():
        r = pl.read_parquet(rp, columns=["date", "team", "player_id", "first", "last", "pos", "number"])
        r = r.filter(pl.col("date") == pl.col("date").max().over("team"))
        for row in r.iter_rows(named=True):
            roster.setdefault(row["team"], {})[str(row["player_id"])] = [row["number"], row["first"], row["last"], row["pos"]]
    out: dict = {"players_oz": {str(k): [int(v[0]), int(v[1])] for k, v in by_player.items() if v[0] + v[1] >= 10}}
    for tid, entry in usual.items():
        a = abbr.get(tid)
        if not a:
            continue
        mine = used.filter(pl.col("team_id") == tid)
        out[a] = {"gp": gp.get(tid, 0), "window": entry["games"],
                  "usual": [{"label": u["label"], "unit": u["unit"], "sec_pg": round(u["sec_pg"] or 0), "gp": u["gp"]} for u in entry["units"]],
                  "units": {r["unit"]: [r["gp"], round(r["sec"]), int(r["oz"]), int(r["dz"]), round(r["xgf"], 2), round(r["xga"], 2), int(r["gf"]), int(r["ga"])]
                            for r in mine.iter_rows(named=True)},
                  "roster": roster.get(a, {})}
    return out


def write_lineups(season: int = CURRENT_SEASON, ref: dict | None = None) -> dict:
    """site/public/data/lineups/{club}.json for the live page's lineup sheet, its "Who's out there?" tool and its faceoff
    calculator: the club's usual lines and pairs with their line scores (lines.json), sweater numbers, every trio and pair
    it has used this season (games, 5-on-5 seconds, offensive- and defensive-zone faceoffs on the ice, expected goals and
    goals for and against), and each player's faceoff rating and stick hand with the model's context weights."""
    from pipeline.config import SITE_DATA
    data = (ref or {}).get("lines") or lines(season)
    fo, skill = ((ref or {}).get("faceoffs"), None) if ref else faceoffs(season)
    if skill is None:
        skill = {int(k): v[4] for k, v in ref["players"].items() if v[4] is not None}
    lj = SITE_DATA / "lines.json"
    listed = json.loads(lj.read_text()).get("teams", {}) if lj.exists() else {}
    out = SITE_DATA / "lineups"
    out.mkdir(parents=True, exist_ok=True)
    n = 0
    for a, v in data.items():
        if a == "players_oz":
            continue
        ids = {p for u in v["units"] for p in u.split("-")} | set(v["roster"])
        score = {u["label"]: u for u in (listed.get(a) or {}).get("units", [])}
        usual = []
        for u in v["usual"]:
            got = score.get(u["label"]) or {}
            same = sorted(map(int, u["unit"].split("-"))) == sorted(got.get("ids") or [])
            usual.append({**u, **({"share": got.get("share"), "xgf60": got.get("xgf60"), "xga60": got.get("xga60"), "share_pct": (got.get("pct") or {}).get("share"),
                                   "score": (got.get("faced") or {}).get("score")} if same else {})})
        fo_players = {p: [round(skill[int(p)], 3) if int(p) in skill else None, fo["hand"].get(p), fo["draws"].get(p, 0)] for p in ids}
        body = {**v, "usual": usual, "players_oz": {p: data["players_oz"][p] for p in ids if p in data["players_oz"]},
                "fo": {"ctx": fo["ctx"], "b": fo["b"], "mu": fo["mu"], "players": fo_players}}
        (out / f"{a}.json").write_text(json.dumps(body, separators=(",", ":"), ensure_ascii=False))
        n += 1
    return {"clubs": n}


def guard(season: int) -> dict:
    """Who guarded whom on the live page (KJ, 2027-01-02): each skater's defensive points a minute and offensive threat
    as of today (metrics/guarding.py), and each club's home habit (average attention paid to the visitors' top threat)."""
    from pipeline.export import guarding as EG
    from pipeline.metrics import guarding as G
    pts, off = G.currency(season, None)
    return {"pts": {str(p): round(v, 2) for p, v in pts.items()}, "off": {str(p): round(v, 3) for p, v in off.items() if abs(v) >= 0.001},
            "habit": EG.club_habits(season)}


def build(season: int = CURRENT_SEASON) -> dict:
    fo, skill = faceoffs(season)
    g = _games(season)
    # The last game day these numbers count: the post-game "What stood out" is only worked out for later games
    # (export/standout.py), so it never uses numbers that already know the game.
    thru = g["date"].max() if g.height else None
    return {"season": season, "thru": thru, "minutes": minutes([season - 1, season]), "score": score_effects(season), "teams": teams(season),
            "players": players(season, skill), "faceoffs": fo, "lines": lines(season), "guard": guard(season)}


def save(season: int = CURRENT_SEASON) -> dict:
    ref = build(season)
    write_lineups(season, ref)
    PATH.parent.mkdir(parents=True, exist_ok=True)
    PATH.write_text(json.dumps(ref, separators=(",", ":")))
    return {"bytes": PATH.stat().st_size, "games": ref["minutes"].get("games"), "players": len(ref["players"])}


def load() -> dict | None:
    return json.loads(PATH.read_text()) if PATH.exists() else None


if __name__ == "__main__":
    print(save())
