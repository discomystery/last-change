// Post-game report cards ("Did they do their job?" and the goalie cards under In net), as HTML text. The page
// carries only the section around them; the browser fetches data/jobs/{id}.json and draws the cards with these
// functions (components/PlayerJobs.astro), which keeps about 100 KB of repeated card markup out of every post-game
// page. Same markup and wording the cards had when they were written into the page.
import { peerOf } from './players';
import { signed } from './format';

type Opp = { note: string; f: number; rec: { verdict: Job['verdict']; usual: string; bench: string; text: string } };
export type Job = { opp?: Opp; key: string; label: string; why: 'role' | 'strength' | 'core'; pct: number | null; vs?: string; per_game?: string; verdict: 'held' | 'partly' | 'missed' | 'na'; text: string; unit: string; tonight?: string; usual?: string; bench?: string; bench_is?: string };
type Pill = 'huge' | 'big' | 'did' | 'mixed' | 'didnt' | 'rough';
export type Card = { id: number; name: string; team: string; pos: string; toi: string; toi5: string; toi_pp: string; toi_pk: string; box: { g: number; a: number; pm: number; sog: number; hits: number; blocks: number; xgf: number; xga: number; sa: number; ga: number; sv: number | null; gsax: number; high: string }; jobs: Job[]; summary: 'did' | 'mixed' | 'didnt' | null; night: 'huge' | 'big' | 'good' | 'rough' | null; night_why: string | null; pill: Pill; pill_rec?: Pill };
export type Note = { id: number; name: string; team: string; key: string; label: string; text: string };
export type Jobs = { game_id: number; away: string; home: string; players: Card[]; stood_out: Note[] };

const mark = { held: '✓', partly: '≈', missed: '✕', na: '–' } as const;
const verdictWord = { held: 'Did it', partly: 'Partly', missed: 'Didn’t', na: 'Can’t judge' } as const;
const pillWord = { huge: 'Huge night', big: 'Big night', did: 'Did his job', mixed: 'Mixed night', didnt: 'Off night', rough: 'Rough night' } as const;
const pillClass = { huge: 'huge', big: 'did', did: 'did', mixed: 'mixed', didnt: 'didnt', rough: 'rough' } as const;
const posWord: Record<string, string> = { C: 'Center', L: 'Left wing', R: 'Right wing', D: 'Defenseman', G: 'Goalie' };

const esc = (s: unknown) => String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
const term = (tip: string, text: string) => `<span class="term" tabindex="0" data-tip="${esc(tip)}">${esc(text)}</span>`;

const whyTag = (j: Job) => (j.why === 'role' ? 'Relied on' : 'Better than most'); // goalies' jobs ('core') carry no tag
const whyTip = (j: Job) => {
  if (j.key === 'pp') return `He has averaged ${j.per_game} a game on the power play coming into this game.`;
  if (j.key === 'pk') return `He has averaged ${j.per_game} a game killing penalties coming into this game.`;
  if (j.why === 'role') return 'He takes plenty of faceoffs for his team.';
  const base = j.key === 'offImpact' || j.key === 'defImpact' ? 'over every season before this one since 2023-24, after allowing for linemates and opponents' : 'going into this game, this season blended with last';
  return `Better than ${j.pct}% of ${peerOf(j.key, j.vs ?? 'F')} ${base}.`;
};
// When the whole game and his usual jobs disagree, say so in plain words rather than letting either read as the verdict.
const nightNote = (c: Card) => {
  const quiet = c.summary === 'mixed' || c.summary === 'didnt';
  if (c.night === 'huge' && c.pill === 'big') return '. Huge on the scoresheet, but he came up short on his usual responsibilities.';
  if ((c.night === 'huge' || c.night === 'big') && c.pill === 'mixed') return '. A good scoresheet, but he came up short on his usual responsibilities.';
  if ((c.night === 'huge' || c.night === 'big') && quiet) return '. A strong game, even if he didn’t handle all of his usual responsibilities.';
  if (c.night === 'good') return c.pill === 'big' ? ', on top of handling his usual responsibilities.' : ', so it counts for more.';
  if (c.night === 'rough' && c.summary === 'did') return ', though he still handled his usual responsibilities.';
  return '.';
};

/** A player's name, linked when `href` gives his page. */
export const nameLink = (id: number, name: string, href: (id: number) => string | null) => {
  const h = href(id);
  return h ? `<a class="plink" href="${esc(h)}">${esc(name)}</a>` : `<span>${esc(name)}</span>`;
};

const pill = (p: Pill, extra = '') => `<span class="pc-sum${extra} ${pillClass[p]}">${p === 'huge' ? '★ ' : ''}${pillWord[p]}</span>`;
const vmark = (v: Job['verdict'], extra = '') => `<span class="job-v${extra} v-${v}" role="img" aria-label="${verdictWord[v]}">${mark[v]}</span>`;
const cell = (dt: string, dd: string) => `<div><dt>${dt}</dt><dd>${dd}</dd></div>`;

