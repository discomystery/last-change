"""Plain-English intros for team and player pages.

A few sentences at the top of each page, numbers-light, saying who a team or player is by our numbers, whether they
are good, whether they have been good, and (for players) where they have played and any storylines for the next game:
a first game back against a former team, a run of points against the next opponent, a career record against them.

Everything is rule-based from data we already hold or fetch (NHL career game logs in `ingest/careers.py`). Wording
follows the site's voice: teams are "they" with nicknames, no numbers in the first sentence, ranks in words.
"""
from __future__ import annotations

import json
import zlib
from datetime import date

import polars as pl

from pipeline.export.grammar import and_list as _and, cap as _cap, ordinal as _ordinal
from pipeline.config import CURRENT_SEASON, PLAYOFFS, REGULAR, SITE_DATA, TABLES
from pipeline.ingest import history
from pipeline.export import absences, wording
from pipeline.metrics import adjust

HISTORY = 4  # seasons of team history to describe (we hold full tables from 2022-23)


# ---------------------------------------------------------------- helpers

def _pick(pool: list[str], *key) -> str:
    """Stable choice from a wording pool (same text every run, varied across teams and players)."""
    return pool[zlib.crc32("|".join(map(str, key)).encode()) % len(pool)]


WORDS = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve"]


def _num(n: int) -> str:
    return WORDS[n] if 0 <= n < len(WORDS) else str(n)


def _teams() -> dict[str, dict]:
    return {t["abbr"]: t for t in json.loads((SITE_DATA / "teams.json").read_text())}


def _nick(t: dict) -> str:
    return t.get("nick") or t["place"]


def _the(t: dict) -> str:
    return f"the {_nick(t)}"


def _poss(t: dict) -> str:
    """"Carolina's", but "the Rangers'" for the two New York clubs (a place like "NY Rangers" reads badly)."""
    if t["place"].startswith("NY "):
        return f"the {_nick(t)}\u2019"
    return f"{t['place']}\u2019s"


def _for(t: dict) -> str:
    """"for Columbus", but "for the Rangers" for the two New York clubs."""
    return _the(t) if t["place"].startswith("NY ") else t["place"]


def _in(t: dict) -> str:
    """"in Columbus", "in New York", "on Long Island": where the club plays, never the team's name."""
    return wording.at(t["place"])


# ---------------------------------------------------------------- team history

def _results(season: int) -> pl.DataFrame:
    """One row per team per game: points earned, goals, regular season or playoffs."""
    g = pl.read_parquet(TABLES / str(season) / "games.parquet").filter(pl.col("state").is_in(["OFF", "FINAL"]))
    rows = []
    for r in g.iter_rows(named=True):
        extra = r["last_period"] in ("OT", "SO")
        for side, other in (("home", "away"), ("away", "home")):
            gf, ga = r[f"{side}_score"], r[f"{other}_score"]
            rows.append({"game_id": r["game_id"], "date": r["date"], "type": r["game_type"], "team": r[side], "opp": r[other],
                         "home": side == "home", "gf": gf, "ga": ga, "win": gf > ga, "otl": gf < ga and extra})
    return pl.DataFrame(rows)


def _playoff_round(res: pl.DataFrame, team: str) -> int:
    """0 = missed, 1-4 = the round they went out in, 5 = won the Cup."""
    p = res.filter((pl.col("type") == PLAYOFFS) & (pl.col("team") == team))
    if p.is_empty():
        return 0
    last = p.sort("game_id")[-1]
    rnd = int(str(last["game_id"][0])[-3])
    series = p.filter(pl.col("game_id").cast(pl.Utf8).str.slice(0, 9) == str(last["game_id"][0])[:9])
    return 5 if rnd == 4 and series["win"].sum() == 4 else rnd


def team_history(seasons: list[int]) -> dict[str, list[dict]]:
    """Per team, per past season: points rank, points share, playoff result."""
    out: dict[str, list[dict]] = {}
    for s in seasons:
        res = _results(s)
        reg = res.filter(pl.col("type") == REGULAR).group_by("team").agg(
            gp=pl.len(), pts=(2 * pl.col("win").cast(pl.Int32) + pl.col("otl").cast(pl.Int32)).sum(),
            gd=(pl.col("gf") - pl.col("ga")).sum()).sort(["pts", "gd"], descending=True).with_row_index("rank", offset=1)
        for r in reg.iter_rows(named=True):
            out.setdefault(r["team"], []).append({"season": s, "rank": r["rank"], "pts": r["pts"], "gp": r["gp"],
                                                  "playoffs": _playoff_round(res, r["team"])})
    return out


def xg_share(season: int) -> dict[str, dict]:
    """5v5 score-and-venue adjusted xG share this season, per team, plus games with the better of the chances."""
    tg = pl.read_parquet(TABLES / str(season) / "team_game.parquet").filter(pl.col("strength") == "5v5")
    t = adjust.apply(tg, adjust.weights())
    games = pl.read_parquet(TABLES / str(season) / "games.parquet").filter(pl.col("game_type") == REGULAR)
    abbr = dict(zip(games["home_id"], games["home"])) | dict(zip(games["away_id"], games["away"]))
    per = t.filter(pl.col("game_id").is_in(games["game_id"].to_list())).group_by("game_id", "team_id").agg(
        pl.col("xgf_adj").sum(), pl.col("xga_adj").sum())
    tot = per.group_by("team_id").agg(pl.col("xgf_adj").sum(), pl.col("xga_adj").sum(), gp=pl.len(),
                                      better=(pl.col("xgf_adj") > pl.col("xga_adj")).sum())
    tot = tot.with_columns(share=pl.col("xgf_adj") / (pl.col("xgf_adj") + pl.col("xga_adj"))).sort("share", descending=True).with_row_index("rank", offset=1)
    return {abbr[r["team_id"]]: {"share": r["share"], "rank": r["rank"], "gp": r["gp"], "better": r["better"]} for r in tot.iter_rows(named=True)}


