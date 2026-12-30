"""What stood out, kept from the live page (KJ, 2026-12-30, thread "Keep live-page insights for postgame": "i like the
live pages and their insights and wish i could keep them for postgame").

The live page's "What stands out" notes (live/flags.py) come from the live chance model and live_ref.json, the
reference numbers the full update saves for the live feed: league running totals by minute, each club's usual shot
rates and usual lines, faceoff ratings. Those numbers move every day, and a reference saved after a game already counts
that game (its lines are no longer new, its shots are in the club's usual rates), so the notes are worked out ONCE, the
first time the pipeline sees the game final with shifts that cover it, and only while the saved reference still
predates the game (`thru` in live_ref.json is the last game day it counts). The result is frozen in
data/raw/standout/{season}/{game id}.json (data branch) and never rebuilt, like a preview snapshot. A game the
pipeline first sees after a newer reference was saved gets no snapshot: notes worked out with hindsight would not be
what the live page said.

Same code and inputs as the live feed's last passes (live/build.py `snapshots`): the notes at each intermission, told
as the live page told them, and at the end, told after the fact, with the pace lanes. `standout/{game id}.json`
(build-only) is what the post-game page reads: the final notes, then up to `EARLIER_MAX` notes per intermission that
the end of the game no longer told (a note about the same thing, by its `key`, is shown only at its latest point).
"""
import gzip
import json

import polars as pl

from pipeline.config import CURRENT_SEASON, RAW, REGULAR, SITE_DATA, TABLES

KEEP = RAW / "standout"
OUT = SITE_DATA / "standout"
FINAL_MAX = 8  # the live card shows eight
EARLIER_MAX = 3


def _path(season: int, gid: int):
    return KEEP / str(season) / f"{gid}.json.gz"


def freeze(season: int = CURRENT_SEASON) -> list[int]:
    """Work out and save the snapshot of every final game that has none yet and that the saved reference predates."""
    from pipeline.ingest import nhl
    from pipeline.live import build, reference
    from pipeline.metrics import xg_model

    ref = reference.load()
    gp = TABLES / str(season) / "games.parquet"
    if not ref or not ref.get("thru") or ref.get("season") != season or not gp.exists():
        return []
    todo = (pl.read_parquet(gp).filter((pl.col("game_type") == REGULAR) & pl.col("state").is_in(["OFF", "FINAL"])
                                       & (pl.col("date") > ref["thru"]))["game_id"].to_list())
    todo = [g for g in todo if not _path(season, g).exists() and nhl.raw_path(season, "pbp", g).exists()]
    if not todo:
        return []
    model = xg_model.saved_live()
    done = []
    for gid in todo:
        try:
            pbp = nhl.read_raw(season, "pbp", gid)
            rows, _ = nhl.read_shifts(season, gid)
            snap = build.snapshots(pbp, model, ref, rows)
        except Exception as e:  # one game's problem must not stop the update; it is tried again next run
            print(f"standout: game {gid} skipped: {e!r}", flush=True)
            continue
        if not snap:
            continue  # shifts still coming in
        snap["ref_thru"] = ref["thru"]
        p = _path(season, gid)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(gzip.compress(json.dumps(snap, separators=(",", ":"), ensure_ascii=False).encode()))
        done.append(gid)
    return done


def page(snap: dict) -> dict:
    """The post-game page's file: the final notes, and the earlier ones the end of the game no longer told."""
    told = {i.get("key") for i in snap["final"]["items"]}
    breaks = []
    for b in reversed(snap["breaks"]):  # latest first, so a note is kept at its latest point
        keep = [i for i in b["items"] if i.get("key") not in told][:EARLIER_MAX]
        told |= {i.get("key") for i in b["items"]}
        if keep:
            breaks.append({"label": b["label"], "items": [{"tag": i["tag"], "text": i["text"]} for i in keep]})
    return {"game_id": snap["game_id"], "items": [{"tag": i["tag"], "text": i["text"]} for i in snap["final"]["items"][:FINAL_MAX]],
            "pace": [p for p in snap["final"]["pace"] if p["k"] != "goals"], "breaks": list(reversed(breaks))}


def run(season: int = CURRENT_SEASON) -> dict:
    try:
        frozen = freeze(season)
    except Exception as e:  # the live extras must never stop an update
        print(f"standout: freeze failed: {e!r}", flush=True)
        frozen = []
    OUT.mkdir(parents=True, exist_ok=True)
    for old in OUT.glob("*.json"):
        old.unlink()
    n = 0
    for p in sorted((KEEP / str(season)).glob("*.json.gz")):
        body = page(json.loads(gzip.decompress(p.read_bytes())))
        if body["items"] or body["breaks"] or body["pace"]:
            (OUT / f"{body['game_id']}.json").write_text(json.dumps(body, separators=(",", ":"), ensure_ascii=False))
            n += 1
    return {"frozen": len(frozen), "games": n}


if __name__ == "__main__":
    import sys
    print(run(int(sys.argv[1]) if len(sys.argv) > 1 else CURRENT_SEASON))
