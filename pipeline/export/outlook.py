"""How the matchup looks before the game, in words, and what the win model said, revealed after it.

The user is against sports betting, so the win chance is never shown, exported or saved before the game, in any
file (the repo and the data branch are public). Before the game it only picks the wording of a short note written
from one team's side ("a tough test", "should be favored"). After the game the post-game page works the chance out
again from the same pre-game inputs (win_model uses only earlier days) and reveals it with its breakdown.

Each note is written for both teams; the page shows the visitor's own team's version if it is playing, otherwise the
home team's.
"""
import re
from functools import lru_cache

import polars as pl

from pipeline.config import FULL_SEASONS, TABLES
from pipeline.export import wording
from pipeline.metrics import win_model

# (upper bound on the team's chance, headline, caveat). Bands are for wording only and are never published.
# Over 2025-26 the model's chances ran from about 38% to 70% for nine games in ten.
BANDS = [
    # The two outer bands say "favored" and "work cut out", never "miracle" or "surprise" (eye test, 2026-10-13: of 19
    # games told that way, the favorite lost about one in five, and Washington had won in Raleigh days earlier).
    # Teams go by nickname with plural verbs here, as in the preview calls ("the Hurricanes have"; Sora, 2026-10-14).
    (0.30, ["A steep climb for {T}", "{T} have their work cut out", "{O} should be favored", "{T} are up against it"],
     ["{T} can still win it {how}, but a lot has to go their way.", "{Tp} best hope is {how_bare}, plus a big night in goal.", "To pull this off, {T} can start with {how_bare}, plus a goalie who steals the show."]),
    (0.42, ["A tough matchup for {T}", "{T} face a real test", "Not an easy night for {T}", "{T} have a hill to climb"],
     ["{T} can pull it off {how}.", "{Tp} best way through is {how_bare}."]),
    (0.48, ["A slightly uphill night for {T}", "{T} start a half-step behind", "Close, but {O} have the slight edge"],
     ["{T} can tip it {how}.", "{Tp} best way to tip it is {how_bare}."]),
    (0.52, ["Too close to call", "A genuine toss-up", "Nothing to separate these two", "Anybody’s game"],
     ["{T} can tip it {how}.", "For {T}, the difference could be {how_bare}."]),
    (0.58, ["{T} have a slight edge", "Leaning {Tp} way", "{T} start a half-step ahead"],
     ["Still, it’s close: {O} can make it interesting {how_o}.", "{O} can still swing it {how_o}."]),
    (0.70, ["{T} should have the upper hand", "The matchup suits {T}", "{T} have a lot going for them", "Advantage, {T}"],
     ["{O} can make it interesting {how_o}.", "{Op} way back in is {how_o_bare}."]),
    (1.01, ["{T} should be favored", "A big edge for {T}", "This one sets up well for {T}", "{T} should be in control"],
     ["It’s on {O} to make it a game, and they can {how_o}.", "{Op} best way in is {how_o_bare}.", "If {O} want to spoil it, start with {how_o_bare}."]),
]
# A team's way to win, from its strongest trait against the matching trait of the other team.
ROUTE = {  # trait: (the trait it meets on the other side, "if ..." phrase, bare phrase)
    "volume": ("suppression", "if they keep the shots coming", "piling up shots"),
    "quality": ("qualityAllowed", "if they get good looks", "getting good looks"),
    "pp": ("pk", "if their power play gets going", "a power play that gets going"),
    "pk": ("pp", "if their penalty kill holds up", "a penalty kill that holds up"),
    "suppression": ("volume", "if they keep shots to a minimum", "keeping shots to a minimum"),
    "qualityAllowed": ("quality", "if they keep dangerous shots away", "keeping dangerous shots away"),
}


@lru_cache(maxsize=1)
def model():
    return win_model.fit(win_model.pregame(win_model.team_games(FULL_SEASONS)))


def team_ids(season: int) -> dict[str, int]:
    out = {}
    for s in (season - 1, season):
        g = pl.read_parquet(TABLES / str(s) / "games.parquet")
        out |= {**dict(zip(g["home"], g["home_id"])), **dict(zip(g["away"], g["away_id"]))}
    return out


