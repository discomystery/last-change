// Player pages: labels, tooltips, scale ends and plain-language wording for every rating.

export type Est = { v: number; pct: number; lo: number; hi: number; ok: boolean; of: number; rank: number; vs?: string; index?: number | null; raw?: number; raw_pct?: number };
export type EdgeEst = { v: number; pct: number; ok: boolean; of: number; avg: number; vs?: string; rank?: number };
export type Mode = 'blend' | 'season';
export type Area = { shots: number; goals: number; share: number; avg: number; per60?: number; typ60?: number; ratio?: number };
export type Misses = { n: number; wide: number; high: number; post: number; short: number; other: number; left: number; right: number; crossbar: number } | null;
export type Unit = { label: string; role?: string | null; both?: boolean; share?: number; mates: { id: number; name: string }[] };
export type Role = {
  team_games: number; gp?: number; toi_rank?: number; toi_of?: number; toi?: { toi: number; toi5: number; toi_pp: number; toi_pk: number };
  shifts?: { tps: number; per_game: number; avg: number | null; rank?: number; of?: number } | null;
  line?: { label: string; mates: { id: number; name: string }[]; toi_sec: number | null; share: number; pct: number | null };
  pp?: Unit; pk?: PkRole | null; faceoff?: string; notes: string[];
};
export type PkRole = { kills: number; role: 'starter' | 'second' | 'spot' | null; kills_in?: number; starts?: number; per_kill?: number; draw?: boolean };
/** Penalty-kill roles: kills are loose, so players are grouped by when they go on rather than into fixed units. */
export const pkRoleWord = { starter: 'Starts the kill', second: 'Second wave', spot: 'Spot duty' } as const;
export const pkRoleTip = {
  starter: 'Starts the kill: on the ice when most of the kills he plays begin, usually for the defensive-zone faceoff.',
  second: 'Second wave: kills often, but usually comes on after the first change rather than at the start.',
  spot: 'Spot duty: used in some kills (10% to 40% of them), for at least 20 seconds at a time.',
} as const;
/** Where his current club starts his 5-on-5 shifts that begin with a faceoff in either end (attacking-zone share). */
export type ZoneShare = { share: number; oz: number; dz: number; home: number | null; road: number | null; pct: number | null };
export type ZoneStarts = Partial<Record<Mode, ZoneShare>> & { coach: string | null };
export type Stats = { gp: number; g: number; a: number; p: number; sog: number; toi: number };
// In the circle (export/circle.py): this season's faceoffs by side of the dot and by spot.
export type CircleCell = { n: number; won: number; xw: number; lo?: number; hi?: number };
export type Circle = {
  hand: 'L' | 'R' | null; all: CircleCell; sides: Record<'S' | 'W' | 'C', CircleCell>; thin: number;
  strong: { share: number | null; lo: number | null; mid: number | null; hi: number | null; of: number; rank: number | null };
  spots: Record<string, CircleCell>;
};
export type Skater = {
  id: number; name: string; first: string; last: string; number: number | null; pos: string; team: string; shoots: string | null; age: number | null;
  group: 'F' | 'D'; moved_from: string | null; sub: 'C' | 'W' | 'D'; competition: Competition | null; zone_starts?: ZoneStarts | null; circle?: Circle | null; games: number; games_last: number; generated_at: string; stats: { season?: Stats; last?: Stats };
  traits: Record<string, Record<Mode, Est>>; role: Role; edge: Record<Mode, Record<string, EdgeEst>> | null;
  shots: [number, number, number, number, number][]; areas: Record<Mode, { n: number; hours?: number; areas: Record<string, Area> }>; misses: Record<Mode, Misses>;
  finish?: Finish | null;
};
/** Finishing, game by game since 2023-24: [date, goals so far, league-scaled expected goals so far] (pipeline/export/finishing.py). */
export type Finish = { k: number; pts: [string, number, number][] };

