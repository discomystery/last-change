// Where a team's goal difference comes from, in five parts (pipeline/export/behind.py), over any stretch of its season:
// the whole season, the last ten, the last N games or every game since a date (KJ, 2026-12-13). Shared by the team
// page's "Behind the record" card and the team Compare page; reads no data file, so browser scripts can import it.

/** One game: [date, 5-on-5 chances, special-teams chances, finishing, goaltending, empty-net goals, goal difference]. */
export type GameParts = [string, number, number, number, number, number, number];
type Key = 'ev' | 'st' | 'fin' | 'gk' | 'en';

// The five parts of a goal difference, in the order the card lists them.
export const PARTS: [Key, string, string][] = [
  ['ev', 'Chances at 5-on-5', 'Expected goals for minus against at 5-on-5: the goal difference their chances would usually bring.'],
  ['st', 'Chances on special teams', 'Expected goals for minus against on the power play, the penalty kill and other uneven strengths.'],
  ['fin', 'Shooting', 'Goals scored minus the expected goals of their shots, empty nets left out. Above zero, they have scored more than their chances usually bring.'],
  ['gk', 'Goaltending', 'Expected goals against minus goals allowed, empty nets left out. Above zero, their goalies have stopped more than the chances usually allow.'],
  ['en', 'Empty-net goals', 'Goals scored into an empty net minus goals allowed into theirs.'],
];
export const pp3 = (x: number) => x.toFixed(3).replace(/^0/, '').replace(/^-0/, '-');
export const signed = (x: number, dp = 1) => (Math.abs(x) < 0.05 ? '0' : `${x > 0 ? '+' : '−'}${Math.abs(x).toFixed(dp)}`);

export type Span = { kind: 'season' | 'last' | 'since'; n?: number; date?: string };

/** The games inside a stretch. */
export const within = (games: GameParts[], s: Span) =>
  s.kind === 'last' ? games.slice(-Math.max(1, s.n ?? 10)) : s.kind === 'since' && s.date ? games.filter((g) => g[0] >= s.date!) : games;

/** The five parts and the goal difference added up over some games. */
export const total = (games: GameParts[]) => {
  const t = { ev: 0, st: 0, fin: 0, gk: 0, en: 0, gd: 0 };
  for (const g of games) { t.ev += g[1]; t.st += g[2]; t.fin += g[3]; t.gk += g[4]; t.en += g[5]; t.gd += g[6]; }
  return t;
};

/** The parts as the card's rows (bars on one scale `max`, so two teams' cards can share it). */
export function rows(t: ReturnType<typeof total>, max = Math.max(1, ...PARTS.map(([k]) => Math.abs(t[k])), Math.abs(t.gd))) {
  const w = (v: number) => (50 * Math.abs(v)) / max;
  const esc = (s: string) => s.replace(/"/g, '&quot;');
  return PARTS.map(([k, label, tip]) => `<li><span class="bh-name term" tabindex="0" data-tip="${esc(tip)}">${label}</span><span class="bh-bar"><i class="${t[k] < 0 ? 'neg' : ''}" style="--w:${w(t[k])}%"></i></span><span class="bh-v">${signed(t[k], k === 'en' ? 0 : 1)}</span></li>`).join('')
    + `<li class="bh-total"><span class="bh-name">Goal difference</span><span class="bh-bar"><i class="${t.gd < 0 ? 'neg' : ''}" style="--w:${w(t.gd)}%"></i></span><span class="bh-v">${signed(t.gd, 0)}</span></li>`;
}
export const scaleOf = (...ts: ReturnType<typeof total>[]) => Math.max(1, ...ts.flatMap((t) => [...PARTS.map(([k]) => Math.abs(t[k])), Math.abs(t.gd)]));

const MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
export const shortDay = (d: string) => `${MON[+d.slice(5, 7) - 1]} ${+d.slice(8, 10)}`;

/** The stretch picker's markup: "Over [the whole season / the last 10 games / the last [N] games / every game since [date]]". */
export const pickerHtml = (id: string) => `<div class="pick gd-pick" id="${id}"><span>Over</span>
  <select data-gd="kind" aria-label="Which games to add up"><option value="season">the whole season</option><option value="10">the last 10 games</option><option value="n">the last …</option><option value="since">every game since …</option></select>
  <span class="gd-n" hidden><input type="number" data-gd="n" min="1" max="82" step="1" value="20" inputmode="numeric" aria-label="Number of games" /> games</span>
  <span class="gd-d" hidden><input type="date" data-gd="date" aria-label="First game to count" /></span></div>`;

/** Wire a picker: calls `draw` with the chosen stretch now and on every change. `first` is the season's first game date,
 *  `last` its latest, used as the date box's bounds and to start it a month back. */
export function wirePicker(box: HTMLElement, first: string, last: string, draw: (s: Span) => void) {
  const kind = box.querySelector<HTMLSelectElement>('[data-gd="kind"]')!;
  const n = box.querySelector<HTMLInputElement>('[data-gd="n"]')!;
  const date = box.querySelector<HTMLInputElement>('[data-gd="date"]')!;
  date.min = first; date.max = last;
  if (!date.value) { const d = new Date(`${last}T12:00:00Z`); d.setUTCDate(d.getUTCDate() - 30); const v = d.toISOString().slice(0, 10); date.value = v < first ? first : v; }
  const span = (): Span => kind.value === 'season' ? { kind: 'season' } : kind.value === '10' ? { kind: 'last', n: 10 }
    : kind.value === 'n' ? { kind: 'last', n: Math.max(1, Math.round(+n.value || 1)) } : { kind: 'since', date: date.value || first };
  const go = () => {
    (box.querySelector('.gd-n') as HTMLElement).hidden = kind.value !== 'n';
    (box.querySelector('.gd-d') as HTMLElement).hidden = kind.value !== 'since';
    draw(span());
  };
  kind.addEventListener('change', go); n.addEventListener('input', go); date.addEventListener('change', go);
  go();
}

/** The card's foot line for a stretch. */
export const footFor = (games: GameParts[], s: Span) => {
  if (!games.length) return 'No games in that stretch.';
  const nG = `${games.length} ${games.length === 1 ? 'game' : 'games'}`;
  const range = s.kind === 'season' ? nG : `${nG}, ${shortDay(games[0][0])} to ${shortDay(games[games.length - 1][0])}`;
  return `${range}. The five parts add up to the goal difference, shootouts left out.`;
};