# ---------------------------------------------------------------- team identity

# How a fingerprint extreme reads in a sentence: (top-of-league phrase, bottom-of-league phrase). Verb phrases after
# "The Hurricanes ...". None = that end says nothing interesting (e.g. low "second chances").
STYLE = {
    "volume": ("fire from everywhere", "pick their spots rather than pile up shots"),
    "quality": ("get to the dangerous chances", "settle for a lot of hopeful shots"),
    "rebounds": ("crash the net for second chances", None),
    "turnover": ("pounce on turnovers", None),
    "dShots": ("send their defensemen in to shoot", "leave most of the shooting to the forwards"),
    "inClose": ("get right to the net", "shoot from distance"),
    "shotsThrough": ("find a way to get their shots past the blockers", "get a lot of their shots blocked"),
    "suppression": ("give up very few shots", "let the other team shoot a lot"),
    "qualityAllowed": ("keep the other team to hopeful shots", "give up dangerous chances"),
    "breakdowns": ("rarely get burned after losing the puck", "get caught after turnovers too often"),
    "longShifts": ("rarely get stuck out on long shifts", "get pinned in their own end on long shifts"),
    "blocking": ("get in front of a lot of shots", "rarely block shots"),
    "pointAllowed": ("collapse around the net and give up the point", "push out to take away the point shot"),
    "icing": (None, "ice the puck a lot to get out of trouble"),
    "pace": ("play fast, wide-open games", "grind games down"),
    "forecheck": ("hound the puck in the other team’s end", "sit back rather than forecheck"),
    "physical": ("hit everything that moves", "play a finesse game"),
    "rough": ("get into a lot of chippy games", "keep things calm after the whistle"),
    "depth": ("roll all four lines", "lean hard on their top players"),
}
# Two traits that read better as one thought: (trait, end, trait, end) -> phrase.
PAIRS = {
    ("volume", "hi", "quality", "lo"): "fire from everywhere, though a lot of it is hopeful",
    ("volume", "lo", "quality", "hi"): "pick their spots, but get to the dangerous chances when they shoot",
    ("suppression", "hi", "qualityAllowed", "lo"): "give up very few shots, though the ones they allow are dangerous",
    ("suppression", "lo", "qualityAllowed", "hi"): "let the other team shoot, but mostly hopeful shots",
    ("volume", "hi", "suppression", "hi"): "spend most of the night in the other team’s end",
    ("volume", "lo", "suppression", "lo"): "spend a lot of the night in their own end",
}
# Special teams, goaltending and discipline: a clause of their own, (good, bad).
EXTRA = {
    "pp": ("their power play is lethal", "their power play has no bite"),
    "pk": ("their penalty kill is airtight", "their penalty kill leaks"),
    "goalie": ("their goaltending has been stealing games", "their goaltending has let them down"),
    "powerKill": ("they create chances even when shorthanded", None),
    "discipline": ("they stay out of the box", "they spend a lot of time in the box"),
}
OPPOSED = [{"volume", "pace"}, {"suppression", "pace"}, {"quality", "inClose"}, {"forecheck", "physical"}]


def _extremes(fp: dict, keys, cut: int) -> list[tuple[str, str, int]]:
    """(trait, "hi"/"lo", distance from the middle) for traits at or beyond the cut, most extreme first."""
    out = []
    for k in keys:
        e = (fp["dims"].get(k) or {}).get("blend")
        if e and e["pct"] >= 100 - cut:
            out.append((k, "hi", e["pct"] - 50))
        elif e and e["pct"] <= cut:
            out.append((k, "lo", 50 - e["pct"]))
    return sorted(out, key=lambda x: -x[2])


def team_style(fp: dict) -> tuple[list[str], list[str]]:
    """Phrases for the team's two most extreme 5-on-5 traits (pairs read as one thought), and the clauses for special
    teams and goaltending at the far ends. Returns (phrases, trait keys used)."""
    eleven = bool((fp.get("lineup") or {}).get("habit"))  # 11 forwards most nights: depth is a choice, not a ranking
    ext = [(k, end, d) for k, end, d in _extremes(fp, STYLE, 20) if STYLE[k][0 if end == "hi" else 1] and not (eleven and k == "depth")]
    phrases, used = [], []
    for k, end, _ in ext:
        if k in used or any({k, u} <= pair for u in used for pair in OPPOSED):
            continue
        pair = next(((k2, e2) for k2, e2, _ in ext if k2 not in used and k2 != k
                     and ((k, end, k2, e2) in PAIRS or (k2, e2, k, end) in PAIRS)), None)
        if pair:
            phrases.append(PAIRS.get((k, end, *pair)) or PAIRS[(*pair, k, end)])
            used += [k, pair[0]]
        else:
            phrases.append(STYLE[k][0 if end == "hi" else 1])
            used.append(k)
        if len(phrases) == 2:
            break
    if eleven and len(phrases) < 2:
        phrases.append("dress eleven forwards and seven defensemen")
        used.append("depth")
    return phrases, used


def team_extras(fp: dict) -> list[tuple[str, str]]:
    """Special teams, goaltending and discipline at the far ends: (trait, "hi"/"lo"), at most two."""
    return [(k, end) for k, end, _ in _extremes(fp, EXTRA, 15) if EXTRA[k][0 if end == "hi" else 1]][:2]


def _record(t: dict) -> str:
    return f"{t['w']}-{t['l']}-{t['otl']}"


def _run_streak(recent: list[dict]) -> tuple[int, bool]:
    """Current run of wins or losses: (games, won)."""
    if not recent:
        return 0, False
    won = recent[-1]["win"]
    n = 0
    for r in reversed(recent):
        if r["win"] != won:
            break
        n += 1
    return n, won