def morning(season: int, games: list[dict]) -> dict[int, dict]:
    """Each game's home win chance as of the morning of its date, and how each input moved it. `games` are schedule
    rows (id, date, home, away); only games from earlier days feed the ratings, so the figure is the same whether it
    is worked out the morning of the game or after it."""
    ids = team_ids(season)
    abbr = {v: k for k, v in ids.items()}
    played = win_model.team_games(FULL_SEASONS + [season])
    m, out = model(), {}
    try:  # who each team has been dressing: a finished game's own previous lineup, otherwise the latest one
        done = win_model.lineups([season]).select("game_id", "team_id", pl.col("roster").alias("r"))
        upcoming = win_model.next_rosters([season])
        who = _who(season)
    except Exception as e:  # no player ratings yet: chances without lineups
        print(f"lineups unavailable for the morning figure: {e!r}")
        done, upcoming, who = None, None, {}
    for day in sorted({g["date"] for g in games}):
        today = [g for g in games if g["date"] == day and g["home"] in ids and g["away"] in ids]
        if not today:
            continue
        rows = pl.DataFrame([{"game_id": g["id"], "season": season, "date": day, "home_id": ids[g["home"]], "away_id": ids[g["away"]],
                              "home_score": 0, "away_score": 0, "h_xgd": 0.0, "a_xgd": 0.0} for g in today], schema=played.schema)
        df = win_model.pregame(pl.concat([played.filter(pl.col("date") < day), rows]))
        df = df.filter(pl.col("game_id").is_in([g["id"] for g in today]))
        if upcoming is not None:
            df = _with_rosters(df, done, upcoming)
        for r, p in zip(df.iter_rows(named=True), win_model.predict(m, df)):
            out[r["game_id"]] = {"p_home": float(p), "steps": win_model.explain(m, r)}
            if upcoming is not None and done.filter(pl.col("game_id") == r["game_id"]).is_empty():
                out[r["game_id"]]["lineups"] = {abbr[t]: who[t] for t in (r["home_id"], r["away_id"]) if t in who and t in abbr}
    return out


SURE_MISSED = 3  # games in a row missed, with nothing reported, before a preview says a team "will be without" him
KEY_PLAYER = 0.04  # expected goals a game a missing or returning skater adds to his team's rating to be named


def _who(season: int) -> dict[int, dict]:
    """Per team id, for its next game: the most valuable skater it will be without (still with the club, but out or
    not dressing) and the one news says is coming back, as last names, if either is worth naming."""
    path = TABLES / str(season) / "availability.parquet"
    if not path.exists():
        return {}
    av = pl.read_parquet(path)
    av = av.filter(pl.col("date") == av["date"].max())
    out_now = {(r["team"], r["player_id"]): r for r in av.filter(pl.col("status").is_in(["injured", "suspended", "personal", "scratched", "off_roster"])).iter_rows(named=True)}
    names = {}
    for s in (season - 1, season):
        f = TABLES / str(s) / "players.parquet"
        if f.exists():
            names |= dict(pl.read_parquet(f).select("player_id", "last").iter_rows())
    abbr = {v: k for k, v in team_ids(season).items()}
    from pipeline.metrics import relevancy
    stars = relevancy.standouts(season)
    out = {}
    for tid, u in win_model.next_lineups([season]).items():
        team = abbr.get(tid)
        # A star out is named first, even one the rating has stopped counting on (out a long time): "will be without
        # Hagel" with Kucherov out read as if we didn't know who was missing (outside notes, Dec 5)
        star_out = sorted((p for p in stars if (team, p) in out_now), key=lambda p: stars[p] != "franchise")
        without = star_out + [p for p, v in u["missing"] if v >= KEY_PLAYER and (team, p) in out_now and p not in star_out]
        back = [p for p, v in u["back"] if v >= KEY_PLAYER and p in u["in"]]
        # each candidate in order, so a preview can pass over one NHL.com projects to dress (`notes`, `expected`)
        cands = [{"id": int(p), "name": names.get(p), "maybe": out_now[(team, p)].get("report_status") == "day",  # day to day: he may still play
                  # "will be without" needs a report or a run of missed games (eye test, 2026-10-13: five of 43 named
                  # players who played); otherwise only that he missed their last game
                  "sure": out_now[(team, p)].get("status") in ("injured", "suspended", "personal") or (out_now[(team, p)].get("games_missed") or 0) >= SURE_MISSED}
                 for p in without if names.get(p)]
        first = cands[0] if cands else {}
        out[tid] = {"without": first.get("name"), "back": names.get(back[0]) if back else None,
                    "maybe": first.get("maybe", False), "sure": first.get("sure", False), "cands": cands}
    return out


