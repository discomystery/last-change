// Role tags for lines and pairs on team pages (KJ, 2027-01-02): how the coach uses each group over the season, from
// pipeline/metrics/units.py (`role`, `cores`). A coaching choice, never a grade.
import { clock } from './format';

export type LineRole = { tag: string | null; vs_top: number | null; rotation: number | null; road_top: number | null; road_rotation: number | null; seconds: number; oz: number | null; team_oz: number | null; starts: number };
export type LineCore = { ids: number[]; names: string[]; seconds: number; trio_seconds: number; thirds: { id: number; name: string; seconds: number }[] };

export const ROLE_WORD: Record<string, string> = {
  shutdown: 'Shutdown',
  best: 'Best on best',
  defensive: 'Defensive',
  offensive: 'Offensive',
  sheltered: 'Sheltered',
};

const MEANS: Record<string, (g: string) => string> = {
  shutdown: (g) => `The ${g} the coach sends out against the other team’s best, and in its own end.`,
  best: (g) => `The coach sends this ${g} out against the other team’s top lines, without keeping it to its own end.`,
  defensive: (g) => `This ${g} starts far more of its shifts in its own end than the team’s other ${g}s.`,
  offensive: (g) => `This ${g} gets far more of the offensive-zone faceoffs than the team’s other ${g}s.`,
  sheltered: (g) => `Easier minutes: this ${g} plays more against the other team’s depth lines and gets plenty of offensive-zone faceoffs.`,
};

/** The tooltip: what the tag means, then the two season figures behind it. */
export const roleTip = (label: string, r: LineRole): string => {
  const g = label[0] === 'L' ? 'line' : 'pair';
  const parts = [MEANS[r.tag!]?.(g) ?? ''];
  if (r.vs_top != null && r.rotation != null) {
    const road = r.road_top != null && r.road_rotation != null ? ` On the road, where the other coach gets the last change, it’s ${r.road_top}% against ${r.road_rotation}%.` : '';
    parts.push(`In home games this season, where the coach gets the last change, ${r.vs_top}% of its 5-on-5 time has come against the other team’s top two forward lines, where it would be about ${r.rotation}% with no line matching.${road}`);
  }
  if (r.oz != null && r.team_oz != null) parts.push(`Of the shifts it starts on a faceoff in either end, ${r.oz}% begin in the offensive zone (the team’s ${g}s: ${r.team_oz}%).`);
  parts.push('How the coach uses it, not how good it is.');
  return parts.join(' ');
};

const list = (xs: string[]) => (xs.length < 2 ? xs.join('') : `${xs.slice(0, -1).join(', ')} and ${xs[xs.length - 1]}`);

/** The core pair line under a line's names, and its tooltip. */
export const coreText = (c: LineCore, games: number) => {
  const others = c.thirds.filter((t) => !c.ids.includes(t.id)).slice(0, 3);
  const tip = `${list(c.names)} have played ${clock(c.seconds)} together at 5-on-5 over the last ${games} games, with any third forward. This exact trio has played ${clock(c.trio_seconds)} of that.`
    + (others.length ? ` The third spot has gone to ${list(others.map((t) => `${t.name} (${clock(t.seconds)})`))}.` : '');
  return { pair: c.names.join(' and '), others: others.map((t) => t.name), tip };
};