# Voice (user, 2026-10-10: the first drafts read "stiff"): written the way a fan would tell a friend about a team.
# Lead with a verdict that ties the past to the present, then whether the play backs up the record, then how they
# play, then special teams. Vary the openings; no two sentences start the same way.
def team_intro(abbr: str, t: dict, fp: dict, xg: dict, hist: list[dict], recent: list[dict], full: list[dict] | None = None,
               absent: str | None = None) -> dict:
    """`full` is the franchise's NHL history since 1997-98 (ingest/history.py); droughts and playoff runs are counted
    over it when it is there, so a ten-year drought is not told as four."""
    X, nick = _the(t), _nick(t)
    key = (abbr,)
    past = sorted(hist, key=lambda h: h["season"])[-HISTORY:]
    last = past[-1] if past else None
    made = sum(1 for h in past if h["playoffs"])
    longer = sorted(full, key=lambda h: h["season"]) if full and len(full) >= len(past) else past
    dry = running = 0
    for h in reversed(longer):
        if h["playoffs"]:
            break
        dry += 1
    for h in reversed(longer):
        if not h["playoffs"]:
            break
        running += 1
    gp, x = t["gp"], xg.get(abbr)
    pts_pct = t["pts"] / (2 * gp) if gp else 0.5
    rec = "good" if pts_pct >= 0.6 else "bad" if pts_pct < 0.45 else "even"
    play = None if not x else "good" if x["share"] >= 0.53 else "bad" if x["share"] <= 0.47 else "even"
    run, won = _run_streak(recent)
    record = _record(t)
    out = []

    # 1. The hook: last season and this one in a breath.
    if not gp:
        hook = f"{_cap(X)} haven’t played yet this season."
    elif last and last["playoffs"] == 5:
        hook = {"good": f"The defending champs are picking up right where they left off, {record} out of the gate.",
                "even": f"The defending champs have had a so-so start at {record}.",
                "bad": f"Life as defending champs has started slowly: they’re {record}."}[rec]
    elif last and last["playoffs"] == 4:
        hook = {"good": f"Last spring’s runners-up look hungry: they’re {record}.",
                "even": f"Last spring’s runners-up are {record}, still finding their feet.",
                "bad": f"There’s no Final hangover quite like this one: last spring’s runners-up are {record}."}[rec]
    elif dry >= 3:
        hook = {"good": f"Could this be the year? {_cap(X)} haven’t made the playoffs in {_num(dry)} seasons, but they’re {record} so far.",
                "even": f"{_cap(X)} are {record}, still looking for their first playoff spot in {_num(dry)} seasons.",
                "bad": f"The rebuild grinds on {_in(t)}: no playoffs in {_num(dry)} seasons, and a {record} start."}[rec]
    elif last and not last["playoffs"] and made:
        hook = {"good": f"After missing the playoffs last spring, {X} have bounced back to {record}.",
                "even": f"After missing the playoffs last spring, {X} are {record}.",
                "bad": f"Last season was one to forget {_in(t)}, and this one hasn’t started much better: they’re {record}."}[rec]
    elif made == len(past) and past:
        hook = {"good": _pick([f"Same old {nick}: {record}, and in the mix again.", f"{_cap(X)} are {record}, which is what we’ve come to expect."], *key),
                "even": f"{_cap(X)}, playoff regulars, are {record} so far.",
                "bad": f"{_cap(X)} have made the playoffs {_num(max(running, len(past)))} years running, but they’re {record} this time."}[rec]
    else:
        hook = f"{_cap(X)} are {record} so far."
    if run >= 3 and gp:
        hook = hook[:-1] + f", {'winners' if won else 'losers'} of {_num(run)} straight."
    out.append(hook)

    # 2. Does the play back it up?
    if x and gp:
        n, k = x["gp"], x["better"]
        most = "most" if k * 2 > n else "half" if k * 2 == n else "few"
        say = {
            ("good", "good"): _pick(["And it’s no mirage: they’ve had the better of the chances in {c}.", "They’ve earned it, too, with the better of the chances in {c}."], *key, "g").format(c=f"all {_num(n)} games" if k == n else f"{_num(k)} of their {_num(n)} games"),
            ("good", "even"): "The play has been closer than the record, though.",
            ("good", "bad"): "Don’t get too comfortable, though: they’ve been outchanced in most of those games, and that tends to catch up with a team.",
            ("even", "good"): "They’ve played better than that record, too, winning the battle for chances more often than not.",
            ("even", "even"): "That’s about how they’ve played, too: some nights on top, some not.",
            ("even", "bad"): "If anything the record is kind: they’ve been outchanced more often than not.",
            ("bad", "good"): "The results haven’t come yet, but they’ve had the better of the chances most nights, so don’t write them off.",
            ("bad", "even"): "They’ve played better than that, though, so a bit of luck could turn it around.",
            ("bad", "bad"): "And honestly, they haven’t played much better than that.",
        }[(rec, play)]
        if most == "few" and play == "bad" and rec != "bad" and k == 0:
            say = say.replace("in most of those games", "in every one of those games")
        if gp < 10 and "though" not in say and "write them off" not in say:
            say += " " + _pick(["Early days, of course.", "It’s early, mind you.", "Small sample, sure."], *key, "early")
        out.append(say)

    # 2b. Regulars missing, only when the league rank stands out (absences.py; Sora, 2026-10-19).
    if absent and gp:
        out.append(absent)

    # 3. How they play.
    phrases, used = team_style(fp)
    if phrases:
        frame = _pick(["Expect them to {p}.", "Night to night, they {p}.", "On the ice, they {p}.", "Their game? They {p}."], *key, "style")
        out.append(frame.format(p=_and(phrases)))
    else:
        out.append("Stylewise there’s nothing extreme about them: a middle-of-the-road team in almost every way.")

    # 4. Special teams and goaltending, only at the far ends.
    ext = team_extras(fp)
    if ext:
        cl = [EXTRA[k][0 if end == "hi" else 1] for k, end in ext]
        if "rough" in used and fp["dims"]["rough"]["blend"]["pct"] >= 50 and ("discipline", "hi") in ext:
            # "Chippy games" beside "they stay out of the box" reads like a contradiction (Sora, 2026-10-12): both are true
            # because the other team usually goes to the box at the same whistle, which creates no power play.
            cl[ext.index(("discipline", "hi"))] = "apart from the chippy stuff, they’re good at staying out of the box"
        joint = " and " if len({end for _, end in ext}) == 1 else ", but "
        out.append(_cap(joint.join(cl)) + ".")
    return {"team": abbr, "name": t["name"], "text": out, "style": used + [k for k, _ in ext]}


