"""Faceoffs, one finished game: who took the draws and how many each won against what an average faceoff player would
have won in the same draws, for the post-game page.

KJ, 2026-12-28 (thread "Research faceoff win expectations by location"): show faceoff scores at the end of a game.
One small file per finished regular-season game, `faceoffs/{game_id}.json` (build-only), drawn by
`components/FaceoffCard.astro` as a card inside Game flow. Per team: draws won of the game's total, then every player
who took one: won, taken, expected (the sum of `faceoffs.draws` xw: the chance an average faceoff player wins each draw,
given the dot, which side of it he was on, who he faced, home ice and the manpower), and his strong-side, weak-side and
centre-ice record. Shootouts are not faceoffs. Faceoffs come from the play-by-play alone, so a game whose shift chart
is still coming in gets its file too.
"""
import json

import polars as pl

from pipeline.config import CURRENT_SEASON, REGULAR, SITE_DATA, TABLES
from pipeline.export.matchups import short_names
from pipeline.metrics import faceoffs

OUT = SITE_DATA / "faceoffs"
TOLD = 1.5        # a player is named in the takeaway at 1.5 draws or more above or below an average faceoff player
TOLD_DRAWS = 8    # and only with 8 or more draws


def _words(n: float) -> str:
    k = round(abs(n))
    return {1: "one", 2: "two", 3: "three", 4: "four", 5: "five", 6: "six"}.get(k, str(k))


def takeaway(rows: list[dict], team_of: dict[int, str], place: dict[str, str]) -> str | None:
    """One or two plain sentences: the takers furthest above and below an average faceoff player in their draws."""
    big = [r for r in rows if r["n"] >= TOLD_DRAWS]
    up = max(big, key=lambda r: r["won"] - r["xw"], default=None)
    down = min(big, key=lambda r: r["won"] - r["xw"], default=None)
    out = []
    if up and up["won"] - up["xw"] >= TOLD:
        d = up["won"] - up["xw"]
        out.append(f"{up['full']} won {up['won']} of {up['n']}, about {_words(d)} more than an average faceoff player would have in his draws.")
    if down and down is not up and down["won"] - down["xw"] <= -TOLD:
        d = down["xw"] - down["won"]
        other = out and team_of[down["id"]] != team_of[up["id"]]
        who = f"{place.get(team_of[down['id']], team_of[down['id']])}’s {down['full']}" if other else down["full"]
        out.append(f"{who} won {down['won']} of {down['n']}, about {_words(d)} fewer than an average faceoff player would have.")
    return " ".join(out) or None


def game(gid: int, g: dict, d: pl.DataFrame, players: pl.DataFrame, place: dict[str, str]) -> dict | None:
    rows = d.filter(pl.col("game_id") == gid)
    if rows.is_empty():
        return None
    roster = players.filter(pl.col("game_id") == gid)
    team_of = {r["player_id"]: (g["home"] if r["is_home"] else g["away"]) for r in roster.iter_rows(named=True)}
    full = {r["player_id"]: f'{r["first"]} {r["last"]}' for r in roster.iter_rows(named=True)}
    short = short_names(list(roster.iter_rows(named=True)))
    per = rows.group_by("player_id").agg(
        n=pl.len(), won=pl.col("won").sum(), xw=pl.col("xw").sum(),
        sn=(pl.col("side") == "S").sum(), sw=((pl.col("side") == "S") & pl.col("won")).sum(),
        wn=(pl.col("side") == "W").sum(), ww=((pl.col("side") == "W") & pl.col("won")).sum(),
        cn=(pl.col("side") == "C").sum(), cw=((pl.col("side") == "C") & pl.col("won")).sum())
    items = []
    for r in per.sort(["n", "won"], descending=True).iter_rows(named=True):
        pid = r["player_id"]
        if pid not in team_of:
            continue
        items.append({"id": pid, "name": short.get(pid, full.get(pid, "")), "full": full.get(pid, ""), "n": r["n"], "won": r["won"],
                      "xw": round(r["xw"], 2), "s": [r["sw"], r["sn"]], "w": [r["ww"], r["wn"]], "c": [r["cw"], r["cn"]]})
    sides = {}
    for abbr in (g["away"], g["home"]):
        mine = [i for i in items if team_of[i["id"]] == abbr]
        sides[abbr] = {"won": sum(i["won"] for i in mine), "rows": mine}
    total = sum(s["won"] for s in sides.values())
    return {"game_id": gid, "away": g["away"], "home": g["home"], "total": total, "sides": sides,
            "takeaway": takeaway(items, team_of, place)}


def run(season: int = CURRENT_SEASON) -> dict:
    d0 = TABLES / str(season)
    if not (d0 / "events.parquet").exists():
        return {"games": 0}
    games = pl.read_parquet(d0 / "games.parquet").filter((pl.col("game_type") == REGULAR) & pl.col("state").is_in(["OFF", "FINAL"]))
    d = faceoffs.draws(season)
    players = pl.read_parquet(d0 / "players.parquet")
    teams = json.loads((SITE_DATA / "teams.json").read_text()) if (SITE_DATA / "teams.json").exists() else []
    from pipeline.export import wording
    place = {t["abbr"]: wording.place(t["place"]) for t in teams}
    OUT.mkdir(parents=True, exist_ok=True)
    for old in OUT.glob("*.json"):
        old.unlink()
    n = 0
    for g in games.iter_rows(named=True):
        out = game(g["game_id"], g, d, players, place)
        if out:
            (OUT / f"{g['game_id']}.json").write_text(json.dumps(out, separators=(",", ":"), ensure_ascii=False))
            n += 1
    return {"games": n}


if __name__ == "__main__":
    import sys
    print(run(int(sys.argv[1]) if len(sys.argv) > 1 else CURRENT_SEASON))