def _with_rosters(df: pl.DataFrame, done: pl.DataFrame, upcoming: dict[int, float]) -> pl.DataFrame:
    """Adds the `roster` term (home minus away): from the games table for games already played, so the figure is
    the same as it was that morning, and from each team's latest lineup for games still to come."""
    known = {(g, t): r for g, t, r in done.iter_rows()}
    side = lambda g, t: known.get((g, t), upcoming.get(t, 0.0))
    return df.with_columns(roster=pl.Series([side(g, h) - side(g, a) for g, h, a in df.select("game_id", "home_id", "away_id").iter_rows()],
                                            dtype=pl.Float64))


CLOSE = (45, 55)  # the reveal calls a game "close to even" only inside this range (user, 2026-10-11: "a little closer")


def _a(pct: int) -> str:
    """"a 72%", but "an 83%", "an 18%", "an 8%"."""
    return f"{'an' if pct in (8, 11, 18) or 80 <= pct <= 89 else 'a'} {pct}%"


def _pick(pool: list[str], *key) -> str:
    from pipeline.export import variety
    return variety.pick(pool, *key)  # by a CRC of the key, staying away from the teams' recent previews


def _route(fp: dict, team: str, opp: str) -> tuple[str, str]:
    """The team's best way to win: its trait that most outranks the other team's matching trait."""
    gap = lambda k: fp[team]["dims"][k]["blend"]["pct"] - fp[opp]["dims"][ROUTE[k][0]]["blend"]["pct"]
    k = max((k for k in ROUTE if k in fp[team]["dims"] and ROUTE[k][0] in fp[opp]["dims"]), key=gap)
    return ROUTE[k][1], ROUTE[k][2]


WEAK_COUNTER = 0.5  # reasons for the other side that add up to under half of the main ones are told as "even though"