# ---------------------------------------------------------------- players

POS_NOUN = {"C": "center", "L": "winger", "R": "winger", "D": "defenseman"}
LINE_WORD = {"L1": "top", "L2": "second", "L3": "third", "L4": "fourth", "P1": "top", "P2": "second", "P3": "third"}
# Standout skills (blend percentile 85+ among his peers, likely range clear of the middle). Base verbs after "he can"
# would read oddly, so these complete "He ..." in the third person.
SKILL = {
    "offImpact": "tilts the ice when he’s out there",
    "defImpact": "shuts down the other team’s chances",
    "chances": "gets to dangerous scoring chances",
    "shooting": "shoots at every opportunity",
    "finishing": "finishes better than most",
    "playmaking": "sets up a lot of goals",
    "powerPlay": "is a real threat on the power play",
    "ppImpact": "makes the power play better whenever he’s on it",
    "shThreat": "stays dangerous even while killing penalties",
    "hits": "plays a heavy, physical game",
    "blocks": "throws himself in front of shots",
    "takeaways": "picks a lot of pockets",
    "drawsPenalties": "draws a lot of penalties",
    "faceoffs": "wins his draws",
}


def _skills(p: dict) -> list[str]:
    found = []
    for k in SKILL:
        e = (p.get("traits", {}).get(k) or {}).get("blend")
        if e and e.get("ok") and e["pct"] >= 85 and e.get("lo", 0) >= 60:
            found.append((k, e["pct"]))
    if any(k == "ppImpact" for k, _ in found):  # one power-play line is enough
        found = [kv for kv in found if kv[0] != "powerPlay"]
    found.sort(key=lambda kv: -kv[1])
    return [SKILL[k] for k, _ in found[:2]]


def _role(p: dict, teams: dict) -> str | None:
    """"He centers Carolina's second line, plays on the top power-play unit and kills penalties"."""
    role = p.get("role") or {}
    place = _poss(teams.get(p["team"], {"place": p["team"]}))
    line = (role.get("line") or {}).get("label")
    bits = []
    if line in LINE_WORD:
        if p["pos"] == "D":
            bits.append(f"anchors {place} {LINE_WORD[line]} pair" if line == "P1" else f"plays on {place} {LINE_WORD[line]} pair")
        elif p["pos"] == "C":
            bits.append(f"centers {place} {LINE_WORD[line]} line")
        else:
            bits.append(f"plays on {place} {LINE_WORD[line]} line")
    pp = role.get("pp") or {}
    if pp.get("label") == "PP1":
        bits.append("runs the top power play" if pp.get("role") == "Quarterback" else "is on the top power-play unit")
    elif pp.get("label") == "PP2":
        bits.append("is on the second power-play unit")
    pk = (role.get("pk") or {}).get("role")
    if pk in ("starter", "second"):
        bits.append("kills penalties")
    if not bits:
        return None
    if not line:  # no settled line yet: say what he is first
        bits.insert(0, f"is a {POS_NOUN.get(p['pos'], 'player')} for {_for(teams.get(p['team'], {'place': p['team']}))} who")
        s = "He " + bits[0] + " " + _and(bits[1:])
    else:
        s = "He " + _and(bits)
    if role.get("toi_rank") == 1 and role.get("gp", 0) >= 2:
        s += f", and no {teams.get(p['team'], {}).get('nick', '')} {'defenseman' if p['pos'] == 'D' else 'forward'} plays more"
    return s + "."


def _nth(n: int) -> str:
    return ["zeroth", "first", "second", "third", "fourth", "fifth"][n] if n <= 5 else _ordinal(n)


def _usual_ppg(seasons: list[dict]) -> float | None:
    full = _full(seasons)[-3:]
    return sum(x["p"] for x in full) / sum(x["gp"] for x in full) if full else None


def _label(p: dict, ppg: float | None) -> str | None:
    if ppg is None:
        return None
    if p["pos"] == "D":
        return "elite" if ppg >= 0.7 else None
    return "elite" if ppg >= 1.25 else "ppg" if ppg >= 0.95 else None


