"""Write the JSON the website reads."""
import json
from datetime import datetime, timezone

import polars as pl

from pipeline.export import wording
from pipeline.config import OFFLINE, SITE_DATA, TABLES


def run(season: int) -> dict:
    SITE_DATA.mkdir(parents=True, exist_ok=True)
    (SITE_DATA / "last_game_lines.json").unlink(missing_ok=True)  # team pages read the last game's groups from lines.json
    if OFFLINE:  # keep the saved standings and schedule
        n_teams, n_games = len(json.loads((SITE_DATA / "teams.json").read_text())), len(json.loads((SITE_DATA / "schedule.json").read_text())["games"])
        add_coaches(season)
    else:
        n_teams, n_games = export_teams_and_schedule(season)
    export_fingerprints(season)
    export_lines(season)
    export_goalies(season)
    export_goal_sources(season)
    from pipeline.export import trend
    trend.run(season)  # team pages' season trend: history, two seasons game by game, then and now
    from pipeline.export import schedule_strength
    schedule_strength.run(season)  # Teams > Schedule strength and team pages: played, rest of season, next ten
    from pipeline.export import behind
    behind.run(season)  # what's behind each record: record against play, shooting, goalies, lines (reads goalies.json)
    from pipeline.export import xg_grid
    xg_grid.run()  # Methods page: average shot chance by spot and shot type
    (SITE_DATA / "xg_check.json").unlink(missing_ok=True)  # the Chance check page is gone; drop its data from restored copies
    from pipeline.export import roster
    roster.run(season)  # every club's full roster and who is out, from availability.parquet
    from pipeline.metrics import war
    war.run(season)  # wins above replacement for every skater, every season since 2023-24 (player pages, Leaders)
    from pipeline.export import players
    n_players = players.run(season)  # reads lines.json and goalies.json written above
    from pipeline.export import similar
    similar.run()  # Compare page: three skaters with a similar style for each skater (reads the player JSON)
    from pipeline.export import stats
    stats.run(season)  # the league's own counting stats: player and team pages, the Leaders page
    from pipeline.export import ledger
    ledger.run(season)  # player pages' career ledger: every season's line and his trophies
    from pipeline.export import gamelog
    gamelog.run(season)  # player pages' recent games: his last ten boxscore lines
    from pipeline.export import record_book
    record_book.run(season)  # player pages' "In the record books": NHL and club all-time lists (reads players/index.json)
    from pipeline.export import previews
    previews.run()  # last: reads the JSON written above
    from pipeline.export import pregame
    pregame.run(season)  # finished games that never got a preview: rebuild one from the data before each game
    from pipeline.export import recaps
    recaps.run(season)  # grades the frozen preview calls of finished games
    from pipeline.export import jobs
    jobs.run(season)  # post-game report cards: did each player do his jobs
    from pipeline.export import game_scores
    game_scores.run(season)  # post-game Swing: one number per player, with its parts
    from pipeline.export import flow
    flow.run(season)  # post-game flow chart: every shot, power play and shift, read in the browser
    from pipeline.export import power_plays
    power_plays.run(season)  # post-game "Power plays": every power play and each unit's shots, chances and goals
    from pipeline.export import matchups
    matchups.run(season)  # post-game "who played against whom": line-against-line time (reads the recaps' exits)
    from pipeline.export import line_compare
    line_compare.run(season)  # post-game "Line by line": each line and pair's 5-on-5 time, shots, chances, goals, points
    from pipeline.export import guarding
    guarding.run(season)  # post-game "Who guarded whom": how the home team spent its defense with the last change
    from pipeline.export import faceoff_game
    faceoff_game.run(season)  # post-game "Faceoffs": each taker's draws won against what an average player would win
    from pipeline.export import standout
    standout.run(season)  # post-game "What stood out": the live page's notes, frozen once the game is final
    from pipeline.export import stories
    stories.run_recaps(season)  # last: the plain-English story reads the recap, report cards and Swing
    from pipeline.export import track
    track.run(season)  # the Track record page's season summary, from the post-game files
    from pipeline.export import home
    home.run(season)  # the home page: last night, the coming games, league leaders (reads the stories above)
    from pipeline.export import intros
    intros.run()  # plain-English intros for team and player pages: reads the JSON written above
    from pipeline.live import reference
    try:
        reference.write_lineups(season)  # the live page's lineup sheet: usual lines in sweater numbers, every trio and pair used
    except Exception as e:  # the live page then shows no lineup sheet; never stop the export for it
        print(f"live lineups skipped: {e!r}")
    return {"team_list": n_teams, "schedule_games": n_games, "players": n_players}


