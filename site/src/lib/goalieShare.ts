// The goalie share card's data (lib/shareCard.ts goalieCard), built at build time from goalies.json for one goalie:
// his stats this season (blending is for rankings, never figures: KJ, 2026-12-21), the league chart, save % by kind of shot, workload, rebound control and his nights. Used by the
// player page (SharePlayer.astro) and the team page's Goalies section (ShareGoalies.astro).
import { cardColours } from './teams';
import { ordinal } from './players';
import goalieData from '../../public/data/goalies.json';
import type { GoalieCardData, ScaleLane } from './shareCard';
import { rateOf } from './goalieRate';

type Args = { name: string; number: number | null; sub: string; team: string; goalie: { name: string; blend: any; season?: any } | null | undefined; asOf: string };

export function goalieCard(a: Args): GoalieCardData | null {
  const b = a.goalie?.blend;
  if (!b || !(b.starts > 0)) return null;
  // Figures are this season's (last season's for a goalie who hasn't played yet, whose blend is last season alone);
  // ranks and lanes count last season too until he has 20 starts (lib/goalieRate.ts), as on the pages.
  const cur = a.goalie!.season && a.goalie!.season.starts > 0 ? a.goalie!.season : null;
  const g = cur ?? b;
  const r = cur ? rateOf({ blend: b, season: cur }, 'blend') : b;
  const poolMode = r === cur ? 'season' : 'blend';
  type G = { name: string; blend: any };
  const gd = goalieData as unknown as { min_starts: { blend: number; season: number }; league: { x: number; y: number; name: string; team: string }[]; teams: Record<string, G[]> };
  const mates = (gd.teams[a.team] ?? []).filter((x) => x.name !== a.goalie!.name && x.blend.xga60 != null && x.blend.gsax60 != null);
  // The league chart, scaled exactly as on team pages (Quadrant.astro): ranges from the league's goalies, the median
  // goalie's team in the middle across, zero up and down, the vertical range padded by 22% of its span. A goalie
  // outside the league's range (too few starts to be in it) is kept on the chart's edge.
  const lg = gd.league;
  const gx = lg.map((q) => q.x), gy = lg.map((q) => Math.abs(q.y));
  const x0 = Math.min(...gx) - 0.1, x1 = Math.max(...gx) + 0.1, yMax = Math.max(...gy) + 0.1;
  const xMid = [...gx].sort((a, b) => a - b)[Math.floor(lg.length / 2)];
  const yHi = yMax + 0.22 * 2 * yMax, yLo = -yHi;
  const edge = (v: number) => Math.min(100, Math.max(0, v));
  const X = (v: number) => edge(Math.round((1000 * (v - x0)) / (x1 - x0)) / 10), Y = (v: number) => edge(Math.round((1000 * (yHi - v)) / (yHi - yLo)) / 10);
  const lastName = (n: string) => n.split('. ').slice(-1)[0];
  // The chart places everyone over this season and last, like the pages' chart.
  const quad = b.xga60 != null && b.gsax60 != null ? {
    mid: [X(xMid), Y(0)] as [number, number],
    league: lg.filter((q) => q.team !== a.team).map((q) => [X(q.x), Y(q.y)] as [number, number]),
    mates: mates.map((m) => [X(m.blend.xga60), Y(m.blend.gsax60), lastName(m.name)] as [number, number, string]),
    me: [X(b.xga60), Y(b.gsax60), lastName(a.goalie!.name)] as [number, number, string],
  } : null;
  // Save % by kind of shot against every goalie with enough starts: league dots, teammates as rings, him as the dot.
  const pool = Object.entries(gd.teams).flatMap(([t, list]) => list.map((x) => ({ ...x, team: t }))).filter((x: any) => x[poolMode]?.starts >= gd.min_starts[poolMode]);
  const svOf = (x: any, key: string) => (key === 'all' ? x.sv : x.tiers?.[key]?.sv) as number | null;
  const f3 = (v: number) => v.toFixed(3).replace(/^0/, '');
  const sv = ([['all', 'All shots'], ['low', 'Low-danger'], ['medium', 'Medium-danger'], ['high', 'High-danger']] as const).flatMap(([key, label]) => {
    const mine = svOf(r, key), shown = svOf(g, key);
    if (mine == null || shown == null) return [];
    const others = pool.filter((x) => !(x.team === a.team && x.name === a.goalie!.name)).map((x: any) => ({ v: svOf(x[poolMode], key), team: x.team })).filter((x) => x.v != null) as { v: number; team: string }[];
    const vals = [...others.map((x) => x.v), mine];
    const mu = vals.reduce((a, b) => a + b, 0) / vals.length;
    const span = Math.max(...vals.map((v) => Math.abs(v - mu))) * 1.04 || 1;
    const P = (v: number) => Math.round(10 * (50 + (50 * (v - mu)) / span)) / 10;
    return [{ label, val: f3(shown), rank: `${ordinal(1 + others.filter((x) => x.v > mine).length)} of ${vals.length}`,
      dots: others.filter((x) => x.team !== a.team).map((x) => P(x.v)), mates: others.filter((x) => x.team === a.team).map((x) => P(x.v)), me: P(mine) }];
  });
  const pct = (k: string) => r.pct?.[k] as number | null | undefined;
  const lane = (k: string, label: string, ends: [string, string]): ScaleLane[] => (pct(k) == null ? [] : [{ label, rank: `${ordinal(pct(k)!)} pct`, pct: pct(k)!, ends }]);
  const bins = g.bins as number[];
  const sg = (v: number) => (Math.abs(v) < 0.05 ? '0.0' : `${v > 0 ? '+' : '−'}${Math.abs(v).toFixed(1)}`);
  return {
    name: a.name, number: a.number, sub: a.sub, label: cur ? 'This season' : 'Last season', own: cardColours(a.team, a.team).own[a.team], asOf: a.asOf,
    stats: [[g.starts, 'Starts'], [g.sv == null ? '–' : f3(g.sv), 'Sv%'], [sg(g.gsax), 'GSAx'], ...(g.qs == null ? [] : [[`${g.qs}%`, 'Quality starts'] as [string, string]])],
    quad, sv,
    work: [...lane('busy', 'How busy he is', ['Quiet', 'Under siege']), ...lane('danger', 'Shot danger', ['Sheltered', 'Exposed'])],
    reb: lane('rebounds', 'Rebound control', ['Loose', 'Smothers it'])[0] ?? null,
    night: bins?.length === 6 ? [bins[0] + bins[1], bins[2] + bins[3], bins[4] + bins[5]] : null, starts: g.starts,
  };
}