# Voice (user, 2026-10-10: "stiff"): lead with a hook (his start, a new team, or what he is), then fold role, skills
# and track record into a few varied sentences rather than one fact per line.
def player_intro(p: dict, career: dict | None, teams: dict, next_game: dict | None, today: str,
                 opp_players: list[dict] | None = None) -> dict:
    last = p["last"]
    key = (p["id"],)
    team = teams.get(p["team"], {"place": p["team"], "nick": p["team"]})
    seasons = _nhl_seasons(career["landing"]) if career else []
    games = _games(career["logs"]) if career else []
    stints = _stints(games) if career else []
    full = _full(seasons)
    usual = _usual_ppg(seasons)
    label = _label(p, usual)
    s = (p.get("stats") or {}).get("season") or {}
    gp, pts = s.get("gp", 0), s.get("p", 0)
    cur = [g for g in games if g["type"] == REGULAR and g["gameId"] // 1_000_000 == CURRENT_SEASON]
    gn, _ = _streak(cur, "goals")
    pn, _ = _streak(cur, "points")
    hot = usual is not None and usual >= 0.3 and gp >= 3 and pts / gp >= 1.4 * usual and pts >= 4
    cold = usual is not None and usual >= 0.5 and gp >= 4 and pts / gp <= 0.4 * usual
    new = None
    if len(stints) >= 2 and stints[-1]["team"] == p["team"] and (date.fromisoformat(today) - date.fromisoformat(stints[-1]["first"])).days <= 200:
        prev = stints[-2]
        pt = teams.get(prev["team"], {"place": prev["team"], "nick": prev["team"]})
        new = {"years": _seasons_span(prev["first"], prev["last"]), "place": pt["place"], "nick": _nick(pt)}
    out = []

    # 1. Hook.
    run = f", with goals in {_num(gn)} straight" if gn >= 3 else f", with a point in {_num(pn)} straight" if pn >= 4 else ""
    if p.get("unplayed"):  # with the club but not dressed yet: never say why (the page's status tag does, when NHL.com has)
        out.append(_pick([f"{last} hasn’t played for {_for(team)} yet this season.", f"{last} has yet to play a game this season."], *key, "out"))
    elif new:
        were = f"{_num(new['years'])} seasons with the {new['nick']}" if new["years"] >= 3 else f"a stop {wording.at(new['place'])}"
        if hot:
            out.append(f"{last} has wasted no time {_in(team)}: after {were}, he’s got {pts} points in {_num(gp)} games{run}.")
        else:
            out.append(f"{last} is the new face {_in(team)}, after {were}.")
    elif hot and label == "elite":
        out.append(_pick([f"{last} is doing {last} things again: {pts} points in {_num(gp)} games{run}.",
                          f"Same {last}, different season: {pts} points in {_num(gp)} games{run}."], *key))
    elif hot:
        out.append(f"{last} has come out flying: {pts} points in {_num(gp)} games{run}.")
    elif cold:
        out.append(f"It’s been a quiet start for {last}: {_num(pts)} point{'s' if pts != 1 else ''} in {_num(gp)} games.")
    elif label and len(full) < 3:
        what = "one of the league’s best" if label == "elite" else "a point-a-game player"
        out.append(f"{last} is only in his {_nth(len(full) + 1)} season and already {what}.")
    elif label == "elite":
        out.append(f"{last} is one of the best {'defensemen' if p['pos'] == 'D' else 'players'} in the league, and {_for(team)} know{'' if team['place'].startswith('NY ') else 's'} it.")
    else:
        out.append(None)

    # 2. Role, in one sentence (it becomes the opener if there was no hook).
    role = _role(p, teams)
    if out[0] is None:
        out = [role.replace("He ", f"{last} ", 1) if role else f"{last} is a {POS_NOUN.get(p['pos'], 'player')} for {_for(team)}."]
    elif role:
        out.append(role)

    # 3. What sets him apart.
    sk = _skills(p)
    if sk:
        out.append(_pick(["What sets him apart: he {s}.", "At his best, he {s}.", "His calling card? He {s}.", "Where he shines: he {s}.", "Watch for it: he {s}."], *key, "sk").format(s=_and(sk)))

    # 4. Track record.
    if full:
        lp = full[-1]["p"]
        goals30 = sum(1 for x in full if x["gp"] >= 60 and x["g"] * 82 / x["gp"] >= 30)
        years = len(seasons) - (seasons[-1]["season"] // 10000 == CURRENT_SEASON)
        if label and len(_full(seasons)) >= 3:
            more = f", and he’s scored 30 goals {_num(goals30)} times" if goals30 >= 2 and p["pos"] != "D" else ""
            out.append(_pick(["None of this is new: he had {lp} points last season{m}.", "He’s been doing this for years: {lp} points last season{m}."], *key, "cr").format(lp=lp, m=more))
        elif label:
            out.append(f"He had {lp} points last season.")
        elif lp >= 45 or (p["pos"] == "D" and lp >= 35):
            out.append(f"He had {lp} points last season.")

    cs = conn_smythe(career)
    if cs:
        out.append(cs)

    stories = []
    if career and next_game and not p.get("unplayed"):  # next-game storylines assume he plays
        p = {**p, "draft_team": (career["landing"].get("draftDetails") or {}).get("teamAbbrev")}
        stories = opponent_notes(p, games, stints, next_game["opp"], teams, next_game["date"] == today)
        stories += reunions(stints, games, opp_players or [])
    text = [x.replace("He is ", "He\u2019s ").replace("he is ", "he\u2019s ") for x in out if x]
    return {"id": p["id"], "text": text, "next": stories}


def opponent_notes(p: dict, games: list[dict], stints: list[dict], opp: str, teams: dict, tonight: bool) -> list[str]:
    """Storylines for his next game, against `opp`: a first game back, a run against them, a career record."""
    out = []
    o = teams.get(opp, {"place": opp, "nick": opp})
    O = f"the {_nick(o)}"
    # "tonight" is rewritten in the browser to the visitor's own day ("tomorrow", "on Saturday", "next time out"; Base.astro).
    when = "tonight"
    reg = [g for g in games if g["type"] == REGULAR]
    vs = [g for g in reg if g["opponentAbbrev"] == opp and g["teamAbbrev"] != opp]
    former = [s for s in stints[:-1] if s["team"] == opp]
    if former:
        since = [g for g in vs if g["gameDate"] > former[-1]["last"]]
        spell = sum(_seasons_span(s["first"], s["last"]) for s in former)
        drafted = p.get("draft_team") == opp
        if not since:
            out.append(f"This one’s personal. {p['last']} spent {_num(spell)} season{'s' if spell != 1 else ''} {wording.at(o['place'])}"
                       f"{', the team that drafted him,' if drafted else ''} and faces {O} {when} for the first time since leaving.")
        elif spell >= 2:
            out.append(f"He has a date with his old team {when}: he spent {_num(spell)} season{'s' if spell != 1 else ''} with {O}.")
    if len(vs) >= 3:
        gn, _ = _streak(vs, "goals")
        pn, pts = _streak(vs, "points")
        total = sum(g["points"] for g in vs)
        usual = sum(g["points"] for g in reg) / len(reg)
        if gn >= 3:
            out.append(f"{_cap(O)} know him well: he’s scored in {_num(gn)} straight games against them.")
        elif pn >= 5:
            out.append(_pick([f"{_cap(O)} can’t seem to keep him off the scoresheet: he’s had a point in {_num(pn)} straight games against them, {pts} points in all.",
                              f"He loves seeing {O}: a point in {_num(pn)} straight meetings, {pts} points in that run."], p["id"], opp))
        elif len(vs) >= 10 and usual >= 0.4 and total / len(vs) >= 1.3 * usual:
            out.append(f"He’s always enjoyed playing {O}: {total} points in {len(vs)} career games against them.")
        elif len(vs) >= 10 and usual >= 0.6 and total / len(vs) <= 0.6 * usual:
            out.append(f"{_cap(O)} have had his number over the years: just {total} points in {len(vs)} career games.")
    return out


def reunions(stints: list[dict], games: list[dict], opp_players: list[dict]) -> list[str]:
    """A former long-time teammate (three or more seasons on the same club) on the other side for the first time."""
    for q in opp_players:
        if not q["stints"]:
            continue
        now = q["stints"][-1]
        if any(g["opponentAbbrev"] == now["team"] and g["gameDate"] >= now["first"] for g in games):
            continue  # they have met since he moved
        for a in stints:
            for b in q["stints"][:-1]:
                if a["team"] != b["team"]:
                    continue
                lo, hi = max(a["first"], b["first"]), min(a["last"], b["last"])
                if hi >= lo and _seasons_span(lo, hi) >= 4:
                    return [f"He’ll also see an old friend: {q['name']}, his teammate for {_num(_seasons_span(lo, hi))} seasons, is on the other side for the first time."]
    return []


def conn_smythe(career: dict | None) -> str | None:
    """A sentence for a Conn Smythe winner (Sora, 2026-10-16), named by the spring it was won in."""
    springs = sorted({y // 10000 + 1 for a in ((career or {}).get("landing") or {}).get("awards") or []
                      if "Conn Smythe" in (a.get("trophy") or "") for y in a.get("seasons", [])})
    if not springs:
        return None
    if len(springs) == 1:
        return f"He won the Conn Smythe as the playoffs’ most valuable player in {springs[0]}."
    times = {2: "twice", 3: "three times"}.get(len(springs), f"{len(springs)} times")
    return f"He’s won the Conn Smythe as the playoffs’ most valuable player {times}, in {_and([str(y) for y in springs])}."


def _nhl_seasons(career: dict) -> list[dict]:
    """Regular-season NHL rows from the landing response, merged per season (a traded player has one row per team)."""
    rows: dict[int, dict] = {}
    for s in career.get("seasonTotals", []):
        if s.get("leagueAbbrev") != "NHL" or s.get("gameTypeId") != REGULAR:
            continue
        r = rows.setdefault(s["season"], {"season": s["season"], "gp": 0, "g": 0, "a": 0, "p": 0})
        for k, src in (("gp", "gamesPlayed"), ("g", "goals"), ("a", "assists"), ("p", "points")):
            r[k] += s.get(src) or 0
    return [rows[k] for k in sorted(rows)]


def _games(logs: dict) -> list[dict]:
    """Every NHL game from the career logs, oldest first."""
    out = [{**g, "type": int(key.split("-")[1]) if "-" in key else REGULAR} for key, gl in logs.items() for g in gl]
    return sorted(out, key=lambda g: (g["gameDate"], g["gameId"]))


def _stints(games: list[dict]) -> list[dict]:
    """Spells with each club, in order: team, first and last game date, regular-season games."""
    out: list[dict] = []
    for g in games:
        if out and out[-1]["team"] == g["teamAbbrev"]:
            out[-1]["last"] = g["gameDate"]
            out[-1]["gp"] += g["type"] == REGULAR
        else:
            out.append({"team": g["teamAbbrev"], "first": g["gameDate"], "last": g["gameDate"], "gp": int(g["type"] == REGULAR)})
    return out


def _season_of(d: str) -> int:
    y, m = int(d[:4]), int(d[5:7])
    return y if m >= 8 else y - 1


def _seasons_span(first: str, last: str) -> int:
    return _season_of(last) - _season_of(first) + 1


def _full(seasons: list[dict]) -> list[dict]:
    return [s for s in seasons if s["season"] // 10000 < CURRENT_SEASON and s["gp"] >= 40]




def _streak(games: list[dict], key: str) -> tuple[int, int]:
    """Games in a row (most recent first) with at least one `key`, and the points in that run."""
    n = pts = 0
    for g in reversed(games):
        if g[key] > 0:
            n += 1
            pts += g["points"]
        else:
            break
    return n, pts




# ---------------------------------------------------------------- goalies
# Goalie intros (KJ, 2026-12-28: goalie pages had no text beside the skaters' intros). Same voice: a hook, his place
# in the club's net, his record, what sets him apart, his track record. Figures are this season's (blends are for
# rankings); a style line is said only when the ranking the reader sees agrees under both Seasons settings.
G_SKILL = {  # (high, low) completions of "He ..."; None = not said at that end
    "dsave": ("shuts the door on dangerous chances", None),
    "rebounds": ("smothers his rebounds", None),
    "handles": ("comes out to play the puck more than most goalies", "rarely leaves his net to play the puck"),
    "freeze": ("freezes the puck for a whistle more than most", "keeps the puck moving rather than freezing it"),
    "steady": ("gives his team a chance nearly every night", None),
}
G_ORDER = ["dsave", "handles", "rebounds", "steady", "freeze"]
G_CUT = 85
G_ALONE = 20  # starts this season from which his rankings stand on this season alone (site/src/lib/goalieRate.ts)
G_MIN = 8  # starts this season before a style line is said at all


def _g_pct(g: dict, key: str) -> int | None:
    """His percentile on one card, only when both Seasons settings put him at the same end (None otherwise)."""
    s, b = g.get("season") or {}, g.get("blend") or {}
    sp, bp = (s.get("pct") or {}).get(key), (b.get("pct") or {}).get(key)
    if s.get("starts", 0) < G_MIN or sp is None:
        return None
    if s["starts"] >= G_ALONE:
        return sp
    if bp is None:
        return None
    if sp >= G_CUT and bp >= G_CUT:
        return min(sp, bp)
    if sp <= 100 - G_CUT and bp <= 100 - G_CUT:
        return max(sp, bp)
    return None


def _sv(x: float) -> str:
    return f"{x:.3f}".lstrip("0")


def _rec(r: dict) -> str:
    return f"{r['w']}-{r['l']}-{r['otl']}"


def goalie_intro(p: dict, career: dict | None, teams: dict, off: dict | None, last: dict | None, starts: list[int],
                 league: list[dict], gamelog: list[dict], names: dict[int, str] | None = None) -> dict:
    """`off` / `last`: his official line this season / last (stats/goalies.json); `starts`: the club's starting goalie
    for each game this season, newest first; `league`: every goalie's this-season card (goalies.json) for ranks;
    `gamelog`: his last games, newest first."""
    name, key = p["last"], (p["id"], "g")
    names = names or {}
    team = teams.get(p["team"], {"place": p["team"], "nick": p["team"]})
    g = p.get("goalie") or {}
    sea = g.get("season") or {}
    gs = sea.get("starts", 0)
    out: list[str] = []

    # 1. Hook: a win run, a place near either end of the league in saves above expected, or a new club.
    wins = 0
    for r in gamelog:
        if r.get("gt") != REGULAR or r.get("yr") != CURRENT_SEASON or not r.get("dec"):
            continue
        if r["dec"] != "W":
            break
        wins += 1
    ranked = sorted((x for x in league if x.get("starts", 0) >= G_MIN), key=lambda x: -x["gsax"])
    rank = next((i + 1 for i, x in enumerate(ranked) if x["id"] == p["id"]), None)
    moved = last and off and last.get("team") and last["team"] != p["team"] and last.get("gp", 0) >= 10
    if p.get("unplayed") or not off:
        out.append(_pick([f"{name} hasn’t played for {_for(team)} yet this season.", f"{name} has yet to play a game this season."], *key, "out"))
    elif wins >= 5:
        out.append(_pick([f"{name} is on a roll: he’s won {_num(wins)} straight starts.", f"{name} has won {_num(wins)} starts in a row."], *key, "run"))
    elif rank and rank <= 3 and gs >= 10:
        where = "more than any goalie in the NHL" if rank == 1 else f"{_nth(rank)} in the NHL"
        out.append(f"{name} has been one of the league’s best goalies this season: he’s saved {sea['gsax']:+.1f} goals more than his chances against were worth, {where}.")
    elif moved:
        lt = teams.get(last["team"], {"place": last["team"], "nick": last["team"]})
        out.append(f"{name} is new in net {_in(team)}, after last season with the {_nick(lt)}.")
    elif rank and rank > len(ranked) - 3 and gs >= 10:
        out.append(f"It’s been a tough season for {name}: only {_num(len(ranked) - rank)} goalie{'s have' if len(ranked) - rank != 1 else ' has'} given up more goals than their chances against were worth.")

    # 2. His place in the club's net: the starter (1.6x the next goalie's starts), the bigger half of a split, the
    # other half, or a count of his starts (with "lately" when the last ten tell a different story).
    if off and starts:
        n, mine = len(starts), sum(1 for x in starts if x == p["id"])
        others = sorted(((starts.count(o), o) for o in set(starts) if o != p["id"]), reverse=True)
        top = others[0] if others else (0, None)
        other = names.get(top[1], "his partner")
        ten = sum(1 for x in starts[:10] if x == p["id"])
        lead = f"{name} " if not out else "He "
        if mine and mine >= 1.6 * top[0]:
            s = f"{lead}is {_poss(team)} starter, with {mine} of their {n} starts"
            out.append(s + (f", though he’s had only {_num(ten)} of the last ten." if n > 12 and ten <= 5 else "."))
        elif mine and mine >= top[0]:
            out.append(f"{lead}has the bigger share of {_poss(team)} net: {mine} of their {n} starts, to {other}’s {top[0]}.")
        elif mine >= 0.3 * n:
            out.append(f"{lead}shares {_poss(team)} net with {other}: {mine} starts to {other}’s {top[0]}.")
        elif mine:
            s = f"{lead}has started {_num(mine) if mine <= 12 else mine} of {_poss(team)} {n} games"
            out.append(s + (f", but {_num(ten)} of the last ten, so the net has been his lately." if n > 12 and ten >= 7 else "."))
    elif not out:
        out.append(f"{name} is a goalie for {_for(team)}.")

    # 3. His record this season.
    if off and off.get("gp", 0) >= 3:
        so = off.get("so", 0)
        tail = f" and {_num(so)} shutout{'s' if so != 1 else ''}" if so else ""
        out.append(f"He’s {_rec(off)} with a {_sv(off['svpct'])} save percentage{tail}.")

    # 4. What sets him apart (and the shots he sees, which are his team's doing, not his).
    found = []
    for k in G_ORDER:
        pc = _g_pct(g, k)
        if pc is None:
            continue
        hi, lo = G_SKILL[k]
        if pc >= G_CUT and hi:
            found.append(hi)
        elif pc <= 100 - G_CUT and lo:
            found.append(lo)
    if found:
        out.append(_pick(["What sets him apart: he {s}.", "His calling card? He {s}.", "Where he shines: he {s}."], *key, "sk").format(s=_and(found[:2])))
    busy = _g_pct(g, "busy")
    if busy is not None and busy <= 10:
        out.append(f"{_the(team)[0].upper() + _the(team)[1:]} keep shots away from him: few goalies face fewer.")
    elif busy is not None and busy >= 90:
        out.append("He’s kept busy, too: few goalies face more shots.")

    # 5. Track record.
    if last and last.get("gp", 0) >= 20:
        out.append(f"Last season he went {_rec(last)} with a {_sv(last['svpct'])} save percentage.")
    land = (career or {}).get("landing") or {}
    vez = sorted({y // 10000 + 1 for a in land.get("awards") or [] if "Vezina" in (a.get("trophy") or "") for y in a.get("seasons", [])})
    if vez:
        if len(vez) == 1:
            out.append(f"He won the Vezina as the league’s best goalie in {vez[0]}.")
        else:
            times = {2: "twice", 3: "three times"}.get(len(vez), f"{len(vez)} times")
            out.append(f"He’s won the Vezina as the league’s best goalie {times}, in {_and([str(y) for y in vez])}.")
    cs = conn_smythe(career)
    if cs:
        out.append(cs)
    text = [x.replace("He is ", "He\u2019s ").replace("he is ", "he\u2019s ") for x in out if x]
    return {"id": p["id"], "text": text, "next": []}


# ---------------------------------------------------------------- export

def _careers() -> dict[int, dict]:
    from pipeline.ingest import careers
    return careers.load_all()


def run(today: str | None = None) -> dict:
    """Write intros/teams.json (all 32) and intros/players.json (everyone with a player page)."""
    today = today or date.today().isoformat()
    teams = _teams()
    fp = json.loads((SITE_DATA / "fingerprints.json").read_text())["teams"]
    xg = xg_share(CURRENT_SEASON)
    hist = team_history(list(range(CURRENT_SEASON - HISTORY, CURRENT_SEASON)))
    res = _results(CURRENT_SEASON).filter(pl.col("type") == REGULAR).sort("game_id")
    sched = json.loads((SITE_DATA / "schedule.json").read_text())["games"]
    nxt: dict[str, dict] = {}
    for g in sched:
        if not g["final"] and g["date"] >= today:
            for t, o in ((g["home"], g["away"]), (g["away"], g["home"])):
                nxt.setdefault(t, {"date": g["date"], "opp": o, "id": g["id"], "home": t == g["home"]})
    missing = absences.table(CURRENT_SEASON, today)
    the = lambda a: _the(teams[a]) if a in teams else a
    team_out = {a: team_intro(a, teams[a], fp[a], xg, hist.get(a, []), res.filter(pl.col("team") == a).to_dicts(), history.franchise_history(a),
                              absences.intro_line(missing.get(a), the(a), the))
                for a in teams if a in fp}

    careers = _careers()
    index = json.loads((SITE_DATA / "players" / "index.json").read_text())
    pages = {}
    for row in index:
        f = SITE_DATA / "players" / f"{row['id']}.json"
        if f.exists():
            pages[row["id"]] = json.loads(f.read_text())
    stints = {pid: _stints(_games(c["logs"])) for pid, c in careers.items()}
    by_team: dict[str, list[dict]] = {}
    for pid, p in pages.items():
        if pid in stints:
            by_team.setdefault(p["team"], []).append({"name": p["name"], "stints": stints[pid]})
    player_out = {}
    gstats = json.loads((SITE_DATA / "stats" / "goalies.json").read_text()) if (SITE_DATA / "stats" / "goalies.json").exists() else {"cols": [], "seasons": {}}
    grow = lambda season: {r[gstats["cols"].index("id")]: dict(zip(gstats["cols"], r)) for r in gstats["seasons"].get(str(season), [])}
    g_now, g_last = grow(CURRENT_SEASON), grow(CURRENT_SEASON - 1)
    gl_teams = json.loads((SITE_DATA / "gamelog" / "teams.json").read_text()) if (SITE_DATA / "gamelog" / "teams.json").exists() else {}
    league = [{"id": x["id"], **(x.get("season") or {})} for t in json.loads((SITE_DATA / "goalies.json").read_text())["teams"].values()
              for x in t] if (SITE_DATA / "goalies.json").exists() else []
    league = list({x["id"]: x for x in league if x.get("starts")}.values())
    g_names = {pid: pg["last"] for pid, pg in pages.items() if pg.get("pos") == "G"}
    for pid, p in pages.items():
        if p.get("pos") == "G":
            if not p.get("goalie"):
                continue
            starts = [r[7] for r in gl_teams.get(p["team"], [])]
            glf = SITE_DATA / "gamelog" / f"{pid}.json"
            gl = []
            if glf.exists():
                d = json.loads(glf.read_text())
                gl = [dict(zip(d["cols"], r)) for r in d["rows"]]
            player_out[pid] = goalie_intro(p, careers.get(pid), teams, g_now.get(pid), g_last.get(pid), starts, league, gl, g_names)
            continue
        if "traits" not in p:
            continue
        n = nxt.get(p["team"])
        player_out[pid] = player_intro(p, careers.get(pid), teams, n, today, by_team.get(n["opp"], []) if n else [])
        if n and not p.get("unplayed"):
            player_out[pid]["game"] = n
    curly = lambda xs: [x.replace("'", "’") for x in xs]
    full = {_nick(t): t["place"] for t in teams.values()}
    for k, v in team_out.items():  # the first sentence is the team card's headline: it stays formal
        v["text"] = wording.nickname_once(curly(v["text"]), f"team-{k}", skip_first=True, places=full)
    for k, v in player_out.items():
        v["text"], v["next"] = wording.nickname_once(curly(v["text"]), f"player-{k}", places=full), curly(v["next"])
    out = SITE_DATA / "intros"
    out.mkdir(parents=True, exist_ok=True)
    (out / "teams.json").write_text(json.dumps({"generated": today, "teams": team_out}, separators=(",", ":")))
    (out / "players.json").write_text(json.dumps({"generated": today, "players": player_out}, separators=(",", ":")))
    return {"teams": len(team_out), "players": len(player_out), "with_career": sum(1 for k in player_out if k in careers)}
