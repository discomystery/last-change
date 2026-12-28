"""Shifts for a game in progress, one period at a time (KJ, 2026-12-28, thread "Build richer live game pages").

The NHL's shift-chart feed fills in late (VGK at MIN, 2026-12-28: two periods of an overtime game minutes after the
horn), but its official time-on-ice reports (TH/TV, the same files Natural Stat Trick reads; ingest/html_shifts.py)
had every shift, overtime included, a few minutes after the horn. The live loop asks for them once a period is over and
keeps only the periods they fully cover, so the shift chart, ice times, tonight's lines and on-ice numbers run through
the last finished period.
"""
import urllib.request

import polars as pl

from pipeline.build.stints import Shift, build_stints, clean_shifts, game_seconds
from pipeline.config import season_id
from pipeline.ingest.html_shifts import REPORTS, parse_report

USER_AGENT = "SpareLineChange live feed (https://sparelinechange.com)"
SLACK = 5  # seconds: a period counts as covered when both teams' shifts reach its end within this


def finished_period(pbp: dict) -> int:
    """The last period that is over: the current one during its intermission or once the game is final, else the one before."""
    pd = pbp.get("periodDescriptor") or {}
    n = pd.get("number") or 0
    if pd.get("periodType") == "SO":
        return 4
    over = pbp.get("gameState") in ("FINAL", "OFF") or bool((pbp.get("clock") or {}).get("inIntermission"))
    return n if over else n - 1


def fetch_reports(pbp: dict) -> list[dict]:
    """Both teams' shifts from the HTML reports, in the shift-chart API's row shape."""
    gid = pbp["id"]
    season = int(str(gid)[:4])
    code = str(gid)[4:]
    rows = []
    for prefix, side in (("TH", "homeTeam"), ("TV", "awayTeam")):
        team_id = pbp[side]["id"]
        numbers = {r["sweaterNumber"]: r["playerId"] for r in pbp["rosterSpots"] if r["teamId"] == team_id}
        req = urllib.request.Request(f"{REPORTS}/{season_id(season)}/{prefix}{code}.HTM", headers={"User-Agent": USER_AGENT})
        with urllib.request.urlopen(req, timeout=30) as r:
            rows += parse_report(r.read().decode("latin-1"), team_id, numbers)
    return rows


def period_end(pbp: dict, period: int, events: list[dict]) -> int:
    """Game second a finished period ended: its full length, or for an overtime that ended early, its last play."""
    if period <= 3:
        return game_seconds(period + 1, "00:00")
    last = [int(e["sec"]) for e in events if e["period"] == period]
    return max(last) if last else game_seconds(period, "00:00")


def covered(rows: list[dict], pbp: dict, events: list[dict], upto: int) -> int:
    """The last period (up to `upto`) through which both teams' report shifts reach the period's end."""
    home = pbp["homeTeam"]["id"]
    thru = 0
    for p in range(1, upto + 1):
        end = period_end(pbp, p, events)
        ok = True
        for side in (True, False):
            ends = [game_seconds(r["period"], r["endTime"]) for r in rows if r["period"] == p and (r["teamId"] == home) == side]
            if not ends or max(ends) < end - SLACK:
                ok = False
        if not ok:
            break
        thru = p
    return thru


def shifts_thru(rows: list[dict], pbp: dict, thru: int) -> list[Shift]:
    goalies = {r["playerId"] for r in pbp["rosterSpots"] if r.get("positionCode") == "G"}
    return clean_shifts(rows, pbp["homeTeam"]["id"], goalies, max_period=thru)


def positions(pbp: dict) -> dict[int, str]:
    return {r["playerId"]: r.get("positionCode") for r in pbp["rosterSpots"]}


def units(stints: list[dict], events: list[dict], pos: dict[int, str]) -> pl.DataFrame:
    """Tonight's forward trios and defense pairs at 5-on-5 (both goalies in): seconds together, shot attempts, expected
    goals and goals for and against, and offensive- and defensive-zone faceoffs with them on (events carry the on-ice
    lists from the shifts)."""
    acc: dict[tuple, dict] = {}

    def keys(skaters):
        f = tuple(sorted(i for i in skaters if pos.get(i) in ("C", "L", "R")))
        d = tuple(sorted(i for i in skaters if pos.get(i) == "D"))
        return [("F", f), ("D", d)] if len(f) == 3 and len(d) == 2 else []

    def row(h, kind, u):
        return acc.setdefault((h, kind, u), {"sec": 0.0, "cf": 0, "ca": 0, "xgf": 0.0, "xga": 0.0, "gf": 0, "ga": 0, "oz": 0, "dz": 0})

    for s in stints:
        if not (len(s["home_skaters"]) == 5 and len(s["away_skaters"]) == 5 and s["home_goalie"] and s["away_goalie"]):
            continue
        for h, sk in ((1, s["home_skaters"]), (0, s["away_skaters"])):
            for kind, u in keys(sk):
                row(h, kind, u)["sec"] += s["end"] - s["start"]
    for e in events:
        if e["is_home"] is None or not (len(e["home_on"]) == 5 and len(e["away_on"]) == 5 and e["home_goalie"] and e["away_goalie"]):
            continue
        if (e["situation_code"] or "") in ("1010", "0101"):
            continue
        for h, sk in ((1, e["home_on"]), (0, e["away_on"])):
            mine = bool(e["is_home"]) == bool(h)
            for kind, u in keys(sk):
                r = row(h, kind, u)
                if e["type"] == "faceoff":
                    if e["zone"] in ("O", "D"):
                        r["oz" if (e["zone"] == "O") == mine else "dz"] += 1
                elif e["type"] in ("shot-on-goal", "missed-shot", "goal", "blocked-shot"):
                    if e["type"] == "blocked-shot" and e.get("reason") == "teammate-blocked":
                        continue
                    r["cf" if mine else "ca"] += 1
                    if e["type"] != "blocked-shot":
                        r["xgf" if mine else "xga"] += e.get("xg") or 0.0
                    if e["type"] == "goal":
                        r["gf" if mine else "ga"] += 1
    return pl.DataFrame([{"h": k[0], "kind": k[1], "unit": "-".join(map(str, k[2])), **v} for k, v in acc.items()],
                        schema={"h": pl.Int64, "kind": pl.Utf8, "unit": pl.Utf8, "sec": pl.Float64, "cf": pl.Int64, "ca": pl.Int64,
                                "xgf": pl.Float64, "xga": pl.Float64, "gf": pl.Int64, "ga": pl.Int64, "oz": pl.Int64, "dz": pl.Int64})


def ice_time(shifts: list[Shift]) -> dict[int, int]:
    out: dict[int, int] = {}
    for s in shifts:
        out[s.player_id] = out.get(s.player_id, 0) + s.end - s.start
    return out


def stints_of(shifts: list[Shift]) -> list[dict]:
    return build_stints(shifts)
