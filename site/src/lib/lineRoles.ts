// Role tags for lines and pairs on team pages (KJ, 2027-01-02): how the coach uses each group over the season, from
// pipeline/metrics/units.py (`role`, `cores`). A coaching choice, never a grade.
import { clock } from './format';

export type LineRole = { tag: string | null; vs_top: number | null; rotation: number | null; road_top: number | null; road_rotation: number | null; seconds: number; oz: number | null; team_oz: number | null; starts: number; stars?: boolean; vs_one?: number | null; one_rotation?: number | null };
export type LineCore = { ids: number[]; names: string[]; seconds: number; trio_seconds: number; thirds: { id: number; name: string; seconds: number }[] };

export const ROLE_WORD: Record<string, string> = {
  shutdown: 'Shutdown',
  best: 'Best on best',
  defensive: 'Defensive',
  offensive: 'Offensive',
  sheltered: 'Sheltered',
};

const MEANS: Record<string, string> = {
  shutdown: 'Sent out to shut down the other team’s top lines.',
  best: 'Sent out against the other team’s top lines.',
  defensive: 'Starts far more shifts in its own end than the team’s other {g}s.',
  offensive: 'Gets far more of the offensive-zone faceoffs than the team’s other {g}s.',
  sheltered: 'Easier minutes: more of the other team’s depth lines, more offensive-zone faceoffs.',
};

/** The tooltip, kept short (KJ, 2027-01-02): what the tag means and the one figure behind it. */
export const roleTip = (label: string, r: LineRole): string => {
  const g = label[0] === 'L' ? 'line' : 'pair';
  const mean = (MEANS[r.tag!] ?? '').replace('{g}', g);
  const top = r.vs_top != null && r.rotation != null ? `At home, ${r.vs_top}% of its 5-on-5 time is against top-two lines (${r.rotation}% with no line matching).` : '';
  const zone = r.oz != null && r.team_oz != null ? `${r.oz}% of its faceoff starts are in the offensive zone (team: ${r.team_oz}%).` : '';
  const figs = r.tag === 'defensive' || r.tag === 'offensive' ? [zone] : r.tag === 'best' ? [top] : [top, zone];
  return [mean, ...figs].filter(Boolean).join(' ');
};

/** The "On the stars" marker: the line and the pair that see the most of the other team's top line at home. */
export const starsTip = (r: LineRole): string =>
  `Faces the other team’s top line most at home: ${r.vs_one}% of its 5-on-5 time (${r.one_rotation}% with no line matching).`;

const list = (xs: string[]) => (xs.length < 2 ? xs.join('') : `${xs.slice(0, -1).join(', ')} and ${xs[xs.length - 1]}`);

/** The core pair line under a line's names, and its tooltip. */
export const coreText = (c: LineCore, games: number) => {
  const others = c.thirds.filter((t) => !c.ids.includes(t.id)).slice(0, 3);
  const tip = `${list(c.names)} have played ${clock(c.seconds)} together at 5-on-5 over the last ${games} games, with any third forward. This exact trio has played ${clock(c.trio_seconds)} of that.`
    + (others.length ? ` The third spot has gone to ${list(others.map((t) => `${t.name} (${clock(t.seconds)})`))}.` : '');
  return { pair: c.names.join(' and '), others: others.map((t) => t.name), tip };
};
