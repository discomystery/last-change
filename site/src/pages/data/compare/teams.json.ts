// Everything the team Compare page (teams/compare.astro) draws, for all 32 clubs, in one file the browser fetches once
// two clubs are picked: the standings line, the league's own season totals (this season and last), every regular-season
// game of last season and this one (score, 5-on-5 chances weighted for score and home ice, from trend.json, plus the
// game's id for this season so results link to post-game pages), the last ten games with the power-play counts from
// the post-game files, upcoming games (with a preview flag), and each style trait already put into words, since the
// wording functions in lib/traits can't travel to the browser. Plus each game's five parts of the goal difference
// (behind.json), so the page can add them up over any stretch.
import teams from '../../../../public/data/teams.json';
import fingerprints from '../../../../public/data/fingerprints.json';
import schedule from '../../../../public/data/schedule.json';
import previewIndex from '../../../../public/data/previews/index.json';
import recapIndex from '../../../../public/data/recaps/index.json';
import { fpInfo, fpGroups, rawWords, scoreTraits, elevenNote } from '../../../lib/traits';
import { trendFor } from '../../../lib/trend';
import { behind } from '../../../lib/behind';

const statFiles = import.meta.glob('../../../../public/data/stats/teams.json', { eager: true, import: 'default' }) as Record<string, any>;
const stats = Object.values(statFiles)[0] as { cols: string[]; seasons: Record<string, any[][]> } | undefined;
const recapFiles = import.meta.glob<{ default: any }>('../../../../public/data/recaps/2*.json', { eager: true });

const LAST = 10;
const round = (v: number, d = 3) => Math.round(v * 10 ** d) / 10 ** d;

export function GET() {
  const season: number = (schedule as any).season;
  const recaps = new Map(Object.values(recapFiles).map((f) => [f.default.game_id as number, f.default]));
  const hasRecap = new Set((recapIndex as any).games.map((g: any) => g.id as number));
  const hasPreview = new Set((previewIndex as any[]).map((g) => g.id as number));
  const sched = (schedule as any).games as { id: number; start: string; date: string; home: string; away: string; final: boolean; hs?: number; as?: number; end?: string }[];
  // This season's game ids by club, date and opponent, so trend rows (which carry no id) can link to their games.
  const idOf = new Map<string, number>();
  for (const g of sched) { idOf.set(`${g.home}|${g.date}|${g.away}`, g.id); idOf.set(`${g.away}|${g.date}|${g.home}`, g.id); }

  // Official season totals by club, as objects keyed by the column names.
  const official: Record<string, Record<string, Record<string, number>>> = {};
  for (const [s, rows] of Object.entries(stats?.seasons ?? {})) for (const r of rows) {
    const o = Object.fromEntries(stats!.cols.map((c, i) => [c, r[i]]));
    (official[o.team] ??= {})[s] = o;
  }

  const fpT = (fingerprints as any).teams as Record<string, any>;
  const ready = ((fingerprints as any).ready as string[]).filter((k) => fpInfo[k]);
  const words = (key: string, e: any, abbr: string) => {
    if (!e || e.pct == null || (e.raw !== undefined && e.index == null)) return null;
    const info = fpInfo[key];
    const o: any = { pct: e.pct, lo: e.lo ?? e.pct, hi: e.hi ?? e.pct, rank: e.rank, say: info.say(scoreTraits.has(key) ? e.index : e.v) + (scoreTraits.has(key) ? ' (100 is average)' : '') };
    if (e.raw !== undefined) { o.rawSay = `${e.raw.toFixed(1)} ${rawWords[key] ?? ''}`.trim(); o.rawRank = e.raw_rank; }
    return o;
  };

  const out: Record<string, any> = {};
  for (const t of teams as any[]) {
    const a = t.abbr;
    const tr = trendFor(a);
    const games = ((tr?.t.games ?? []) as any[]).map((g) => {
      const [date, opp, home, gf, ga, end, xf, xa, s] = g;
      const id = s === season ? idOf.get(`${a}|${date}|${opp}`) ?? null : null;
      return [date, opp, home ? 1 : 0, gf, ga, end, round(xf, 2), round(xa, 2), s, id && hasRecap.has(id) ? id : null];
    });
    const now = games.filter((g) => g[8] === season);
    const last = now.slice(-LAST);
    // Power play over the last ten from the post-game files (the league's own counts), when every one of them has it.
    let pp: [number, number] | null = [0, 0], pk: [number, number] | null = [0, 0];
    for (const g of last) {
      const n = g[9] ? recaps.get(g[9])?.numbers : null;
      if (!n?.[a] || !n?.[g[1]] || pp === null || pk === null) { pp = pk = null; continue; }
      pp = [pp[0] + n[a].pp_goals, pp[1] + n[a].pp_opps];
      pk = [pk[0] + n[g[1]].pp_goals, pk[1] + n[g[1]].pp_opps];
    }
    const fp = fpT[a];
    const traits: Record<string, any> = {};
    for (const k of ready) {
      const d = fp?.dims?.[k];
      if (!d) continue;
      traits[k] = { blend: words(k, d.blend, a), season: words(k, d.season, a), note: k === 'depth' && fp.lineup?.habit ? elevenNote(fp.lineup) : null };
    }
    const upcoming = sched.filter((g) => !g.final && (g.home === a || g.away === a)).map((g) => [g.id, g.start, g.home === a ? g.away : g.home, g.home === a ? 1 : 0, hasPreview.has(g.id) ? 1 : 0]);
    out[a] = {
      abbr: a, name: t.name, place: t.place, nick: t.nick, conf: t.conference, div: t.division, div_rank: t.div_rank, league_rank: t.league_rank,
      w: t.w, l: t.l, otl: t.otl, gp: t.gp, pts: t.pts, pt_pct: t.pt_pct, streak: t.streak, coach: t.coach,
      stats: official[a] ?? {}, games, pp, pk, traits, upcoming, parts: behind?.teams?.[a]?.games ?? [],
    };
  }

  // Each club's share of the 5-on-5 chances over its last ten, ranked among the 32, as on previews.
  const share = (gs: any[]) => { const f = gs.reduce((s, g) => s + g[6], 0), x = gs.reduce((s, g) => s + g[7], 0); return f + x ? f / (f + x) : null; };
  const shares = Object.values(out).map((t: any) => [t.abbr, share(t.games.filter((g: any) => g[8] === season).slice(-LAST))] as const);
  const sorted = shares.filter(([, v]) => v != null).sort((x, y) => (y[1] as number) - (x[1] as number));
  for (const [a, v] of shares) out[a].l10rank = v == null ? null : sorted.findIndex(([b]) => b === a) + 1;

  const groups = fpGroups.filter((g) => ready.some((k) => fpInfo[k].group === g));
  const traitInfo = ready.map((k) => ({ key: k, label: fpInfo[k].label, tip: fpInfo[k].tip, group: fpInfo[k].group, lo: fpInfo[k].lo, hi: fpInfo[k].hi, raw: scoreTraits.has(k) && !!rawWords[k] }));
  return new Response(JSON.stringify({ season, window: LAST, band: trendFor('CAR')?.band ?? null, groups, traits: traitInfo, teams: out }), { headers: { 'Content-Type': 'application/json' } });
}
