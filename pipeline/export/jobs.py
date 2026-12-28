"""Post-game report cards: did each player do the jobs he is relied on for, and who stood out somewhere new.

Everything about a player going into a game is judged only from games before it (last season plus this season up
to the day before), so a card never changes once the game is played. Two kinds of job, matching the key-players
cards on team pages:
- relied on for: the power play (1:30+ a game on it lately), the penalty kill (1:00+ a game), faceoffs (8+ draws a
  game as a centre);
- better than most at: his own numbers (shot attempts, chances, hits, blocks, takeaways, faceoffs) at the 75th
  percentile or better among last season's regulars at his position, or driving / preventing chances at 5-on-5 at
  the 75th percentile or better on the isolated ratings as they stood at the end of last season (rapm.chained).

Each job is graded the way preview calls are: "held" means he reached a typical night for himself in the ice time he
got, "partly" means he beat a benchmark (an average player at his position, the league, or his own team with him off
the ice), "missed" means neither. A typical night is the level he reaches in about half his games, not his average:
single-game numbers are lopsided (a few big nights pull the average up), so an average would be missed more often
than not even by a player having his usual season. Too little ice time for the job is "na" and not counted.

"Stood out" notes look only at things that are NOT his jobs: a count so far above his own usual pace that it would
happen less than one game in fifty, and at least twice what an average player at his position would manage.

Writes site/public/data/jobs/{game_id}.json for every finished regular-season game.
"""
import json
import math
from collections import defaultdict

import numpy as np
import polars as pl

from pipeline.config import CURRENT_SEASON, RAW, REGULAR, SITE_DATA, TABLES
from pipeline.export import pending, wording
from pipeline.metrics import players as P
from pipeline.metrics import rink_bias

OUT = SITE_DATA / "jobs"
STRONG = 75  # percentile that makes something a strength (the same bar as "Better than most at" on player pages)
MAX_JOBS = 3
STAND_OUT_P = 0.02  # chance of a night this big at his own usual pace
STAND_OUT_X = 2.0  # and at least this many times an average player's count
REF_GAMES = 20  # games last season to count in the reference pool
MIN_SEC5 = 360  # 5-on-5 time needed to judge a 5-on-5 job
MIN_SPECIAL = 60  # power-play or penalty-kill time needed to judge those jobs
MIN_DRAWS = 8
ROLE = {"pp": 90.0, "pk": 60.0, "draws": 8.0}  # per game, over his earlier games, to be relied on for it
ROLE_GAMES = 5
ONICE_K = 36000.0  # seconds of play at which his own on-ice rate counts as much as the benchmark
SPECIAL_K = 7200.0
EXTRA = ["pp_xgf", "sh_xga", "g", "a1", "a2", "sog", "hits", "blocks", "takes"]

# His own counts: (count column, time column, plural noun, singular noun, where).
COUNTS = {
    "shooting": ("icf5", "sec5", "shot attempts", "shot attempt", " at 5-on-5"),
    "chances": ("ixg5", "sec5", None, None, " at 5-on-5"),
    "hits": ("hits_adj", "sec", "hits", "hit", ""),
    "blocks": ("blocks_adj", "sec", "blocked shots", "blocked shot", ""),
    "takeaways": ("takes_adj", "sec", "takeaways", "takeaway", ""),
}
# What the numbers on a card measure, in words (shown under each job's label).
UNIT = {"shooting": "shot attempts at 5-on-5", "chances": "expected goals from his own shots at 5-on-5", "hits": "hits", "blocks": "blocked shots",
        "takeaways": "takeaways", "faceoffs": "faceoffs won", "offImpact": "his team's expected goals per 60 during his 5-on-5 shifts",
        "defImpact": "expected goals per 60 allowed during his 5-on-5 shifts", "pp": "expected goals per 60 on the power play",
        "pk": "expected goals per 60 allowed on the penalty kill"}
RAW_COL = {"hits": "hits", "blocks": "blocks", "takeaways": "takes"}
LABEL = {"shooting": "Shooting volume", "chances": "Creating his own chances", "hits": "Hitting", "blocks": "Shot blocking",
         "takeaways": "Takeaways", "faceoffs": "Faceoffs", "offImpact": "Creating chances",
         "defImpact": "Preventing chances", "pp": "Power play", "pk": "Kills penalties"}


def clock(sec: float) -> str:
    s = round(sec)
    return f"{s // 60}:{s % 60:02d}"


def poisson_tail(k: float, lam: float) -> float:
    """Chance of k or more events when lam are expected."""
    k = int(round(k))
    if k <= 0:
        return 1.0
    if lam <= 0:
        return 0.0
    term, cdf = math.exp(-lam), 0.0
    for i in range(k):
        cdf += term
        term *= lam / (i + 1)
    return max(0.0, 1.0 - cdf)


def binom_tail(k: int, n: int, p: float) -> float:
    """Chance of k or more successes in n tries."""
    return sum(math.comb(n, i) * p ** i * (1 - p) ** (n - i) for i in range(k, n + 1))


def poisson_median(lam: float) -> int:
    """The count he reaches in at least half of games when lam are expected: a typical night, not an average one.
    (With 1.2 hits expected, one hit is a typical night; asking for the average would mean two.)"""
    k, term, cdf = 0, math.exp(-lam), 0.0
    while True:
        cdf += term
        if cdf >= 0.5:
            return k
        k += 1
        term *= lam / k


def grade(v: float, usual: float, bench: float, higher: bool = True) -> str:
    """held: his usual level or better; partly: beyond the benchmark; missed: neither."""
    beyond = (lambda a, b: a >= b - 1e-9) if higher else (lambda a, b: a <= b + 1e-9)
    if beyond(v, usual):
        return "held"
    if beyond(v, bench):
        return "partly"
    return "missed"