def _why(steps: list[dict], team: str, opp: str, home: str, places: dict, lineups: dict | None = None,
         nicks: dict | None = None) -> str:
    """Plain reasons, from the model's own breakdown: the reasons that help one side first (biggest first, Sora
    2026-10-12: chance control matters more than home ice), then the ones that help the other. Clauses about the same
    team share its name once. When the two are even at out-chancing opponents, that is said first on its own.
    `lineups` (by team abbreviation) names a key skater a side will be without or gets back; `nicks` gives "the Jets"
    for a team already named by its place earlier in the same sentence.

    Sentence rules (Sora, 2026-10-15, after "Even though Winnipeg has home-ice advantage, Carolina has been
    out-chancing ..., while Winnipeg may be without Morrissey"): one contrast word per sentence ("even though", "but",
    "while" or "though", never two), so two reasons pointing the same way are joined with "and" whenever the sentence
    already has a contrast; "while" only joins two teams' reasons in a sentence of their own (Sora, 2026-10-12: a bare
    "and" there read as if the two were connected). A team is named by its place once a sentence; after that it is
    "they" right after its own clause, else its nickname."""
    s = {x["input"]: x["shift"] * (1 if team == home else -1) for x in steps}  # > 0 helps `team`
    other = {team: opp, opp: team}
    nicks = nicks or {}
    facts = []  # (weight, side it helps, subject, singular predicate, plural predicate)
    chances = s.get("xgd", 0.0)
    if abs(chances) >= 0.025:
        wide = " by a wide margin" if abs(chances) >= 0.08 else ""
        side = team if chances > 0 else opp
        facts.append((abs(chances), side, side, f"has been out-chancing opponents{wide} lately",
                      f"have been out-chancing opponents{wide} lately"))
    roster = abs(s.get("roster", 0.0)) or 0.01
    for side in (team, opp):
        lu = (lineups or {}).get(side) or {}
        if lu.get("without"):
            if lu.get("maybe"):
                pred = pred_p = f"may be without {lu['without']}"
            elif lu.get("sure", True):
                pred = pred_p = f"will be without {lu['without']}"
            else:
                pred, pred_p = f"played without {lu['without']} last game", f"played without {lu['without']} last game"
            facts.append((roster, other[side], side, pred, pred_p))
        if lu.get("back"):
            facts.append((roster, side, side, f"gets {lu['back']} back", f"get {lu['back']} back"))
    if abs(s.get("b2b", 0.0)) >= 0.005:
        tired = opp if s["b2b"] > 0 else team
        facts.append((abs(s["b2b"]), other[tired], tired, "is on the second night of a back-to-back",
                      "are on the second night of a back-to-back"))
    facts.append((abs(s.get("home", 0.0)), home, home, "has home-ice advantage", "have home-ice advantage"))
    facts.sort(key=lambda f: -f[0])
    first = facts[0][1]
    groups = [[f for f in facts if f[1] == first], [f for f in facts if f[1] != first]]
    for g in groups:  # one team's clauses stay together, in the order of that team's biggest
        lead = {}
        for f in g:
            lead.setdefault(f[2], len(lead))
        g.sort(key=lambda f: lead[f[2]])

    def clauses(group: list, named: list, joiner: str) -> str:
        """`named` holds the teams already named in this sentence, last subject last (updated in place)."""
        plural = lambda t: places[t].lower().startswith("the ")  # "the Rangers have", not "has"
        parts = []  # one phrase per team: [team, subject, plural, predicates]
        for f in group:
            t = f[2]
            if parts and parts[-1][0] == t:
                parts[-1][3].append(f[4] if parts[-1][2] else f[3])
                continue
            if named and named[-1] == t:
                parts.append([t, "they", True, [f[4]]])  # "..., but they are on the second night"
            elif t in named and nicks.get(t):
                parts.append([t, nicks[t], True, [f[4]]])  # "..., and the Jets may be without Morrissey"
            else:
                parts.append([t, places[t], plural(t), [f[4] if plural(t) else f[3]]])
            named.append(t)
        # a team's own reasons as a list ("has home-ice advantage, gets Ace back and is ..."), never an "and" chain
        say = lambda ps: ps[0] if len(ps) == 1 else ", ".join(ps[:-1]) + " and " + ps[-1]
        out = [f"{p[1]} {say(p[3])}" for p in parts]
        if joiner == " and " and any(len(p[3]) > 1 for p in parts):
            joiner = ", and "  # "Carolina gets Ace back, and Winnipeg may be without Star and is ..."
        return joiner.join(out)

    named = []
    if groups[1] and sum(f[0] for f in groups[1]) < WEAK_COUNTER * sum(f[0] for f in groups[0]):
        # a counterpoint too small to stand as an equal (Sora, 2026-10-12): "Even though Chicago has home-ice advantage, ..."
        counter = clauses(groups[1], named, " and ")
        named.append(None)  # a new clause: "they" would point back across the comma
        # one team's reasons stay in the "even though" sentence; another team's reasons for the same side get a
        # sentence of their own, since "Even though A, B has X and Y, and C is Z" chains two "and"s under one contrast
        # (the house rule of 2026-10-15, caught by the self-check of 2026-10-30)
        main = [f for f in groups[0] if f[2] == groups[0][0][2]]
        rest = [f for f in groups[0] if f[2] != groups[0][0][2]]
        text = "even though " + counter + ", " + clauses(main, named, ", and ") + "."
        if rest:
            named = []
            text += " On top of that, " + clauses(rest, named, ", and ") + "."
    elif not groups[1]:
        text = clauses(groups[0], named, ", while ") + "."
    elif len({f[2] for f in groups[0]}) == 1:
        text = clauses(groups[0], named, ", while ") + ", but " + clauses(groups[1], named, ", and ") + "."
    else:  # both teams already in the first sentence: the other side gets a sentence of its own
        text = clauses(groups[0], named, ", while ") + ". "
        named = []
        more = clauses(groups[1], named, ", and ")
        text += (more[0].upper() + more[1:] + ", though.") if len({f[2] for f in groups[1]}) == 1 else f"Then again, {more}."
    text = text[0].upper() + text[1:]
    if abs(chances) < 0.025:
        text = "The two have been about even at out-chancing opponents lately. " + text
    return text


def _join(why: str, caveat: str) -> str:
    """The reasons, then the verdict, as separate sentences."""
    return f"{why} {caveat}"


_PLURAL = {"has": "have", "is": "are", "faces": "face", "starts": "start", "gets": "get"}


def _agree(text: str) -> str:
    """"NY Rangers" reads badly as a place, so the New York teams go by nickname, and nicknames are plural."""
    text = re.sub(r"\b([Tt]he (?:Rangers|Islanders)) (has|is|faces|starts|gets)\b", lambda m: f"{m[1]} {_PLURAL[m[2]]}", text)
    text = re.sub(r"(Rangers|Islanders)’s\b", r"\1’", text)
    return text[0].upper() + text[1:]