export function cardHtml(c: Card, side: (team: string) => string, href: (id: number) => string | null) {
  const cls = ['card', 'pc', `t-${side(c.team)}`, !c.jobs.length && 'bare'].filter(Boolean).join(' ');
  const adj = c.jobs.some((j) => j.opp) ? ' data-adj="competition"' : '';
  const pills = c.pill_rec && c.pill_rec !== c.pill ? pill(c.pill, ' a-adj') + pill(c.pill_rec, ' a-raw') : pill(c.pill);
  const share = `<button type="button" class="share-btn icon" data-share="night" data-id="${c.id}" aria-label="Share ${esc(c.name)}’s night" data-tip="Share his night"><svg viewBox="0 0 16 16" width="15" height="15" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M8 10V2.5M5 5.3 8 2.3l3 3M3.5 8.5v4.5h9V8.5"/></svg></button>`;
  const night = c.night && c.night_why ? `<p class="pc-night">${esc(c.night_why[0].toUpperCase() + c.night_why.slice(1) + nightNote(c))}</p>` : '';
  const b = c.box;
  const first = cell(esc(posWord[c.pos] ?? c.pos), term(c.pos === 'G' ? 'Time in net.' : `All situations. At 5-on-5: ${c.toi5}. Power play: ${c.toi_pp}. Penalty kill: ${c.toi_pk}.`, c.toi));
  const box = c.pos === 'G'
    ? [cell('Shots', String(b.sa)), cell('Saves', String(b.sa - b.ga)), cell('Sv%', b.sv == null ? '–' : b.sv.toFixed(3).replace(/^0/, '')),
      cell(term(`The shots he faced were worth ${b.xga.toFixed(2)} expected goals: what an average goalie would have allowed on them.`, 'xGA'), b.xga.toFixed(1)),
      cell(term('Goals saved above expected: the expected goals he faced minus the goals he allowed. Above zero is better than an average goalie.', 'GSAx'), signed(b.gsax)),
      cell(term('Saves on dangerous shots (a 15% or better chance of scoring), out of how many he faced.', 'Dangerous'), esc(b.high))].join('')
    : [cell('G', String(b.g)), cell('A', String(b.a)),
      cell(term('Plus-minus, as the NHL counts it: goals for minus goals against while he was on the ice, leaving out power-play goals.', '+/−'), b.pm > 0 ? `+${b.pm}` : b.pm < 0 ? `−${-b.pm}` : '0'),
      cell(term(`Expected goals at 5-on-5 with him on the ice: ${b.xgf.toFixed(2)} for his team, ${b.xga.toFixed(2)} against, adjusted for score and venue. It counts the chances, not just the goals.`, 'xGF–xGA'), `${b.xgf.toFixed(1)}–${b.xga.toFixed(1)}`),
      cell('Shots', String(b.sog)), cell('Hits', String(b.hits)), cell('Blocks', String(b.blocks))].join('');
  const jobs = c.jobs.map((j) => {
    const v = j.opp && j.opp.rec.verdict !== j.verdict ? vmark(j.verdict, ' a-adj') + vmark(j.opp.rec.verdict, ' a-raw') : vmark(j.verdict);
    const why = j.why !== 'core' ? `<span class="job-why term" tabindex="0" data-tip="${esc(whyTip(j))}">${whyTag(j)}</span>` : '';
    const unit = j.verdict === 'na' ? (j.why === 'core' ? 'Too few shots to judge' : 'Too little time to judge') : j.unit;
    let n = '';
    if (j.verdict !== 'na') {
      const tail = j.opp && j.key === 'faceoffs'
        ? `<span class="a-adj">expected <span class="term job-adj" tabindex="0" data-tip="${esc(`What he would win in these draws at his usual level, allowing for where they were taken, which side of the dot he was on and who he faced. ${j.opp.note} As recorded, he usually wins ${j.opp.rec.usual} of his draws.`)}">${esc(j.usual)}</span></span><span class="a-raw">expected ${esc(j.opp.rec.usual)}</span>`
        : j.opp
        ? `<span class="a-adj">expected ${esc(j.opp.rec.usual)} · <span class="term job-adj" tabindex="0" data-tip="${esc(`Adjusted for tonight’s opponent. ${j.opp.note} Against an average team: ${j.opp.rec.usual}.`)}">adj. ${esc(j.usual)}</span></span><span class="a-raw">expected ${esc(j.opp.rec.usual)}</span>`
        : `<span>${j.key === 'high' || j.key === 'routine' ? 'expected to save' : 'expected'} ${esc(j.usual)}</span>`;
      n = `<span class="job-n"><strong>${esc(j.tonight)}</strong>${tail}</span>`;
    }
    return `<li class="job ${j.verdict}" tabindex="0" data-tip="${esc(j.text)}">${v}<span class="job-l">${esc(j.label)} ${why}<span class="job-u">${esc(unit)}</span></span>${n}</li>`;
  }).join('');
  return `<li class="${cls}"${adj}><div class="pc-top"><span class="pc-name"><i></i>${nameLink(c.id, c.name, href)}</span><span class="pc-end">${pills}${share}</span></div>${night}<dl class="pc-box">${first}${box}</dl><ul class="pc-jobs">${jobs}</ul></li>`;
}

export function noteHtml(s: Note, side: (team: string) => string, href: (id: number) => string | null) {
  return `<li class="card t-${side(s.team)}"><p class="news-h"><span class="pc-name"><i></i>${nameLink(s.id, s.name, href)}</span><span class="news-l">${esc(s.label)}</span></p><p>${esc(s.text)}</p></li>`;
}