def box_extras(season: int) -> dict[tuple[int, int], dict]:
    """Plus-minus per player-game straight from the NHL boxscore (rebuilding it from play-by-play disagrees with the
    league in a few games where the recorded manpower at a goal is off), plus his goals by strength from the
    play-by-play: even strength, power play, shorthanded (shootouts left out)."""
    import gzip
    out: dict[tuple[int, int], dict] = defaultdict(lambda: {"pm": 0, "ev": 0, "pp": 0, "sh": 0})
    for f in (RAW / str(season) / "box").glob("*.json.gz"):
        d = json.loads(gzip.decompress(f.read_bytes()))
        for side in ("awayTeam", "homeTeam"):
            for grp in ("forwards", "defense"):
                for p in (d.get("playerByGameStats") or {}).get(side, {}).get(grp, []):
                    out[(d["id"], p["playerId"])]["pm"] = p.get("plusMinus") or 0
    for f in (RAW / str(season) / "pbp").glob("*.json.gz"):
        d = json.loads(gzip.decompress(f.read_bytes()))
        home = d["homeTeam"]["id"]
        for ev in d.get("plays", []):
            if ev.get("typeDescKey") != "goal" or ev["periodDescriptor"].get("periodType") == "SO":
                continue
            det, code = ev.get("details", {}), ev.get("situationCode") or "1551"
            if not det.get("scoringPlayerId") or len(code) != 4:
                continue
            ag, ask, hsk, hg = (int(c) for c in code)
            mine, theirs, my_g, their_g = (hsk, ask, hg, ag) if det.get("eventOwnerTeamId") == home else (ask, hsk, ag, hg)
            kind = "sh" if mine < theirs and my_g and their_g else "pp" if mine > theirs and my_g and their_g else "ev"
            out[(d["id"], det["scoringPlayerId"])][kind] += 1
    return dict(out)


def _signed(x: float) -> str:
    """+0.4, −1.3, and +0.0 rather than "-0.0" for a small negative that rounds away."""
    out = f"{x:+.1f}"
    return "+0.0" if out == "-0.0" else out


NUM_WORDS = {1: "one", 2: "two", 3: "three"}
RARE_GOAL = 0.2  # a goal counts as a good night only for a player who scores in fewer than one game in five
ROUGH_SHARE, ROUGH_XGA = 0.3, 0.8  # no points while the other team had 70%+ of the 5-on-5 chances, and plenty of them


def outchanced(win: str, lose: str, hi: float, lo: float) -> str:
    """"Carolina outchanced Chicago 1.4 to 0.3 during his 5-on-5 shifts" (Sora, 2026-10-13: "with him on" read as
    unnatural, and "the chances" never said whose)."""
    return f"{win} outchanced {lose} {hi:.1f} to {lo:.1f} during his 5-on-5 shifts"


def scoresheet(box: dict, xg_share: float | None, scoring_odds: float = 1.0,
               us: str = "his team", them: str = "the other team") -> tuple[str | None, str | None]:
    """What he put on the scoresheet, apart from his usual jobs. A shorthanded goal counts as two points.
    huge: a hat trick or 4+ points. big: 2+ points. good: a goal from a player who rarely scores. rough: no points
    while the other team had 70%+ of the 5-on-5 chances during his shifts (0.8+ expected goals against, 10+ minutes).
    `us` and `them` name the clubs in the sentence ("Carolina", "Chicago").
    Plus-minus is left out: it counts goals he was on the ice for, however they happened; chances say more."""
    goals = box["g"]
    pts = goals + box["a"] + box.get("sh", 0)
    bits = []
    if goals:
        kinds = [(box.get("sh", 0), "shorthanded"), (box.get("pp", 0), "on the power play"), (box.get("ev", 0), "at even strength")]
        split = [("both" if n == 2 else "all") + f" {w}" if n == goals else f"{NUM_WORDS.get(n, n)} {w}" for n, w in kinds if n]
        if goals == 1:
            bits.append("a shorthanded goal" if box.get("sh") else "a power-play goal" if box.get("pp") else "a goal")
        else:
            bits.append({3: "a hat trick"}.get(goals, f"{goals} goals") + (f" ({', '.join(split)})" if len(split) > 1 or box.get("sh") else ""))
    if box["a"]:
        bits.append(f"{box['a']} {'assist' if box['a'] == 1 else 'assists'}")
    chances = bool(pts and xg_share is not None and xg_share >= 0.7)
    if chances:
        bits.append(outchanced(us, them, box.get("xgf", 0), box.get("xga", 0)))
    rare = goals and pts < 2 and scoring_odds < RARE_GOAL
    if rare:
        bits[0] += f" from a player who scores in about 1 game in {round(1 / scoring_odds)}"
    why = ", ".join(bits)
    if chances and len(bits) > 1:  # "a goal, 1 assist, and Carolina outchanced Chicago ..."
        why = ", ".join(bits[:-1]) + ", and " + bits[-1]
    if goals >= 3 or pts >= 4:
        return "huge", why
    if pts >= 2:
        return "big", why
    if rare:
        return "good", why
    if pts == 0 and xg_share is not None and xg_share <= ROUGH_SHARE and box.get("xga", 0) >= ROUGH_XGA:
        return "rough", "No points, and " + outchanced(them, us, box.get("xga", 0), box.get("xgf", 0))
    return None, None


# What the card says, from the scoresheet (rows) and his usual jobs (columns). A big scoresheet carries a card, but
# never all the way when his jobs went badly: a hat trick with his jobs off is a big night, not a huge one, and two
# points with his jobs off is mixed. A rare scorer's goal on top of his jobs done is a big night.
GRID = {
    "huge": {"did": "huge", "mixed": "huge", "didnt": "big", None: "huge"},
    "big":  {"did": "big", "mixed": "big", "didnt": "mixed", None: "big"},
    "good": {"did": "big", "mixed": "did", "didnt": "mixed", None: None},
    None:   {"did": "did", "mixed": "mixed", "didnt": "didnt", None: None},
    "rough": {"did": "mixed", "mixed": "rough", "didnt": "rough", None: "rough"},
}

# Goalies: every goalie has the same three jobs, judged against his own earlier games and an average goalie.
G_MIN_SEC, G_MIN_SHOTS = 1200, 10  # a card for 20+ minutes or 10+ shots; less is too little to judge
G_K = {"high": 150, "routine": 800}  # shots of league-average weight when shrinking his save rates
G_LABEL = {"gsax": "Saving more than expected", "high": "Dangerous shots", "routine": "Routine shots"}
G_UNIT = {"gsax": "goals saved above expected", "high": "saves on shots with a 15%+ chance", "routine": "saves on shots under a 15% chance"}


def binom_median(n: int, p: float) -> int:
    """The number of saves he reaches in at least half of games with n shots at save rate p."""
    k = 0
    while k < n and binom_tail(k + 1, n, p) >= 0.5:
        k += 1
    return k