def _in_goal(caveat: str, goalie: str | None) -> str:
    """"a big night in goal" names the team's projected starter when there is one (Sora, 2026-10-15)."""
    if not goalie:
        return caveat
    return caveat.replace("a big night in goal", f"a big night from {goalie}").replace("a goalie who steals the show", f"{goalie} stealing the show")


def _expected(lu: dict, expected: set | None) -> dict:
    """A side's lineup news without anyone NHL.com's game-day preview projects to dress: "Boston will be without
    Pastrňák" while he was in NHL.com's lineup and off our Out item (DET at BOS, outside notes Dec 5). The next
    missing player takes his place, if there is one."""
    if not expected or not lu.get("cands"):
        return lu
    left = [c for c in lu["cands"] if c["id"] not in expected]
    if len(left) == len(lu["cands"]):
        return lu
    first = left[0] if left else {}
    return {**lu, "without": first.get("name"), "maybe": first.get("maybe", False), "sure": first.get("sure", False), "cands": left}


def notes(gid: int, away: str, home: str, chance: dict, fp: dict, places: dict, goalies: dict | None = None,
          expected: set | None = None) -> dict[str, dict]:
    """The pre-game note for each team. Holds words only, never the chance itself. `goalies` gives each team's
    projected starter by name, where we have one; `expected` holds the players NHL.com projects to dress."""
    from pipeline.export.previews import team_words
    raw_places, places = places, {t: "the " + p[3:] if p.startswith("NY ") else p for t, p in places.items()}
    out = {}
    lineups = {t: _expected(lu, expected) for t, lu in (chance.get("lineups") or {}).items()}
    nicks = {t: team_words(t, raw_places, "X")["X"] for t in (away, home)}
    for team, opp in ((home, away), (away, home)):
        p = chance["p_home"] if team == home else 1 - chance["p_home"]
        _, heads, caveats = next(b for b in BANDS if p < b[0])
        how, how_bare = _route(fp, team, opp)
        how_o, how_o_bare = _route(fp, opp, team)
        w = {**team_words(team, raw_places, "T"), **team_words(opp, raw_places, "O"), "how": how, "how_bare": how_bare, "how_o": how_o, "how_o_bare": how_o_bare}
        out[team] = {"head": _agree(_pick(heads, gid, team, "head").format(**w)),
                     "body": _agree(_join(_why(chance["steps"], team, opp, home, places, lineups, nicks), _agree(_in_goal(_pick(caveats, gid, team, "caveat").format(**w), (goalies or {}).get(team)))))}
    return out


def reveal(season: int, final: list[dict], places: dict) -> dict[int, dict]:
    """After the game: the chance we gave each team that morning and at puck drop (with tonight's lineup), how each
    input moved it, and a sentence for each team's side."""
    ids = team_ids(season)
    say = wording.places(places)
    m = model()
    df = win_model.pregame(win_model.team_games(FULL_SEASONS + [season])).filter(pl.col("season") == season)
    try:
        df = win_model.with_lineups(df, win_model.lineups([season]))
    except Exception:  # no player ratings to value lineups with: show the morning figure only
        df = df.with_columns(lineup=pl.lit(None, pl.Float64))
    rows = {r["game_id"]: r for r in df.iter_rows(named=True)}
    named = _named_changes(season)
    morning_p = dict(zip(df["game_id"], win_model.predict(m, df)))
    puck = dict(zip(df["game_id"], win_model.predict(m, df.with_columns(pl.col("lineup").fill_null(0.0)), puck_drop=True)))
    out = {}
    for g in final:
        r = rows.get(g["id"])
        if r is None or g["home"] not in ids:
            continue
        has_lineup = r.get("lineup") is not None
        steps = win_model.explain(m, r if has_lineup else {**r, "lineup": None})
        ph = float(morning_p[g["id"]])
        home_won = g["hs"] > g["as"]
        sides = {}
        for team, opp, p, won in ((g["home"], g["away"], ph, home_won), (g["away"], g["home"], 1 - ph, not home_won)):
            pct, T, O = round(100 * p), say[team], say[opp]
            # bands on the shown figure, so "60%" is never also "close to even"; 45-55% is a coin flip, 40-44% and 56-59%
            # a lean, under 40% or 60%+ a clear call
            if won:  # the team is named once a sentence (Sora, 2026-10-15)
                head = (f"We gave {T} only {_a(pct)} chance, and they proved us wrong." if pct < 40 else
                        f"We had {T} as slight underdogs ({pct}%), and they pulled it off." if pct < CLOSE[0] else
                        f"We had this close to even ({pct}% for {T}), and they came through." if pct <= CLOSE[1] else
                        f"We leaned {T}’s way ({pct}%), and they came through." if pct < 60 else
                        f"We gave {T} {_a(pct)} chance, and they delivered.")
            else:
                head = (f"We gave {T} only {_a(pct)} chance, and it went the way we feared." if pct < 40 else
                        f"We had {T} as slight underdogs ({pct}%), and it went {O}’s way." if pct < CLOSE[0] else
                        f"We had this close to even ({pct}% for {T}), and it went {O}’s way." if pct <= CLOSE[1] else
                        f"We leaned {T}’s way ({pct}%), but {O} had other ideas." if pct < 60 else
                        f"We gave {T} {_a(pct)} chance, but {O} had other ideas.")
            sides[team] = {"head": wording.tidy(head), "chance": pct}
        out[g["id"]] = {"p_home": round(ph, 4), "p_home_puck": round(float(puck[g["id"]]), 4) if has_lineup else None,
                        "steps": [{**s, "shift": round(s["shift"], 4)} for s in steps], "sides": sides,
                        # What each step was made of, per team, so the page can say what every adjustment was for.
                        "inputs": {t: {"xgd": round(r[f"{k}_xgd"], 2), "b2b": int(r[f"{k}_b2b"]),
                                       **{c: round(r[f"{k}_{c}"], 3) for c in ("roster", "lineup") if r.get(f"{k}_{c}") is not None}}
                                   for t, k in ((g["home"], "h"), (g["away"], "a"))},
                        "players": {t: named(g["id"], t, g["date"]) for t in (g["home"], g["away"])}}
    return out