def export_teams_and_schedule(season: int) -> tuple[int, int]:
    """Team names and the full season schedule, for the home page and the team picker."""
    from pipeline.config import NHL_WEB
    from pipeline.ingest import nhl
    from pipeline.ingest.client import get

    standings = get(f"{NHL_WEB}/v1/standings/now").json()["standings"]
    teams = sorted((_team_row(t) for t in standings), key=lambda t: t["name"])
    (SITE_DATA / "teams.json").write_text(json.dumps(teams, separators=(",", ":")))
    add_coaches(season)
    games = [{"id": g["game_id"], "start": g["start_utc"], "date": g["date"], "home": g["home"], "away": g["away"], "venue": g["venue"],
              "final": g["state"] in ("OFF", "FINAL"), "hs": g["home_score"], "as": g["away_score"], "end": g["last_period"]}
             for g in nhl.season_games(season) if g["game_type"] == 2]
    (SITE_DATA / "schedule.json").write_text(json.dumps({"season": season, "games": games}, separators=(",", ":")))
    return len(teams), len(games)


def _team_row(t: dict) -> dict:
    """One club's line in teams.json: names, record and the full standings line (Teams > Standings)."""
    split = lambda side: [t.get(f"{side}Wins", 0), t.get(f"{side}Losses", 0), t.get(f"{side}OtLosses", 0)]
    streak = f"{t['streakCode']}{t['streakCount']}" if t.get("streakCode") and t.get("streakCount") else None
    return {"abbr": t["teamAbbrev"]["default"], "name": t["teamName"]["default"], "place": t["placeName"]["default"],
            "nick": t["teamCommonName"]["default"], "w": t["wins"], "l": t["losses"], "otl": t["otLosses"],
            "gp": t["gamesPlayed"], "pts": t["points"], "conference": t["conferenceName"], "division": t["divisionName"],
            "div_rank": t["divisionSequence"], "conf_rank": t.get("conferenceSequence"), "league_rank": t.get("leagueSequence"),
            "wc_rank": t.get("wildcardSequence"), "pt_pct": t.get("pointPctg"), "rw": t.get("regulationWins"),
            "row": t.get("regulationPlusOtWins"), "gf": t.get("goalFor"), "ga": t.get("goalAgainst"),
            "home": split("home"), "road": split("road"), "l10": split("l10"), "streak": streak, "clinch": t.get("clinchIndicator")}


def add_coaches(season: int) -> None:
    """Each team's head coach (and `coach_since` when he took over this season) for the team page's name card."""
    from pipeline.ingest import coaches

    now = coaches.current(season)
    teams = json.loads((SITE_DATA / "teams.json").read_text())
    for t in teams:
        c = now.get(t["abbr"]) or {}
        t["coach"], t["coach_since"] = c.get("coach"), c.get("since")
    (SITE_DATA / "teams.json").write_text(json.dumps(teams, separators=(",", ":")))


# Traits whose numbers are checked and ready to show.
# Exported beside the traits for the previews' calls, never shown as traits (not in `ready`).
CALL_ONLY = ["taken", "drawn"]
READY = ["volume", "quality", "rebounds", "turnover", "dShots", "inClose", "shotsThrough", "suppression", "qualityAllowed", "breakdowns", "longShifts", "blocking", "pointAllowed", "icing", "goalie", "pace", "forecheck", "physical", "rough", "depth", "pp", "pk", "powerKill", "discipline"]