def goalie_scoresheet(sa: int, ga: int, gsax: float, sec: float, started: bool,
                      relieved: bool = False) -> tuple[str | None, str | None]:
    """huge: a shutout on 25+ shots or 3+ goals saved above expected. big: any other shutout of 20+ minutes or 1.5+
    saved above expected. rough: 2+ goals worse than expected, or pulled early after three or more. Pulled needs a
    teammate goalie who then played (relieved), so an empty net for an extra attacker never counts."""
    why = f"{sa - ga} saves on {sa} shots, {_signed(gsax)} goals saved above expected".replace("-", "−")
    pulled = started and relieved and sec < 2400 and ga >= 3
    if (ga == 0 and sa >= 25) or gsax >= 3:
        return "huge", ("A shutout, " if ga == 0 else "") + why
    if (ga == 0 and sec >= 1200 and sa >= 10) or gsax >= 1.5:
        return "big", ("A shutout, " if ga == 0 else "") + why
    if gsax <= -2 or pulled:
        return "rough", (f"Pulled after {ga} goals, " if pulled else "") + why
    return None, None


def goalie_cards(season: int, game_ids: set[int]):
    """A card per goalie per finished game, in the same shape as the skaters' cards."""
    from pipeline.metrics import goalies as G
    last = G.per_game(season - 1).with_columns(pl.lit("1900-01-01").alias("date_s"))
    now = G.per_game(season).with_columns(pl.col("date").cast(pl.Utf8).alias("date_s"))
    lg = last.select([pl.col(f"sa_{t}").sum() for t in ("low", "medium", "high")] + [pl.col(f"ga_{t}").sum() for t in ("low", "medium", "high")]).row(0, named=True)
    league = {"high": 1 - lg["ga_high"] / lg["sa_high"],
              "routine": 1 - (lg["ga_low"] + lg["ga_medium"]) / (lg["sa_low"] + lg["sa_medium"])}
    cols = ["goalie_id", "date_s", "sec", "sa", "ga", "xga", "sa_high", "ga_high", "sa_low", "ga_low", "sa_medium", "ga_medium", "started"]
    hist = pl.concat([last.select(cols), now.select(cols)])
    by = {gid: g for (gid,), g in hist.group_by("goalie_id")}
    # Teams whose starter was replaced: a goalie who did not start played some of that game.
    relieved = {(g, t) for g, t, st, sec in now.select("game_id", "team_id", "started", "sec").iter_rows() if not st and sec > 0}
    for r in now.filter(pl.col("game_id").is_in(list(game_ids))).iter_rows(named=True):
        if r["sec"] < G_MIN_SEC and r["sa"] < G_MIN_SHOTS:
            continue
        before = by[r["goalie_id"]].filter(pl.col("date_s") < r["date_s"])
        starts = before.filter(pl.col("started") & (pl.col("sec") >= G_MIN_SEC))
        gsax = r["xga"] - r["ga"]
        jobs = []
        # Saves above expected: a typical night for him is the middle of his earlier starts; an average goalie saves
        # exactly what is expected (0).
        usual = float((starts["xga"] - starts["ga"]).median()) if starts.height >= 5 else 0.0
        job = {"key": "gsax", "label": G_LABEL["gsax"], "why": "core", "pct": None, "unit": G_UNIT["gsax"]}
        if r["sa"] < G_MIN_SHOTS:
            job |= {"verdict": "na", "text": f"Faced only {r['sa']} shots, too few to judge."}
        else:
            job |= {"verdict": grade(gsax, usual, 0.0), "tonight": _signed(gsax), "usual": _signed(usual), "bench": "+0.0", "bench_is": "Average",
                    "text": f"Allowed {r['ga']} on shots worth {r['xga']:.1f} expected goals: {_signed(gsax)} saved above expected. "
                            f"Typical start for him: {_signed(usual)}. An average goalie: 0."}
        jobs.append(job)
        for key, n, a, pn, pa in (("high", r["sa_high"], r["ga_high"], before["sa_high"].sum(), before["ga_high"].sum()),
                                  ("routine", r["sa_low"] + r["sa_medium"], r["ga_low"] + r["ga_medium"],
                                   before["sa_low"].sum() + before["sa_medium"].sum(), before["ga_low"].sum() + before["ga_medium"].sum())):
            p_usual = shrink(pn, 1 - pa / pn if pn else league[key], G_K[key], league[key])
            job = {"key": key, "label": G_LABEL[key], "why": "core", "pct": None, "unit": G_UNIT[key]}
            if n < 3:
                job |= {"verdict": "na", "text": (f"Faced only {n} {'shot' if n == 1 else 'shots'} like this." if n else "Faced no shots like this.")}
            else:
                saves, typ_u, typ_a = n - a, binom_median(n, p_usual), binom_median(n, league[key])
                job |= {"verdict": grade(saves, typ_u, typ_a), "tonight": f"{saves} of {n}", "usual": f"{typ_u} of {n}", "bench": str(typ_a), "bench_is": "Average",
                        "text": f"Saved {saves} of {n} {'dangerous' if key == 'high' else 'routine'} shots. Typical for him: {typ_u}. "
                                f"Average goalie: {typ_a}. He usually stops {100 * p_usual:.0f}% of these."}
            jobs.append(job)
        night, why = goalie_scoresheet(r["sa"], r["ga"], gsax, r["sec"], r["started"],
                                       (r["game_id"], r["team_id"]) in relieved)
        summ = summary([(j["key"], j["verdict"]) for j in jobs])
        yield r["game_id"], {"id": r["goalie_id"], "team_id": r["team_id"], "pos": "G", "toi_sec": round(r["sec"]),
                             "toi": clock(r["sec"]), "toi5": clock(r["sec"]), "toi_pp": "", "toi_pk": "",
                             "box": {"sa": r["sa"], "ga": r["ga"], "sv": round((r["sa"] - r["ga"]) / r["sa"], 3) if r["sa"] else None,
                                     "xga": round(r["xga"], 2), "gsax": round(gsax, 2), "high": f"{r['sa_high'] - r['ga_high']}/{r['sa_high']}"},
                             "jobs": jobs, "summary": summ, "night": night, "night_why": why, "pill": GRID[night][summ], "standouts": []}


UNIT_WEIGHT = 0.5  # power play and penalty kill results belong to five players, so they count half