export const posWord: Record<string, string> = { C: 'Center', L: 'Left wing', R: 'Right wing', D: 'Defenseman', G: 'Goalie' };
export const groupWord = { F: 'forwards', D: 'defensemen' } as const;
/** Who a rating compares him with: all forwards, centers or wingers only (where the two really differ), or defensemen. */
export const peerWord: Record<string, string> = { F: 'forwards', D: 'defensemen', C: 'centers', W: 'wingers' };
/**
 * Ratings that only count players who do enough of that thing (pipeline/metrics/players.py TRAITS minimums), so their
 * group is smaller than all forwards or defensemen. Name the group wherever a rank or percentile is shown.
 */
const POOL: Record<string, (w: string) => string> = {
  powerPlay: (w) => `power-play ${w}`,
  ppImpact: (w) => `power-play ${w}`,
  shThreat: (w) => `penalty-killing ${w}`,
  faceoffs: (w) => `${w} who take faceoffs`,
};
export const POOL_RULE: Record<string, Record<Mode, string>> = {
  powerPlay: { blend: '60+ minutes on the power play', season: '10+ minutes on the power play' },
  ppImpact: { blend: '60+ minutes on the power play', season: '10+ minutes on the power play' },
  shThreat: { blend: '30+ minutes killing penalties', season: '5+ minutes killing penalties' },
  faceoffs: { blend: '200+ faceoffs', season: '40+ faceoffs' },
};
/** Who a rating compares him with, in words: the position group, narrowed for ratings with a minimum. */
export const peerOf = (key: string, vs: string) => { const w = peerWord[vs] ?? vs; return POOL[key]?.(w) ?? w; };
export type Competition = Record<Mode, Record<'all' | 'home' | 'road', { v: number; pct: number } | null>>;
const sign = (v: number, d = 2) => `${v >= 0 ? '+' : '−'}${Math.abs(v).toFixed(d)}`;

/** `up` / `down`: how a comparison reads above and below the middle (EDGE measures are not better or worse, just more or less). */
/** `short`: the number with hockey's usual abbreviation (xG/60, SAT/60...; KJ, 2026-12-21), for cards and lists, always
 *  beside a tooltip; `say` keeps the full sentence for tooltips and prose. Every abbreviation is spelled out in `ABBR`. */