def export_fingerprints(season: int, idle: bool = False) -> int:
    """`idle` adds teams that have not played yet this season (see team_style.run)."""
    from pipeline.metrics import team_style

    out = team_style.run(season, idle=idle)
    abbr = {}
    for s_ in (season - 1, season):  # a team that has not played yet is named from last season's games
        g = pl.read_parquet(TABLES / str(s_) / "games.parquet")
        abbr |= {**dict(zip(g["home_id"], g["home"])), **dict(zip(g["away_id"], g["away"]))}
    from pipeline.metrics.team_style import INDEXED

    def dim(t, d):
        est = t["dims"][d]
        if d in INDEXED:  # carry the as-recorded rate alongside the arena-adjusted score
            est = {mode: {**est[mode], "raw": t["dims"][INDEXED[d]][mode]["v"], "raw_rank": t["dims"][INDEXED[d]][mode]["rank"]} for mode in est}
        return est

    from pipeline.metrics import units
    eleven = units.eleven_counts(season)
    # How often the club dresses 11 forwards and 7 defensemen: its depth trait leaves those games out, and the page
    # says "plays eleven forwards" rather than ranking a habit as a weakness.
    lineup = lambda tid: {"eleven": eleven.get(tid, (0, 0))[0], "games": eleven.get(tid, (0, 0))[1], "habit": units.plays_eleven(*eleven.get(tid, (0, 0)))}
    teams = {abbr[tid]: {"games": t["games"], "dims": {d: dim(t, d) for d in READY + CALL_ONLY}, "lineup": lineup(tid)} for tid, t in out["teams"].items()}
    from pipeline.metrics import rink_bias
    (SITE_DATA / "arena_factors.json").write_text(json.dumps({"seasons": "2023-24 to 2025-26", "home_road": rink_bias.home_road(), "arenas": rink_bias.factors().to_dicts()}, separators=(",", ":")))
    payload = {"generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "season": season, "ready": READY,
               "stabilization": {d: out["stabilization"][d] for d in READY}, "teams": teams}
    (SITE_DATA / "fingerprints.json").write_text(json.dumps(payload, separators=(",", ":"), default=float))
    return len(teams)


def clock(seconds: float) -> str:
    """Ice time as minutes:seconds, the way hockey writes it."""
    s = round(seconds)
    return f"{s // 60}:{s % 60:02d}"


# a power-play or penalty-kill change against last season is news for its first few games with the club, then the
# preview's Worth knowing stops repeating it (Sora, 2026-10-31: "Repeats every game!"); team pages keep it
USAGE_FRESH = 7  # the note needs 3 games, so it is told in at most five previews (Sora, 2026-10-31)
SHUFFLED = 0.33  # listed forward lines covering less than this share of 5v5 trio time = a lineup in flux (league median ~0.5)


NOTE_ORDER = {"absence": 0, "back": 1, "new": 2}  # lineup changes first, then power-play and penalty-kill changes
ORDINAL_WORDS = {2: "second", 3: "third", 4: "fourth", 5: "fifth"}


def ordinal(n: int) -> str:
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def faced_out(x: dict | None) -> dict | None:
    """A line's numbers allowing for the opponents it faced (units.faced), for the Competition switch."""
    if not x:
        return None
    return {"xgf60": round(x["xgf60"], 2), "xga60": round(x["xga60"], 2), "share": round(x["share"], 1), "score": round(x["score"]),
            "opp_off": round(x["opp_off"], 3), "opp_def": round(x["opp_def"], 3), "pct": {k: x[f"{k}_pct"] for k in ("xgf60", "xga60", "share", "score", "opp_off")}}