NAMED = 0.03  # expected goals a game a skater's absence or late change must be worth to be named after the game
BIG = 0.06  # ... and to be called a big loss (about the top tenth of absences)


def _named_changes(season: int):
    """For the post-game reveal: which skaters the lineup steps were about, valued with the same player ratings that
    moved the chance. `missing`: usual players the morning lineup was without (still with the club: dressed for it this
    season or on its roster that day); `out` / `in`: who sat out or came in after the morning. Most valuable first."""
    try:
        who = win_model.lineup_names([season])
    except Exception:
        return lambda gid, team, day: None
    names: dict[int, str] = {}
    for s in (season - 1, season):
        f = TABLES / str(s) / "players.parquet"
        if f.exists():
            names |= {q: f"{a} {b}" for q, a, b in pl.read_parquet(f).select("player_id", "first", "last").unique("player_id", keep="last").iter_rows()}
    path = TABLES / str(season) / "availability.parquet"
    held = set()
    if path.exists():
        av = pl.read_parquet(path).filter(pl.col("status") != "no_club")
        names |= {q: f"{a} {b}" for q, a, b in av.select("player_id", "first", "last").unique("player_id").iter_rows() if q not in names}
        held = set(av.select("date", "team", "player_id").iter_rows())
    ids = team_ids(season)
    from pipeline.metrics import relevancy
    f = TABLES / str(season) / "player_game.parquet"
    dressed = set(pl.read_parquet(f).select("game_id", "team_id", "player_id").iter_rows()) if f.exists() else set()

    def one(gid: int, team: str, day: str):
        w = who.get((gid, ids.get(team)))
        if not w:
            return None
        pick = lambda xs: [{"id": int(q), "name": names[q], "xg": round(float(v), 3), "big": bool(v >= BIG)}
                           for q, v, *_ in xs if v >= NAMED and q in names][:3]
        missing = [x for x in w["missing"] if x[2] or (day, team, x[0]) in held]
        res = {"missing": pick(missing), "out": pick(w["late_out"]), "in": pick(w["late_in"])}
        # Stars who missed the game but were not named above: the rating had stopped counting on them ("priced", out
        # a long time, or never seen with this club) or his usual night is worth little by the ratings ("small").
        # Readers still want to hear he was out.
        shown = {x["id"] for k in res for x in res[k]}
        stars = relevancy.standouts(season, day)  # the stars as of that morning, not as we know them now
        res["stars"] = [{"id": int(q), "name": names[q], "why": "small" if w["worth"].get(q, NAMED) < NAMED else "priced"} for q in stars
                        if q not in shown and q in names and (day, team, q) in held and (gid, ids.get(team), q) not in dressed][:2]
        return res
    return one