export type TraitInfo = { label: string; tip: string; lo: string; hi: string; say: (v: number) => string; short: (v: number) => string; group: string; raw?: (v: number) => string; rawShort?: (v: number) => string; up?: string; down?: string };
export const TRAITS: Record<string, TraitInfo> = {
  shooting: { group: 'Scoring', short: (v) => `${v.toFixed(1)} SAT/60`, label: 'Shooting volume', lo: 'Rarely shoots', hi: 'Fires away', say: (v) => `${v.toFixed(1)} shot attempts per 60 at 5-on-5`,
    tip: 'Shot attempts he takes himself per 60 minutes at 5-on-5, counting shots that are blocked or miss the net.' },
  chances: { group: 'Scoring', short: (v) => `${v.toFixed(2)} ixG/60`, label: 'Creating his own chances', lo: 'Few chances', hi: 'Dangerous', say: (v) => `${v.toFixed(2)} expected goals from his own shots per 60 at 5-on-5`,
    tip: 'How dangerous his own shots are, added up: expected goals from shots he takes, per 60 minutes at 5-on-5. Shot volume and shot location both count.' },
  finishing: { group: 'Scoring', short: (v) => `${sign(v, 1)} GAx/100 shots`, label: 'Finishing', lo: 'Below expected', hi: 'Sniper', say: (v) => `${sign(v, 1)} goals above expected per 100 shots`,
    tip: 'Goals he scores compared with what an average shooter would score from the same shots, per 100 shots on goal or wide (empty nets left out). Finishing takes a long time to tell apart from luck, so small samples are pulled hard toward average.' },
  playmaking: { group: 'Scoring', short: (v) => `${v.toFixed(2)} A1/60`, label: 'Setting up goals', lo: 'Rarely sets up', hi: 'Playmaker', say: (v) => `${v.toFixed(2)} first assists per 60 at 5-on-5`,
    tip: 'First assists (the last pass before a goal) per 60 minutes at 5-on-5.' },
  powerPlay: { group: 'Special teams', short: (v) => `${v.toFixed(2)} ixG/60`, label: 'Power-play chances', lo: 'Quiet', hi: 'Threat', say: (v) => `${v.toFixed(2)} expected goals from his own shots per 60 on the power play`,
    tip: 'Expected goals from shots he takes himself, per 60 minutes on the power play. Only rated for players with real power-play time. Passers on the power play rate lower here than their value; Power-play impact counts them.' },
  ppImpact: { group: 'Special teams', short: (v) => `${sign(v)} xG/60`, label: 'Power-play impact', lo: 'Along for the ride', hi: 'Makes it go',
    say: (v) => `adds ${sign(v)} expected goals per 60 to his team’s chances on the power play`,
    tip: 'How much better his team’s power play gets with him on it, in expected goals per 60 of 5-on-4 time, whoever takes the shot. It separates him from the rest of his unit and the penalty killers by comparing every power play since 2023-24, and starts each player from how well he creates chances at 5-on-5, so a few minutes of power-play time cannot make a rating on their own. Only rated for players with real power-play time.' },
  offImpact: { group: 'Driving play at 5-on-5', short: (v) => `${sign(v)} xG/60`, label: 'Creating chances', lo: 'Along for the ride', hi: 'Drives play',
    say: (v) => `adds ${sign(v)} expected goals per 60 to his team’s chances at 5-on-5`,
    rawShort: (v) => `${v.toFixed(2)} xGF/60`, raw: (v) => `his team creates ${v.toFixed(2)} expected goals per 60 at 5-on-5 with him on the ice, whoever he plays with or against`,
    tip: 'How much better his team’s chances get at 5-on-5 when he is on the ice, in expected goals per 60. It separates him from his linemates and opponents by comparing every shift since 2023-24, each player starting from where he stood at the end of last season, and allows for where shifts start and the score.' },
  defImpact: { group: 'Driving play at 5-on-5', short: (v) => (Math.abs(v) < 0.01 ? 'no measurable change' : `${v > 0 ? '−' : '+'}${Math.abs(v).toFixed(2)} xGA/60`), label: 'Preventing chances', lo: 'Chances against rise', hi: 'Shuts it down',
    rawShort: (v) => `${v.toFixed(2)} xGA/60`, raw: (v) => `opponents create ${v.toFixed(2)} expected goals per 60 at 5-on-5 with him on the ice, whoever he plays with or against`,
    say: (v) => (Math.abs(v) < 0.01 ? 'about average: no measurable change in the opponent’s chances at 5-on-5' : v > 0 ? `takes ${v.toFixed(2)} expected goals per 60 off the opponent’s chances at 5-on-5` : `opponents get ${Math.abs(v).toFixed(2)} more expected goals per 60 at 5-on-5 with him out there`),
    tip: 'How much he cuts the opponent’s chances at 5-on-5, in expected goals per 60, after accounting for his linemates, the opponents he faces (so facing top lines is not held against him), where his shifts start and the score. It sees chances, not the quality of defensive plays that public data does not record.' },
  shThreat: { group: 'Special teams', short: (v) => `${v.toFixed(2)} xGF/60`, label: 'Shorthanded threat', lo: 'Pure defense', hi: 'Power kill', say: (v) => `his team creates ${v.toFixed(2)} expected goals per 60 while killing penalties with him on the ice`,
    tip: 'Chances his team creates while shorthanded with him on the ice, in expected goals per 60 of penalty-kill time: the “power kill”. It holds up well from season to season, so it is a real skill, not luck. Only rated for players with real penalty-kill time.' },
  hits: { group: 'Physical and puck', short: (v) => `HIT score ${Math.round(v)}`, rawShort: (v) => `${v.toFixed(2)} HIT/60`, label: 'Hitting', lo: 'Avoids contact', hi: 'Physical', say: (v) => `a hitting score of ${Math.round(v)}`, raw: (v) => `${v.toFixed(2)} hits recorded per 60`,
    tip: 'Hits per 60 minutes, as an arena-adjusted score (100 is average for his position) because some arenas’ scorers count hits far more generously than others.' },
  blocks: { group: 'Physical and puck', short: (v) => `BLK score ${Math.round(v)}`, rawShort: (v) => `${v.toFixed(2)} BLK/60`, label: 'Shot blocking', lo: 'Rarely blocks', hi: 'Shot blocker', say: (v) => `a shot-blocking score of ${Math.round(v)}`, raw: (v) => `${v.toFixed(2)} blocked shots recorded per 60`,
    tip: 'Opponents’ shots he blocks per 60 minutes, as an arena-adjusted score (100 is average for his position).' },
  takeaways: { group: 'Physical and puck', short: (v) => `TK score ${Math.round(v)}`, rawShort: (v) => `${v.toFixed(2)} TK/60`, label: 'Takeaways', lo: 'Rare', hi: 'Puck thief', say: (v) => `a takeaway score of ${Math.round(v)}`, raw: (v) => `${v.toFixed(2)} takeaways recorded per 60`,
    tip: 'Times he takes the puck off an opponent per 60 minutes, as an arena-adjusted score (100 is average for his position). Scorers vary a lot on this one.' },
  drawsPenalties: { group: 'Penalties and faceoffs', short: (v) => `${v.toFixed(2)} drawn/60`, label: 'Drawing penalties', lo: 'Rarely', hi: 'Draws calls', say: (v) => `${v.toFixed(2)} penalties drawn per 60`,
    tip: 'Minor and major penalties called on opponents against him, per 60 minutes in all situations.' },
  discipline: { group: 'Penalties and faceoffs', short: (v) => `${v.toFixed(2)} taken/60`, label: 'Staying out of the box', lo: 'Often penalized', hi: 'Clean', say: (v) => `${v.toFixed(2)} penalties taken per 60`,
    tip: 'Minor and major penalties he takes per 60 minutes in all situations. Fewer is better. Misconducts and bench minors are left out.' },
  faceoffs: { group: 'Penalties and faceoffs', short: (v) => `FO score ${Math.round(v)}`, rawShort: (v) => `${v.toFixed(1)} FO%`, label: 'Faceoffs', lo: 'Loses draws', hi: 'Wins draws', say: (v) => `a faceoff score of ${Math.round(v)}`, raw: (v) => `wins ${v.toFixed(1)}% of his faceoffs`,
    tip: 'How often he wins the draw, as a score (100 is the average forward who takes faceoffs), adjusted for who he faces and when: a penalty killer’s draws are harder than a power-play man’s, and some centers keep drawing against the league’s best. Recorded shows the plain share he wins. Only rated for players who take faceoffs regularly.' },
};
export const GROUPS = ['Driving play at 5-on-5', 'Scoring', 'Special teams', 'Physical and puck', 'Penalties and faceoffs'];