def summary(jobs: list[tuple[str, str]]) -> str | None:
    """did: two thirds of the way or better (held counts 1, partly a half); didnt: a third or less; else mixed.
    Jobs are (key, verdict); power play and penalty kill count half, his own strengths in full."""
    jobs = [(k, v) for k, v in jobs if v != "na"]
    if not jobs:
        return None
    w = [UNIT_WEIGHT if k in ("pp", "pk") else 1.0 for k, _ in jobs]
    score = sum(wi * {"held": 1.0, "partly": 0.5}.get(v, 0.0) for wi, (_, v) in zip(w, jobs)) / sum(w)
    return "did" if score >= 2 / 3 - 1e-9 else "didnt" if score <= 1 / 3 + 1e-9 else "mixed"


def scoring_odds(goals_before: float, games_before: int, group_avg: float) -> float:
    """Chance he scores in a game, from his goals per game before tonight (shrunk toward his position's average
    with 20 games' weight, so a hot start or a short history can't make him look like a sniper or a stone)."""
    lam = shrink(games_before, goals_before / games_before if games_before else 0.0, 20, group_avg)
    return 1 - math.exp(-lam)


def _value(trait: str, s: np.ndarray) -> np.ndarray:
    """A player's level as the cards read it. Faceoffs stay the plain share of draws won (not the adjusted score on
    player pages), because a night is graded on the draws he actually won."""
    if trait != "faceoffs":
        return P._value(trait, s)
    with np.errstate(divide="ignore", invalid="ignore"):
        return P._faceoffs_recorded(s)


def shrink(n: float, v: float, k: float, prior: float) -> float:
    return (n * v + k * prior) / (n + k)


def faceoff_edge(k: float, prev: np.ndarray | None, before: np.ndarray) -> float:
    """His adjusted faceoff level going into the game (50 = an average faceoff player in the same draws): last season
    pulled toward 50, then this season's earlier games on top, with the same weight as the recorded level."""
    prior = 50.0
    if prev is not None and P._weight("faceoffs", prev) > 0:
        prior = shrink(float(P._weight("faceoffs", prev)), float(np.nan_to_num(P._value("faceoffs", prev), nan=50.0)), k, prior)
    if P._weight("faceoffs", before) <= 0:
        return prior
    return shrink(float(P._weight("faceoffs", before)), float(np.nan_to_num(P._value("faceoffs", before), nan=50.0)), k, prior)


def _table(season: int) -> pl.DataFrame:
    """player_game for a season, rebuilt if it was saved before the power-play column existed."""
    path = TABLES / str(season) / "player_game.parquet"
    need = set(P.COLS) | set(EXTRA)
    if not path.exists() or not need <= set(pl.read_parquet_schema(path)):
        from pipeline.metrics import player_game
        player_game.build(season)
    return pl.read_parquet(path).filter(pl.col("pos") != "G")


def typical_ratios(last: pl.DataFrame) -> dict[str, float]:
    """Single-game chance numbers are lopsided: a few big nights pull the average up, so most nights fall short of it.
    For each measure, the median over last season's games of (that game's rate / the player's season rate) turns a
    player's average into a typical night, one he reaches about half the time."""
    def ratio(num: str, den: str, min_sec: float, role: float | None = None) -> float:
        t = last.group_by("player_id").agg(pl.col(num).sum().alias("N"), pl.col(den).sum().alias("D"), pl.len().alias("n")).filter((pl.col("n") >= REF_GAMES) & (pl.col("N") > 0))
        if role:
            t = t.filter(pl.col("D") / pl.col("n") >= role)
        j = last.join(t, on="player_id").filter(pl.col(den) >= min_sec)
        return float(((j[num] / j[den]) / (j["N"] / j["D"])).median())
    return {"pp": ratio("pp_xgf", "sec_pp", MIN_SPECIAL, ROLE["pp"]), "pk": ratio("sh_xga", "sec_pk", MIN_SPECIAL, ROLE["pk"]),
            "chances": ratio("ixg5", "sec5", MIN_SEC5), "offImpact": ratio("on_xgf_adj", "sec5", MIN_SEC5), "defImpact": ratio("on_xga_adj", "sec5", MIN_SEC5)}


class Reference:
    """Last season's regulars at each position: the average and the spread pre-game levels are placed against."""

    def __init__(self, season: int, last: pl.DataFrame):
        self.stab = P.stabilization()
        self.grp, self.sub = P._groups(last), P._groups(last, P.SUB)
        sums = {pid: g.select(P.COLS).to_numpy() for (pid,), g in last.group_by("player_id", maintain_order=True)}
        self.mu, self.pool = {}, {}
        for g in ("F", "D", "C", "W"):
            members = [p for p in sums if (self.sub.get(p) == g if g in ("C", "W") else self.grp.get(p) == g)]
            tot = sum(sums[p].sum(axis=0) for p in members)
            base = "D" if g == "D" else "F"
            self.mu[g], self.pool[g] = {}, {}
            for t in self.stab[base]:
                self.mu[g][t] = float(_value(t, tot))
                k = self.stab[base][t]["k"]
                self.pool[g][t] = np.array([shrink(float(P._weight(t, s)), float(np.nan_to_num(_value(t, s))), k, self.mu[g][t])
                                            for s in (sums[p].sum(axis=0) for p in members if len(sums[p]) >= REF_GAMES)])

    def usual(self, trait: str, g: str, sb: str, prev: np.ndarray | None, before: np.ndarray) -> tuple[float, float, float, str]:
        """His level going into the game (last season pulled toward the position average, then this season's earlier
        games on top, as on player pages), the position average, his percentile, and who he is compared with."""
        peer = P.peer(g, sb, trait)
        k = self.stab[g][trait]["k"]
        prior = self.mu[peer][trait]
        if prev is not None and P._weight(trait, prev) > 0:
            prior = shrink(float(P._weight(trait, prev)), float(np.nan_to_num(_value(trait, prev))), k, prior)
        v = shrink(float(P._weight(trait, before)), float(np.nan_to_num(_value(trait, before))), k, prior)
        return v, self.mu[peer][trait], P._pct(v, self.pool[peer][trait], P.TRAITS[trait][2]), peer