def export_lines(season: int) -> int:
    """Usual lines and pairs for every team, how the last game differed, and notes on changed special-teams roles."""
    from pipeline.metrics import line_order, units

    d = TABLES / str(season)
    if not (d / "game_units.parquet").exists():  # update, quick and publish build it before the export
        units.game_units(season)
    usual = units.usual(season)
    from pipeline.metrics import rapm
    units.faced(season, usual, rapm.chained(season))
    roles, cores = units.roles(season, usual), units.cores(season, usual)
    games = pl.read_parquet(d / "games.parquet")
    abbr = {**dict(zip(games["home_id"], games["home"])), **dict(zip(games["away_id"], games["away"]))}
    info = {g["game_id"]: g for g in games.iter_rows(named=True)}
    names = {}
    for s_ in (season - 1, season):
        for r in pl.read_parquet(TABLES / str(s_) / "players.parquet").iter_rows(named=True):
            names[r["player_id"]] = wording.full(r)
    names |= wording.number_clashes(season, wording.full)  # "Elias Pettersson (#40)" when two teammates match
    # Sentences use full names (later mentions the last name); lists and charts use the last name alone, with an
    # initial only where two teammates share it. Players gone from the club keep "W. Carrier" in lists.
    short = {pid: (n.split(" ", 1)[0][0] + ". " + n.split(" ", 1)[1]) if " " in n else n for pid, n in names.items()}
    short |= wording.club_short_names(season)
    now = units.special_usage(season)
    before = units.special_usage(season - 1).group_by("player_id").agg(pl.col("gp").sum(), (pl.col("pp_share") * pl.col("gp")).sum() / pl.col("gp").sum(), (pl.col("pk_share") * pl.col("gp")).sum() / pl.col("gp").sum(),
                                                                     teams_last=pl.col("team_id").unique())
    usage = now.join(before, on="player_id", how="left", suffix="_last")
    # a player who changed clubs: last season's share was of another team's time, so say so
    usage = usage.with_columns(moved=~pl.col("teams_last").list.contains(pl.col("team_id")).fill_null(True))
    words = {"pk": ("killing penalties", "shorthanded"), "pp": ("playing on the power play", "power-play")}
    from pipeline.metrics import patterns

    from pipeline.export import changes

    # Lineup changes from the league's rosters and injury news when that table has been built, else the older
    # detector that can only see last season's regulars who have stopped dressing.
    lineup_changes = changes.notes(season)
    missing = patterns.absences(season, datetime.now(timezone.utc).date().isoformat()) if lineup_changes is None else {}
    f_rank = lambda r: None if r is None else ("first-line", "second-line", "third-line", "fourth-line")[min(3, (r - 1) // 3)]
    d_rank = lambda r: None if r is None else ("top-pair", "second-pair", "third-pair")[min(2, (r - 1) // 2)]

    def absence_text(n: dict, team_rank: dict) -> str | None:
        """One short paragraph: who is out, who is in his spot, what it did to the line, and who covers the cover."""
        who, kind = names.get(n["player"], "?"), n["kind"]
        if "fill_in" not in n or n["fill_games"] < 2 or n["now_min"] < 4:
            return None  # need a real, repeated replacement to say anything
        sub = names.get(n["fill_in"], "?")
        mates = " and ".join(names.get(x, "?") for x in n["partners"])
        gone = "has not played this season" if n["missed"] == n["of"] else f'has missed {n["missed"]} of {n["of"]} games'
        tier = (f_rank if kind == "F" else d_rank)(n.get("fill_rank"))
        own = (f_rank if kind == "F" else d_rank)(team_rank.get(n["player"]))
        text = f"{who} {gone}. {sub} is in his usual spot beside {mates}"
        if tier and own and tier != own and (n.get("fill_rank") or 0) > (team_rank.get(n["player"]) or 0):
            text += f", up from {tier} minutes last season"
        text += "."
        diff = n["now_min"] - n["old_min"]
        if abs(diff) >= 1.0:
            group = "line" if kind == "F" else "pair"
            text += f' That {group} is getting {clock(n["now_sec"])} a game at 5-on-5, {"down" if diff < 0 else "up"} from {clock(n["old_sec"])} with {who.split(" ", 1)[-1]}.'
        if "chain" in n:
            old = " and ".join(names.get(x, "?") for x in n["fill_old_partners"])
            text += f' {names.get(n["chain"], "?")} has moved into {sub.split(" ", 1)[-1]}\u2019s old spot beside {old}.'
        return text

    def shuffle_note(e: dict) -> dict | None:
        """A team whose coach keeps changing the forward lines: say so, since tonight's combinations may be new again."""
        share, rank, typical = e["settled"]["F"], e["settled"]["F_rank"], e["settled"]["F_median"]
        if share is None or share >= SHUFFLED or e["games"] < 3:
            return None
        from_bottom = len(usual) - rank + 1
        lowest = "the lowest share in the league" if from_bottom == 1 else f"the {ORDINAL_WORDS.get(from_bottom, ordinal(from_bottom))}-lowest in the league"
        return {"player": None, "kind": "shuffle", "change": "shuffled", "now": round(100 * share), "before": round(100 * typical), "games": e["games"],
                "text": f'The forward lines keep changing. Even their four most-used trios over the last {e["games"]} games cover only {round(100 * share)}% of their forwards\u2019 '
                        f'5-on-5 time, {lowest} (a typical team: {round(100 * typical)}%). The lines listed lean on their latest games, but expect new combinations tonight.'}

    def eleven_note(e: dict) -> dict | None:
        """A club that went with 11 forwards and 7 defensemen last game: who took shifts on two lines and who was the
        seventh defenseman."""
        shape = e.get("shape")
        if not shape or shape["f"] > units.ELEVEN:
            return None
        n, of = shape["eleven"], shape["of"]
        when = "last game" if n == 1 else f"in all {of} of their last {of} games" if n == of else f"in {n} of their last {of} games, including the last one"
        text = f"They dressed 11 forwards and {shape['d']} defensemen {when}."
        doubled = [u for u in e["units"] if u.get("shared")]
        if doubled:
            pid = doubled[0]["shared"]
            labs = [u["label"] for u in e["units"] if u["label"][0] == "L" and str(pid) in u["unit"].split("-")]
            if len(labs) == 2:
                text += f" {names.get(pid, '?')} takes shifts on two lines, {labs[0]} and {labs[1]}."
        sev = e.get("seventh")
        if sev and shape["d"] >= 7:
            mates = " and ".join(names.get(q, "?").split(" ", 1)[-1] for q in sev["with"])
            text += f" {names.get(sev['player'], '?')} is the seventh defenseman, rotating in" + (f" mostly beside {mates}" if mates else "") + "."
        return {"player": None, "kind": "eleven", "change": "eleven", "now": n, "before": 0, "games": of, "text": text}

    def role_out(r: dict | None) -> dict | None:
        """A line's or pair's role tag and the season figures behind it, as whole percentages."""
        if not r or not (r["role"] or r["stars"]):
            return None
        pc = lambda x: None if x is None else round(100 * x)
        n = r["oz"] + r["dz"]
        return {"tag": r["role"], "vs_top": pc(r["vs_top"]) if r["top"] is not None else None, "rotation": pc(r["rotation"]),
                "road_top": pc(r["road_top"]), "road_rotation": pc(r["road_rotation"]), "seconds": round(r["sec"]),
                "oz": pc(r["oz"] / n) if r["zone"] is not None else None, "team_oz": pc(r["team_oz"]), "starts": n,
                "stars": r["stars"], "vs_one": pc(r["vs_one"]) if r["stars"] else None, "one_rotation": pc(r["one_rotation"]) if r["stars"] else None}

    def core_out(c: dict | None) -> dict | None:
        """The two forwards at the heart of a line whose third spot keeps changing."""
        if not c:
            return None
        return {"ids": c["pair"], "names": [short.get(p, "?") for p in c["pair"]], "seconds": round(c["sec"]), "trio_seconds": round(c["trio_sec"]),
                "thirds": [{"id": t["id"], "name": short.get(t["id"], "?"), "seconds": round(t["sec"])} for t in c["thirds"]]}

    every_name = sorted(set(names.values()), key=len, reverse=True)

    def named(text: str) -> list[str]:
        """Player names in a note, longest first, so the site can set them in bold."""
        return [x for x in every_name if x in text]

    out = {}
    for tid, e in usual.items():
        place = abbr[tid]
        notes = []
        for r in usage.filter((pl.col("team_id") == tid) & (pl.col("gp") >= 3) & (pl.col("gp_last").fill_null(0) >= 20)).iter_rows(named=True):
            for kind, started, stopped in (("pk", 0.25, 0.30), ("pp", 0.40, 0.45)):
                cur, old = r[f"{kind}_share"], r[f"{kind}_share_last"]
                doing, label = words[kind]
                if cur >= started and old < 0.08:
                    notes.append({"player": names[r["player_id"]], "pid": r["player_id"], "kind": kind, "fresh": r["gp"] <= USAGE_FRESH, "change": "new", "now": round(100 * cur), "before": round(100 * old), "games": r["gp"],
                                  "text": f'{names[r["player_id"]]} has started {doing}: on the ice for {round(100 * cur)}% of the team\u2019s {label} time in {r["gp"]} games, up from {round(100 * old)}% {"with his old team " if r["moved"] else ""}last season.'})
                elif old >= stopped and cur < 0.05:
                    notes.append({"player": names[r["player_id"]], "pid": r["player_id"], "kind": kind, "fresh": r["gp"] <= USAGE_FRESH, "change": "gone", "now": round(100 * cur), "before": round(100 * old), "games": r["gp"],
                                  "text": f'{names[r["player_id"]]} is no longer {doing}: {round(100 * cur)}% of the team\u2019s {label} time in {r["gp"]} games, down from {round(100 * old)}% {"with his old team " if r["moved"] else ""}last season.'})
        for n in missing.get(tid, []):
            rk = n.get("rank")
            if rk is None or rk > (9 if n["kind"] == "F" else 4):
                continue  # only regulars who mattered: top nine forwards, top four defensemen
            text = absence_text(n, {n["player"]: rk})
            if text:
                notes.insert(0, {"player": names.get(n["player"], "?"), "pid": n["player"], "kind": "absence", "change": "out", "now": 100, "before": 0, "games": n["of"], "text": text, "order": rk})
        g = info[e["last_game"]]
        usual_sets = {u["label"]: u["unit"] for u in e["units"]}
        last_sets = {u["unit"] for u in e["last"]}
        # Forward lines are listed left wing, center, right wing (`line_order`); pairs as they come.
        seq = lambda u: line_order.order(season, tid, u["unit"].split("-")) if u["label"][0] == "L" else [int(i) for i in u["unit"].split("-")]
        fmt = lambda u: [short.get(i, "?") for i in seq(u)]
        if lineup_changes:
            notes = lineup_changes.get(place, []) + notes
        shuffle = shuffle_note(e)
        if shuffle:
            notes.insert(0, shuffle)
        eleven = eleven_note(e)
        if eleven:
            notes.insert(0, eleven)
        out[place] = {
            "games": e["games"],
            "shape": e.get("shape"),
            "seventh": None if not e.get("seventh") else {"id": e["seventh"]["player"], "name": short.get(e["seventh"]["player"], "?"), "with": [short.get(q, "?") for q in e["seventh"]["with"]], "seconds": round(e["seventh"]["sec"])},
            "settled": {**{k: (round(v, 3) if isinstance(v, float) else v) for k, v in e["settled"].items()}, "shuffled": shuffle is not None},
            "units": [{"label": u["label"], "players": fmt(u), "ids": seq(u), "minutes": u["minutes"], "seconds": round(u["sec"]), "toi": None if u["sec_pg"] is None else round(u["sec_pg"] / 60, 1), "toi_sec": None if u["sec_pg"] is None else round(u["sec_pg"]), "gp": u["gp"], "new": u["new"],
                       "xgf60": round(u["xgf60"], 2), "xga60": round(u["xga60"], 2), "share": round(u["share"], 1), "oz": None if u["oz"] is None else round(u["oz"]),
                       "pct": {k: u[f"{k}_pct"] for k in ("xgf60", "xga60", "share", "sec_pg", "oz")}, "in_last_game": u["unit"] in last_sets,
                       "shared": u.get("shared"), "faced": faced_out(u.get("faced")),
                       "role": role_out(roles.get(tid, {}).get(u["label"])), "core": core_out(cores.get(tid, {}).get(u["label"]))} for u in e["units"]],
            "last": {"date": g["date"], "opponent": g["away"] if g["home"] == place else g["home"], "at_home": g["home"] == place,
                     "units": [{"label": u["label"], "players": fmt(u), "ids": [int(x) for x in u["unit"].split("-")], "minutes": round(u["sec"] / 60, 1), "seconds": round(u["sec"]),
                                "usual": u["unit"] in usual_sets.values(), "shared": u.get("shared")} for u in e["last"]]},
            "notes": [{**n, "names": named(n["text"])} for n in sorted(notes, key=lambda n: (n["kind"] not in ("eleven", "shuffle"), n["kind"] != "eleven", NOTE_ORDER.get(n["kind"], 9), n.get("order", 0), -abs(n["now"] - n["before"])))],
        }
    pts = lambda x: None if x is None else round(100 * x)
    for tid, v in units.deployment_blend(season).items():
        if abbr.get(tid) in out:
            split = lambda h: None if h is None else {"top": pts(h["top"]), "bottom": pts(h["bottom"]), "gap": pts(h["gap"])}
            out[abbr[tid]]["deploy"] = {"top": pts(v["top"]), "bottom": pts(v["bottom"]), "gap": pts(v["gap"]), "last": pts(v["last"]), "games": v["games"],
                                        "blend": pts(v["blend"]), "rank": v["blend_rank"], "of": len(usual), "pct": v["blend_pct"], "median": pts(v["blend_median"]),
                                        "home": split(v["home"]), "road": split(v["road"])}
    for tid, m in units.matchups(season, usual).items():
        if abbr[tid] in out:
            out[abbr[tid]]["matchups"] = m
    special = units.special_units(season)
    pk_roles = units.pk_roles(season)  # penalty killers by role; PK groupings are too loose for fixed units
    for tid, sp in special.items():
        if abbr[tid] not in out:
            continue
        fo = sp.get("faceoff")
        shown = bool(fo) and fo["draws"] >= 10 and fo["exits"] >= 5  # enough to call it a habit
        faceoff = None
        if shown:
            who = names.get(fo["player"], "?")
            heir = names.get(fo["replaced_by"][0][0], "?")
            faceoff = {"names": [who, heir], "player": who, "id": fo["player"], "draw_pct": fo["draw_pct"], "avg_stay": fo["avg_stay"], "usual_stay": fo["usual_stay"], "heir": heir,
                       "text": f'{who} is sent out to take power-play faceoffs, then changes. He has taken {fo["draw_pct"]}% of the team\u2019s power-play draws but stays on for about {fo["avg_stay"]} seconds at a time, against {fo["usual_stay"]} for the regulars, and is most often replaced by {heir} ({fo["replaced_by"][0][1]} of {fo["exits"]} changes).'}
        for kind in ("pp", "pk"):
            for u in sp[kind]:
                after = u.pop("after_draw", {}) if shown else {}
                u.pop("after_draw", None)
                u["players"] = [{"id": p, "name": short.get(p, "?"), "role": u["roles"].get(str(p)), "both": p in u.get("both", []),
                                 "after": short.get(after[str(p)]) if str(p) in after else None} for p in u["players"]]
                u.pop("both", None)
                del u["roles"]
        kr = pk_roles.get(tid, {"kills": 0, "players": []})
        roles_pk = {"kills": kr["kills"], "players": [{**r, "name": short.get(r["id"], "?")} for r in kr["players"]]}
        out[abbr[tid]]["special"] = {"pp": sp["pp"], "pk_roles": roles_pk, "faceoff": faceoff, "shots": [{"x": s_["x"], "y": s_["y"], "xg": s_["xg"], "p": s_["p"], "who": short.get(s_["p"], "?")} for s_ in sp["shots"]]}
    payload = {"generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "season": season, "window": units.WINDOW_GAMES, "teams": out}
    (SITE_DATA / "lines.json").write_text(json.dumps(payload, separators=(",", ":"), default=float))
    return len(out)


def export_goalies(season: int) -> int:
    from pipeline.metrics import goalies

    out = goalies.run(season)
    games = pl.read_parquet(TABLES / str(season) / "games.parquet")
    abbr = {**dict(zip(games["home_id"], games["home"])), **dict(zip(games["away_id"], games["away"]))}
    names, last_team = {}, {}
    for yr in (season - 1, season):
        g_ = pl.read_parquet(TABLES / str(yr) / "games.parquet")
        ab_ = {**dict(zip(g_["home_id"], g_["home"])), **dict(zip(g_["away_id"], g_["away"]))}
        for r in pl.read_parquet(TABLES / str(yr) / "players.parquet").filter(pl.col("pos") == "G").sort("game_id").iter_rows(named=True):
            names[r["player_id"]] = f'{r["first"][0]}. {r["last"]}'
            last_team[r["player_id"]] = ab_.get(r["team_id"])
    short = wording.club_short_names(season)
    for pt in out["league"]:
        gid = pt.pop("id")
        pt["name"], pt["team"] = names.get(gid, "?"), last_team.get(gid)
    payload = {"generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "season": season, "min_starts": out["min_starts"], "league": out["league"],
               # team pages and previews: "Andersen", initials only for namesakes; the league chart keeps "F. Andersen"
               "teams": {abbr[tid]: [{"id": gid, "name": short.get(gid) or names.get(gid, "?"), **out["goalies"][gid]} for gid in ids] for tid, ids in out["by_team"].items()},
               # Last season's goalies with no games yet this season (injured, in the minors): only their player pages read these.
               "idle": {str(gid): {"id": gid, "name": names.get(gid, "?"), **m} for gid, m in out["idle"].items()}}
    (SITE_DATA / "goalies.json").write_text(json.dumps(payload, separators=(",", ":"), default=float))
    return len(payload["teams"])


def export_goal_sources(season: int) -> int:
    """Where each team's goals come from, scored and allowed, with luck bands."""
    from pipeline.metrics import goal_sources

    g = pl.read_parquet(TABLES / str(season) / "games.parquet")
    abbr = {**dict(zip(g["home_id"], g["home"])), **dict(zip(g["away_id"], g["away"]))}
    src = goal_sources.run(season)
    teams = {abbr[tid]: {"sources": src["teams"].get(tid)} for tid in sorted(abbr)}
    payload = {"generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "season": season,
               "league_sources": src["league"], "teams": teams}
    (SITE_DATA / "goal_sources.json").write_text(json.dumps(payload, separators=(",", ":")))
    return len(teams)