export const EDGE: Record<string, TraitInfo> = {
  topSpeed: { group: 'EDGE', short: (v) => `${v.toFixed(1)} mph`, up: 'faster than', down: 'slower than', label: 'Top speed', lo: 'Slower', hi: 'Burner', say: (v) => `${v.toFixed(1)} mph at his fastest`, tip: 'His fastest skating speed, measured by the NHL’s puck and player tracking (NHL EDGE).' },
  bursts: { group: 'EDGE', short: (v) => `${v.toFixed(1)} bursts/60`, up: 'more often than', down: 'less often than', label: 'Fast bursts', lo: 'Rare', hi: 'Frequent', say: (v) => `${v.toFixed(1)} bursts over 20 mph per 60`, tip: 'How often he gets above 20 mph, per 60 minutes on the ice. Measured by NHL EDGE.' },
  shotSpeed: { group: 'EDGE', short: (v) => `${v.toFixed(1)} mph`, up: 'harder than', down: 'softer than', label: 'Hardest shot', lo: 'Softer', hi: 'Cannon', say: (v) => `${v.toFixed(1)} mph on his hardest shot`, tip: 'The speed of his hardest shot, measured by NHL EDGE.' },
  distance: { group: 'EDGE', short: (v) => `${v.toFixed(2)} miles/60`, up: 'farther than', down: 'less far than', label: 'Distance skated', lo: 'Shorter', hi: 'Covers ground', say: (v) => `${v.toFixed(2)} miles skated per 60`, tip: 'How far he skates per 60 minutes on the ice. Measured by NHL EDGE.' },
  oz: { group: 'EDGE', short: (v) => `${v.toFixed(1)}% OZ time`, up: 'more than', down: 'less than', label: 'Time in the offensive zone', lo: 'Defending', hi: 'Attacking', say: (v) => `${v.toFixed(1)}% of his even-strength time in the offensive zone`,
    tip: 'Share of his even-strength ice time the puck spends in the offensive zone. Measured by NHL EDGE. His linemates and his usage (who he plays against, where his shifts start) shape this a lot.' },
};