def impact_pcts(season: int) -> dict[int, dict[str, float]]:
    """Percentiles of each skater's isolated 5-on-5 offense and defense as they stood at the end of last season."""
    from pipeline.metrics import rapm

    fit = rapm.chained(season - 1)  # everything up to the end of last season
    gp = pl.concat([P.load(s).select("player_id", "pos") for s in (season - 2, season - 1)])
    info = {r["player_id"]: (r["n"], P.GROUP[r["pos"]]) for r in gp.group_by("player_id").agg(pl.len().alias("n"), pl.col("pos").mode().first()).iter_rows(named=True)}
    out = {}
    for g in ("F", "D"):
        rows = [r for r in fit.iter_rows(named=True) if info.get(r["player_id"], (0, None))[1] == g]
        for col, key in (("off", "offImpact"), ("def", "defImpact")):
            pool = np.array([r[col] for r in rows if info[r["player_id"]][0] >= 40])
            for r in rows:
                out.setdefault(r["player_id"], {})[key] = P._pct(r[col], pool, True)
    return out


# Tonight's opponent (the Competition switch): shot attempts and chances are graded against a typical night that
# allows for how many the other team usually gives up. Their rate going into the game is this season's 5-on-5 rate
# pulled toward last season's (itself halfway to the league) with OPP_K games' weight. Tested on 2023-24 and
# 2024-25 (each player's pace from the season before): scaling a player's typical night one for one with this
# factor predicted his shot attempts and chances better in both seasons than ignoring the opponent, and better
# than scaling by half or one and a half as much.
OPP_K = {"shooting": 9, "chances": 12}  # games; how quickly a team's shots against and chances against settle
OPP_SEC_PER_GAME = 2900.0
OPP_COL = {"shooting": "ca", "chances": "xga"}
OPP_NOTE = 0.05  # say so on the card when the opponent moves a typical night by 5% or more


def opponent_factors(season: int) -> dict[tuple[int, int], dict]:
    """(game_id, team_id) -> how much the other team usually gives up at 5-on-5, against the league, per job, plus
    where that ranks among the 32 clubs going into the game (1 = stingiest)."""
    def five(s: int) -> pl.DataFrame:
        d = TABLES / str(s)
        g = pl.read_parquet(d / "games.parquet").filter(pl.col("game_type") == REGULAR).select("game_id", "date", "home_id", "away_id")
        t = pl.read_parquet(d / "team_game.parquet").filter(pl.col("strength") == "5v5").group_by("game_id", "team_id").agg(pl.col("sec", "ca", "xga").sum())
        return t.join(g, on="game_id")

    last, now = five(season - 1), five(season)
    lg = {c: last[c].sum() / last["sec"].sum() for c in ("ca", "xga")}
    prior = {tid: {c: lg[c] + 0.5 * (r[c] / r["sec"] - lg[c]) for c in ("ca", "xga")}
             for tid, r in ((r["team_id"], r) for r in last.group_by("team_id").agg(pl.col("sec", "ca", "xga").sum()).iter_rows(named=True))}
    teams = set(now["team_id"].to_list())
    out: dict[tuple[int, int], dict] = {}
    for date in sorted(set(now["date"].to_list())):
        before = {r["team_id"]: r for r in now.filter(pl.col("date") < date).group_by("team_id").agg(pl.col("sec", "ca", "xga").sum()).iter_rows(named=True)}
        f = {}
        for tid in teams:
            b = before.get(tid, {"sec": 0.0, "ca": 0.0, "xga": 0.0})
            f[tid] = {}
            for job, c in OPP_COL.items():
                k = OPP_K[job] * OPP_SEC_PER_GAME
                pr = prior.get(tid, lg)[c]
                f[tid][job] = (b[c] + k * pr) / (b["sec"] + k) / lg[c]
        rank = {job: {tid: 1 + sum(f[o][job] < f[tid][job] for o in teams) for tid in teams} for job in OPP_COL}
        for r in now.filter(pl.col("date") == date).unique("game_id").iter_rows(named=True):
            for us, them in ((r["home_id"], r["away_id"]), (r["away_id"], r["home_id"])):
                out[(r["game_id"], us)] = {job: {"f": f[them][job], "rank": rank[job][them], "of": len(teams)} for job in OPP_COL}
    return out


def opp_note(job: str, o: dict, place: str) -> str:
    """"Against one of the stingiest defenses" and the like, from where the opponent ranks going into the game."""
    what = "shot attempts" if job == "shooting" else "chances"
    if o["rank"] <= 5 and o["f"] <= 0.93:
        head = "Against one of the stingiest defenses"
    elif o["rank"] > o["of"] - 5 and o["f"] >= 1.07:
        head = "Against one of the leakiest defenses"
    elif o["f"] < 1:
        head = "Against a stingier defense than most"
    else:
        head = "Against a leakier defense than most"
    pct = abs(round(100 * (o["f"] - 1)))
    return f"{head}: {place} gives up about {pct}% {'fewer' if o['f'] < 1 else 'more'} {what} than an average team."


def full_names(rows) -> dict:
    """{(game_id, player_id): "First Last"} for the cards; "Elias Pettersson (#40)" when two players in one game share
    a full name."""
    by = defaultdict(dict)
    for r in rows:
        by[(r["game_id"], wording.full(r))][r["player_id"]] = r
    return {(gid, r["player_id"]): f"{name} (#{r['number']})" if len(rs) > 1 and r.get("number") is not None else name
            for (gid, name), rs in by.items() for r in rs.values()}


