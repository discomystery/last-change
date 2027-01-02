"""Post-game "Who guarded whom" (KJ, 2027-01-02): how the home team spent its defense with the last change, from
metrics/guarding.py. One build-only file per finished regular-season game, `guard/{game_id}.json`, drawn by
`components/GuardCard.astro` in Game flow after Line by line. Home games only by design (the home coach picks the
matchups); every game has a home team, so every game gets a card about that team's choices.

Each file: the visitors' three best-rated skaters with 5:00+ at 5-on-5, the attention the home team's defense paid each
(100 = plain rotation) and the two home skaters out against each most; the home team's spend by the visitors' threat
on the ice (top, middle and bottom third of the time); the home team's habit at home (average attention paid to the
visitors' top threat over its earlier home games this season); and a rule-based takeaway.
"""
import json
from collections import defaultdict

import polars as pl

from pipeline.config import CURRENT_SEASON, REGULAR, SITE_DATA, TABLES
from pipeline.export import pending
from pipeline.export.matchups import short_names
from pipeline.metrics import guarding as G

OUT = SITE_DATA / "guard"


def _words() -> dict[str, dict]:
    p = SITE_DATA / "teams.json"
    teams = json.loads(p.read_text()) if p.exists() else []
    return {t["abbr"]: t for t in teams}


def nick_of(words: dict, abbr: str) -> str:
    n = (words.get(abbr) or {}).get("nick")
    return f"the {n}" if n else abbr


def habits(season: int, cards: dict[int, dict], games: pl.DataFrame) -> dict[int, tuple[float, int]]:
    """{game id: (the home club's average top-threat attention over its earlier home games, how many)}."""
    seen = defaultdict(list)
    out = {}
    for g in games.sort("date", "game_id").iter_rows(named=True):
        past = seen[g["home_id"]]
        if past:
            out[g["game_id"]] = (round(sum(past) / len(past), 1), len(past))
        v = G.top_att(cards.get(g["game_id"]))
        if v is not None:
            seen[g["home_id"]].append(v)
    return out


def cards(season: int) -> tuple[pl.DataFrame, pl.DataFrame, dict[int, dict]]:
    """(finished regular-season games, players table, {game id: card}), each card rated as of that game's morning."""
    d = TABLES / str(season)
    games = pl.read_parquet(d / "games.parquet").filter((pl.col("game_type") == REGULAR) & pl.col("state").is_in(["OFF", "FINAL"]))
    st = pl.read_parquet(d / "stints.parquet", columns=["game_id", "duration", "home_skaters", "away_skaters", "home_goalie", "away_goalie"])
    by_game = {k[0]: v.to_dicts() for k, v in st.filter(pl.col("game_id").is_in(games["game_id"].to_list())).group_by(["game_id"])}
    players = pl.read_parquet(d / "players.parquet")
    pos_of = defaultdict(dict)
    for gid_, pid, ps in players.select("game_id", "player_id", "pos").iter_rows():
        pos_of[gid_][pid] = ps
    out = {}
    for date in sorted(set(games["date"].to_list())):
        pts, off = G.currency(season, date)
        for g in games.filter(pl.col("date") == date).iter_rows(named=True):
            gid = g["game_id"]
            c = G.card(by_game.get(gid, []), pts, off, pos_of.get(gid, {}))
            if c:
                out[gid] = c
    return games, players, out


def club_habits(season: int) -> dict[str, list]:
    """Each club's home habit through its latest home game: [average top-threat attention, home games] (live page)."""
    if not (TABLES / str(season) / "stints.parquet").exists():
        return {}
    games, _, cs = cards(season)
    seen = defaultdict(list)
    for g in games.sort("date", "game_id").iter_rows(named=True):
        v = G.top_att(cs.get(g["game_id"]))
        if v is not None:
            seen[g["home"]].append(v)
    return {a: [round(sum(v) / len(v), 1), len(v)] for a, v in seen.items()}


def run(season: int = CURRENT_SEASON) -> dict:
    if not (TABLES / str(season) / "stints.parquet").exists():
        return {"games": 0}
    games, players, made = cards(season)
    waiting = pending.games(season)
    words = _words()
    habit = habits(season, made, games)
    OUT.mkdir(parents=True, exist_ok=True)
    for old in OUT.glob("*.json"):
        old.unlink()
    n = 0
    for g in games.iter_rows(named=True):
        gid = g["game_id"]
        c = made.get(gid)
        if not c or gid in waiting:
            continue
        short = short_names(list(players.filter(pl.col("game_id") == gid).iter_rows(named=True)))
        ids = {t["id"] for t in c["threats"]} | {x["id"] for t in c["threats"] for x in t["guards"]}
        out = {"game_id": gid, "away": g["away"], "home": g["home"], **c,
               "names": {str(p): short.get(p, str(p)) for p in ids},
               "habit": list(habit[gid]) if gid in habit else None,
               "takeaway": G.takeaway(c, short, nick_of(words, g["home"]), nick_of(words, g["away"]), habit.get(gid))}
        (OUT / f"{gid}.json").write_text(json.dumps(out, separators=(",", ":"), ensure_ascii=False))
        n += 1
    return {"games": n}


if __name__ == "__main__":
    import sys
    print(run(int(sys.argv[1]) if len(sys.argv) > 1 else CURRENT_SEASON))