export { ordinal } from './format';
import { ordinal } from './format';
/** League-rank tag for the very best in a comparison group: 1st, 2nd, 3rd, Top 5, Top 10. Nothing below that. */
export const rankTag = (rank?: number, ok = true) => (!ok || !rank || rank > 10 ? null : rank <= 3 ? ordinal(rank) : rank <= 5 ? 'Top 5' : 'Top 10');
export const rankTip = (rank: number, of: number, label: string, vs: string) => `${rank === 1 ? 'The best' : `${ordinal(rank)}-best`} of ${of} ${vs} at ${label.toLowerCase()}.`;
/** Where a percentile sits, said from its own end so it never reads like a rank: 98 → "top 2%", 17 → "bottom 17%". */
export const topShare = (pct: number) => {
  const p = Math.round(pct);
  return p >= 45 && p <= 55 ? 'average' : p > 55 ? `top ${Math.max(1, 100 - p)}%` : `bottom ${Math.max(1, p)}%`;
};
export const most = (n: number) => (n === 1 ? 'most' : `${ordinal(n)}-most`);

/** Strengths and weak spots: confident departures from the position average, biggest first. */
/** This season's entry to show in place of a blended figure, or null to keep the entry as it is. */
export function here<T extends { v?: number | null }>(p: { games?: number }, season: T | null | undefined, mode: Mode): T | null {
  return mode === 'blend' && (p.games ?? 0) > 0 && season && season.v !== null && season.v !== undefined ? season : null;
}

export function standouts(p: Skater, mode: Mode) {
  const out: { key: string; info: TraitInfo; pct: number; v: number; est?: Est; edge?: boolean; vs: string; rank?: number; of: number }[] = [];
  for (const [key, info] of Object.entries(TRAITS)) {
    const e = p.traits[key]?.[mode];
    if (!e || !e.ok) continue;
    // Figures are always this season's (KJ, 2026-12-21: blending is for rankings and trends, never for figures); the
    // blend only picks and ranks the strengths. A player with no games this season keeps last season's figure.
    const n = here(p, p.traits[key]?.season, mode) ?? e;
    if ((e.pct >= 75 && e.lo >= 55) || (e.pct <= 25 && e.hi <= 45)) out.push({ key, info, pct: e.pct, v: n.index ?? n.v, est: { ...e, v: n.v, index: n.index, raw: n.raw }, vs: peerOf(key, e.vs ?? p.group), rank: e.rank, of: e.of });
  }
  for (const [key, info] of Object.entries(EDGE)) {
    const e = p.edge?.[mode]?.[key];
    if (!e || !e.ok) continue;
    const n = here(p, p.edge?.season?.[key], mode) ?? e;
    if (e.pct >= 85 || e.pct <= 15) out.push({ key, info, pct: e.pct, v: n.v, edge: true, vs: peerWord[e.vs ?? p.group], rank: e.rank, of: e.of });
  }
  const best = out.filter((x) => x.pct >= 50).sort((a, b) => b.pct - a.pct).slice(0, 4);
  const worst = out.filter((x) => x.pct < 50).sort((a, b) => a.pct - b.pct).slice(0, 4);
  return { best, worst };
}

export const roleTip: Record<string, string> = {
  Quarterback: 'Quarterback: the defenseman who runs the unit from the blue line.',
  Trigger: 'Trigger: the unit’s main shooter, with the most dangerous power-play shots on the team over this season and last.',
  Distributor: 'Distributor: the main passer, with the most first assists on the team’s power-play goals over this season and last.',
  'Net-front': 'Net-front: parks in front of the net. At least 40% of his power-play shots come from within 15 feet.',
  Point: 'Point: a second defenseman on the unit, alongside the quarterback.',
};