def run(season: int = CURRENT_SEASON, only: set[int] | None = None) -> dict:
    """Report cards for every finished game, or only for the games in `only` (the quick game-night pass: cards are
    judged from earlier games alone, so one game's cards come out the same either way). Games whose shift chart the
    NHL is still filling in get no cards yet."""
    d = TABLES / str(season)
    games = pl.read_parquet(d / "games.parquet").filter((pl.col("game_type") == REGULAR) & pl.col("state").is_in(["OFF", "FINAL"]))
    info = {r["game_id"]: r for r in games.iter_rows(named=True)}
    wanted = (set(info) if only is None else set(info) & set(only)) - pending.games(season)
    abbr = {**dict(zip(games["home_id"], games["home"])), **dict(zip(games["away_id"], games["away"]))}
    tj = SITE_DATA / "teams.json"
    places = wording.places({t["abbr"]: t["place"] for t in json.loads(tj.read_text())}) if tj.exists() else {}
    names = full_names(pl.read_parquet(d / "players.parquet").iter_rows(named=True))  # "Sebastian Aho"; numbers for namesakes
    last = _table(season - 1).join(pl.read_parquet(TABLES / str(season - 1) / "games.parquet").filter(pl.col("game_type") == REGULAR).select("game_id"), on="game_id")
    now = _table(season).join(games.select("game_id", "date", "home_id"), on="game_id").sort("player_id", "date", "game_id")

    ref = Reference(season, last)
    impact = impact_pcts(season)
    typical = typical_ratios(last)
    opp = opponent_factors(season)
    fac = {r["team_id"]: r for r in rink_bias.factors().iter_rows(named=True)}
    hr = rink_bias.home_road()
    special_cols = ["sec_pp", "pp_xgf", "sec_pk", "sh_xga", "fow", "fol", "g"]
    lt = last.select(special_cols).sum().row(0, named=True)
    # League power-play and penalty-kill rates per 60: every skater on the ice shares the same chances and the same
    # seconds, so the ratio of the sums is the team rate.
    league = {"pp": 3600 * lt["pp_xgf"] / lt["sec_pp"], "pk": 3600 * lt["sh_xga"] / lt["sec_pk"],
              # goals per game by position group, for players with too few games to have a scoring pace of their own
              **{f"g_{k}": v for k, v in last.group_by(pl.col("pos").replace_strict({"D": "D"}, default="F")).agg(pl.col("g").mean()).iter_rows()}}
    prev_all = {pid: (g.height, g.select(P.COLS).to_numpy().sum(axis=0), g.select(special_cols).sum().row(0, named=True))
                for (pid,), g in last.group_by("player_id")}
    grp = {**ref.grp, **P._groups(now)}
    sub = {**ref.sub, **P._groups(now, P.SUB)}

    extras = box_extras(season)
    cards = defaultdict(list)
    for (pid,), rows in now.group_by("player_id", maintain_order=True):
        m = rows.select(P.COLS).to_numpy()
        sp = rows.select(special_cols).to_numpy()
        ex = rows.select("game_id", "team_id", "home_id", "is_home", "date", "pos", *EXTRA).to_dicts()
        n_prev, prev, prev_sp = prev_all.get(pid, (0, None, {c: 0.0 for c in special_cols}))
        cum = np.vstack([np.zeros(m.shape[1]), np.cumsum(m, axis=0)])
        cum_sp = np.vstack([np.zeros(sp.shape[1]), np.cumsum(sp, axis=0)])
        for i, e in enumerate(ex):
            j = i
            while j > 0 and ex[j - 1]["date"] == e["date"]:  # only games on earlier days count as "before"
                j -= 1
            before_sp = {c: prev_sp[c] + cum_sp[j][k] for k, c in enumerate(special_cols)}
            if e["game_id"] not in wanted:
                continue
            g = info[e["game_id"]]
            us = abbr[e["team_id"]]
            them = g["away"] if us == g["home"] else g["home"]
            card = player_card(e, grp.get(pid, P.GROUP.get(e["pos"], "F")), sub.get(pid, P.SUB.get(e["pos"], "W")), prev, cum[j], m[i], n_prev + j, before_sp,
                               ref, impact.get(pid, {}), fac, hr, league, typical, opp.get((e["game_id"], e["team_id"])), places.get(them, them))
            if card:
                card["id"] = pid
                card["box"] |= extras.get((e["game_id"], pid), {"pm": 0, "ev": 0, "pp": 0, "sh": 0})
                f, a = float(m[i][P.C["on_xgf_adj"]]), float(m[i][P.C["on_xga_adj"]])
                share = f / (f + a) if m[i][P.C["sec5"]] >= 600 and f + a > 0 else None
                card["box"] |= {"xgf": round(f, 2), "xga": round(a, 2)}  # 5-on-5, during his shifts, score-and-venue adjusted
                card["night"], card["night_why"] = scoresheet(card["box"], share, card.pop("odds"), places.get(us, us), places.get(them, them))
                card["pill"] = GRID[card["night"]][card["summary"]]
                if "summary_rec" in card:  # graded without allowing for the opponent (Competition off)
                    card["pill_rec"] = GRID[card["night"]][card["summary_rec"]]
                cards[e["game_id"]].append(card)

    for gid, card in goalie_cards(season, wanted):
        cards[gid].append(card)

    OUT.mkdir(parents=True, exist_ok=True)
    for old in OUT.glob("*.json") if only is None else ():
        old.unlink()
    for gid, cs in cards.items():
        g = info[gid]
        for c in cs:
            c["name"] = names.get((gid, c["id"]), "?")
            c["team"] = abbr.get(c.pop("team_id"))
        out = {"game_id": gid, "away": g["away"], "home": g["home"], "players": [], "stood_out": []}
        for t in (g["away"], g["home"]):
            mine = sorted((c for c in cs if c["team"] == t), key=lambda c: (c["pos"] != "G", -c["toi_sec"]))  # goalies first, then by ice time
            out["players"] += [c for c in mine if c["pill"]]
        # The most unlikely nights first, at most two of any one kind so hits can't crowd out everything else.
        notes, per_kind = [], defaultdict(int)
        for s in sorted(({**s, "id": c["id"], "name": c["name"], "team": c["team"]} for c in cs for s in c["standouts"]), key=lambda s: s["p"]):
            if per_kind[s["key"]] < 2 and len(notes) < 5:
                notes.append(s)
                per_kind[s["key"]] += 1
        out["stood_out"] = notes
        for c in cs:
            c.pop("standouts")
        (OUT / f"{gid}.json").write_text(json.dumps(out, separators=(",", ":"), ensure_ascii=False))
    return {"games": len(cards)}


def player_card(e: dict, g: str, sb: str, prev, before, tonight, n_before: int, before_sp: dict, ref: Reference, imp: dict, fac: dict, hr: dict, league: dict, typical: dict,
                opp: dict | None = None, opp_place: str = "") -> dict | None:
    T = lambda c: float(tonight[P.C[c]])
    sec, sec5 = T("sec"), T("sec5")
    if sec < 60:
        return None
    jobs, outs = [], []
    both = before if prev is None else before + prev

    def arena(event: str) -> float:
        """Recorded events per arena-adjusted event in this building, for his side: turns his usual pace back into
        what this arena's scorer would be expected to credit."""
        f = (fac.get(e["home_id"]) or {}).get(event, 1.0)
        return f / (hr[event]["w_home"] if e["is_home"] else hr[event]["w_away"])

    # Roles: what his coach has been using him for.
    per_game = lambda c: before_sp[c] / n_before if n_before else 0.0
    # A role his team never needed in this game (no power plays, no penalties) is left off the card.
    if n_before >= ROLE_GAMES and per_game("sec_pp") >= ROLE["pp"] and T("sec_pp") > 0:
        jobs.append(special_job("pp", e, T("sec_pp"), float(e["pp_xgf"]), before_sp["sec_pp"], before_sp["pp_xgf"], league["pp"], per_game("sec_pp"), typical["pp"]))
    if n_before >= ROLE_GAMES and per_game("sec_pk") >= ROLE["pk"] and T("sec_pk") > 0:
        jobs.append(special_job("pk", e, T("sec_pk"), float(e["sh_xga"]), before_sp["sec_pk"], before_sp["sh_xga"], league["pk"], per_game("sec_pk"), typical["pk"]))

    # Faceoffs: a role for a centre who takes plenty, and a strength for one who wins them.
    if "faceoffs" in ref.stab[g]:
        usual, avg, pct, peer = ref.usual("faceoffs", g, sb, prev, before)
        draws, won = int(T("fow") + T("fol")), int(T("fow"))
        role = n_before >= ROLE_GAMES and (before_sp["fow"] + before_sp["fol"]) / n_before >= ROLE["draws"]
        experienced = float(P._weight("faceoffs", both)) >= 200
        if role or (pct >= STRONG and experienced):
            job = {"key": "faceoffs", "label": LABEL["faceoffs"], "why": "strength" if pct >= STRONG and experienced else "role", "pct": round(pct) if experienced else None, "vs": peer}
            if draws < MIN_DRAWS:
                job |= {"verdict": "na", "text": (f"Took only {draws} {'draw' if draws == 1 else 'draws'}, too few to judge." if draws else "Took no draws.")}
            else:
                bench = max(avg, 50.0)
                rec = {"verdict": grade(100 * won / draws, usual, bench), "tonight": f"{won} of {draws}", "usual": f"{usual:.0f}%", "bench": f"{bench:.0f}%", "bench_is": "Even",
                       "text": f"Won {won} of {draws} draws ({100 * won / draws:.0f}%). Usual for him: {usual:.0f}%."}
                job |= rec
                fx = T("fo_xw")
                if fx > 0:
                    # Adjusted (the Competition switch): graded against tonight's draws. An average faceoff player would
                    # have won fx of them (where they were taken, which side of the dot, who he faced, home ice,
                    # manpower); at his usual adjusted level he would win his usual edge on top. Graded on plain shares,
                    # a centre held his job on 40% of his hardest third of nights and 61% of his easiest (2025-27);
                    # against tonight's draws, 51% and 51%. Jordan Staal's hard nights: 35% -> 53%.
                    edge = faceoff_edge(ref.stab[g]["faceoffs"]["k"], prev, before)
                    exp = fx + (edge - 50) / 100 * draws
                    job |= {"verdict": "held" if won >= exp - 1e-9 else "partly" if won >= fx - 1e-9 else "missed",
                            "usual": f"{exp:.1f}", "bench": f"{fx:.1f}", "bench_is": "Average",
                            "text": f"Won {won} of {draws} draws. At his usual level he would win about {exp:.1f} of these, allowing for where they were "
                                    f"taken, which side of the dot he was on and who he faced; an average faceoff player would win {fx:.1f}.",
                            "opp": {"note": f"An average faceoff player would have won {fx:.1f} of these draws.", "f": 1.0,
                                    "rec": {k: rec[k] for k in ("verdict", "usual", "bench", "text")}}}
            jobs.append(job)
        elif draws >= 12 and won / draws >= 0.65 and experienced and pct < 50:
            p = binom_tail(won, draws, usual / 100)
            if p < STAND_OUT_P:
                outs.append({"key": "faceoffs", "label": LABEL["faceoffs"], "p": round(p, 4), "text": f"Won {won} of {draws} draws, when he usually wins {usual:.0f}%."})

    # Strengths among his own counts, and stand-out nights in the ones that aren't.
    for t, (col, tcol, many, one, where) in COUNTS.items():
        usual, avg, pct, peer = ref.usual(t, g, sb, prev, before)
        time_ = T(tcol)
        exp_u, exp_a = usual * time_ / 3600, avg * time_ / 3600
        actual = T(col)
        enough = sec5 >= MIN_SEC5
        mult = arena(t if t != "takeaways" else "takes") if t in RAW_COL else 1.0
        shown = float(e[RAW_COL[t]]) if t in RAW_COL else actual
        if pct >= STRONG:
            job = {"key": t, "label": LABEL[t], "why": "strength", "pct": round(pct), "vs": peer}
            o = (opp or {}).get(t)
            of = o["f"] if o else 1.0  # tonight's opponent, for shot attempts and chances
            if not enough:
                job |= {"verdict": "na", "text": f"Only {clock(sec5)} at 5-on-5, too little to judge."}
            elif many is None:
                def graded(f: float) -> dict:
                    typ_u, typ_a = exp_u * typical[t] * f, exp_a * typical[t] * f
                    against = f" against {opp_place}" if f != 1.0 else ""
                    return {"verdict": grade(actual, typ_u, typ_a), "tonight": f"{actual:.2f}", "usual": f"{typ_u:.2f}", "bench": f"{typ_a:.2f}", "bench_is": "Average",
                            "text": f"His shots were worth {actual:.2f} expected goals in {clock(time_)}{where}. Typical for him in that time{against}: {typ_u:.2f}. "
                                    f"Average {word(peer)}: {typ_a:.2f}."}
                job |= graded(of)
                if o and abs(of - 1) >= OPP_NOTE:
                    rec = graded(1.0)
                    job["opp"] = {"note": opp_note(t, o, opp_place), "f": round(of, 3), "rec": {k: rec[k] for k in ("verdict", "usual", "bench", "text")}}
            else:
                # Counts are graded against a typical night for that much ice time (in this arena's scoring, for
                # hits, blocks and takeaways; against tonight's opponent, for shot attempts), since a count can't
                # reach a fractional average.
                n = round(shown)
                arena_note = " Both allow for this arena’s scorer." if t in RAW_COL else ""

                def graded(f: float) -> dict | None:
                    typ_u, typ_a = poisson_median(exp_u * mult * f), poisson_median(exp_a * mult * f)
                    if typ_u < 1:
                        return None
                    against = f" against {opp_place}" if f != 1.0 else ""
                    return {"verdict": grade(n, typ_u, typ_a), "tonight": str(n), "usual": str(typ_u), "bench": str(typ_a), "bench_is": "Average",
                            "text": f"{count(n, one, many)}{where} in {clock(time_)}. Typical for him in that time{against}: {typ_u}. "
                                    f"Average {word(peer)}: {typ_a}.{arena_note}"}
                adj, rec = graded(of), graded(1.0)
                if rec is None:
                    continue  # a typical night is none at all, so one game can't show the strength
                job |= adj or rec
                if o and adj and (adj["usual"] != rec["usual"] or adj["verdict"] != rec["verdict"]):
                    job["opp"] = {"note": opp_note(t, o, opp_place), "f": round(of, 3), "rec": {k: rec[k] for k in ("verdict", "usual", "bench", "text")}}
            jobs.append(job)
        elif enough and pct < 50:
            if many is None:
                if actual >= max(0.6, 3 * exp_u) and actual >= STAND_OUT_X * exp_a:
                    # No exact tail chance for a sum of shot values; "p" here only orders the notes.
                    outs.append({"key": t, "label": LABEL[t], "p": round(min(0.019, exp_u / actual / 20), 4),
                                 "text": f"His own shots at 5-on-5 were worth {actual:.2f} expected goals, about {actual / max(exp_u, 0.01):.0f} times his usual for that much ice time."})
                continue
            p = poisson_tail(actual, exp_u)
            if p < STAND_OUT_P and actual >= STAND_OUT_X * max(exp_a, 0.5):
                n = round(shown)
                outs.append({"key": t, "label": LABEL[t], "p": round(p, 4),
                             "text": f"{n} {one if n == 1 else many}{where} in {clock(time_)}, when his usual pace would give about {exp_u * mult:.1f}{' in this arena' if t in RAW_COL else ''}."})

    # Driving and preventing chances at 5-on-5, for players rated for it going into this season.
    for key, col, team_col, higher in (("offImpact", "on_xgf_adj", "t_xgf_adj", True), ("defImpact", "on_xga_adj", "t_xga_adj", False)):
        pct = imp.get(key)
        if pct is None or pct < STRONG:
            continue
        job = {"key": key, "label": LABEL[key], "why": "strength", "pct": round(pct), "vs": g}
        if sec5 < MIN_SEC5:
            jobs.append(job | {"verdict": "na", "text": f"Only {clock(sec5)} at 5-on-5, too little to judge."})
            continue
        off_sec = T("t_sec5") - sec5
        if off_sec < 300:
            jobs.append(job | {"verdict": "na", "text": "His team was hardly ever on the ice without him at 5-on-5, so there is nothing to compare with."})
            continue
        bench_all = 3600 * float(both[P.C[team_col]] - both[P.C[col]]) / max(1.0, float(both[P.C["t_sec5"]] - both[P.C["sec5"]]))
        n_on = float(both[P.C["sec5"]])
        mine = 3600 * float(both[P.C[col]]) / n_on if n_on else bench_all
        usual = shrink(n_on, mine, ONICE_K, bench_all) * typical[key]
        v = 3600 * T(col) / sec5
        off = 3600 * (T(team_col) - T(col)) / off_sec
        verb = "created" if higher else "allowed"
        jobs.append(job | {"verdict": grade(v, usual, off, higher), "tonight": f"{v:.1f}", "usual": f"{usual:.1f}", "bench": f"{off:.1f}", "bench_is": "Without him",
                           "text": f"His team {verb} {v:.1f} expected goals per 60 during his 5-on-5 shifts. His usual: {usual:.1f}. "
                                   f"With him on the bench in this game: {off:.1f}."})

    order = {"pp": 0, "pk": 1}
    jobs.sort(key=lambda j: (j["verdict"] == "na", order.get(j["key"], 2), -(j.get("pct") or 0)))
    jobs = jobs[:MAX_JOBS]
    for j in jobs:
        j["unit"] = UNIT[j["key"]]
    odds = scoring_odds(before_sp["g"], n_before, league["g_D" if g == "D" else "g_F"])
    return {"team_id": e["team_id"], "pos": e["pos"], "toi_sec": round(sec), "toi": clock(sec), "toi5": clock(sec5), "toi_pp": clock(T("sec_pp")), "toi_pk": clock(T("sec_pk")),
            "box": {"g": int(e["g"]), "a": int(e["a1"] + e["a2"]), "sog": int(e["sog"]), "hits": int(e["hits"]), "blocks": int(e["blocks"])},
            "jobs": jobs, "summary": summary([(j["key"], j["verdict"]) for j in jobs]),
            **({"summary_rec": summary([(j["key"], j.get("opp", {}).get("rec", j)["verdict"]) for j in jobs])} if any("opp" in j for j in jobs) else {}),
            "odds": odds, "standouts": outs}


def special_job(key: str, e: dict, sec: float, xg: float, sec_before: float, xg_before: float, league: float, per_game: float, ratio: float) -> dict:
    """Power play (chances created during his shifts, higher is better) or penalty kill (chances allowed, lower is better)."""
    pp = key == "pp"
    job = {"key": key, "label": LABEL[key], "why": "role", "pct": None, "per_game": clock(per_game)}
    if sec < MIN_SPECIAL:
        what = "on the power play" if pp else "killing penalties"
        return job | {"verdict": "na", "text": f"Only {clock(sec)} {what}, too little to judge."}
    usual = shrink(sec_before, 3600 * xg_before / sec_before if sec_before else league, SPECIAL_K, league) * ratio
    typ_league = league * ratio
    v = 3600 * xg / sec
    if pp:
        text = (f"His team created {v:.1f} expected goals per 60 in his {clock(sec)} on the power play. "
                f"His usual: {usual:.1f}. Typical power play: {typ_league:.1f}.")
    else:
        text = (f"The other team created {v:.1f} expected goals per 60 in his {clock(sec)} killing penalties. "
                f"His usual: {usual:.1f}. Against a typical penalty kill: {typ_league:.1f}.")
    return job | {"verdict": grade(v, usual, typ_league, pp), "tonight": f"{v:.1f}", "usual": f"{usual:.1f}", "bench": f"{typ_league:.1f}", "bench_is": "League", "text": text}


def count(n: int, one: str, many: str) -> str:
    return f"No {many}" if n == 0 else f"{n} {one if n == 1 else many}"


def word(peer: str) -> str:
    return {"F": "forward", "D": "defenseman", "C": "center", "W": "winger"}[peer]


if __name__ == "__main__":
    print(run())
