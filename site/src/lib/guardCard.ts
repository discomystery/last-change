// "Defensive matchups" (KJ, 2027-01-02; first called "Who guarded whom"): how the home team spent its defense with the last change. One renderer for the
// post-game card (components/GuardCard.astro, at build time, from guard/{id}.json) and the live page
// (components/LiveGuard.astro, in the browser, from the live file's `notes.guard`), so both look the same.
// Data from pipeline/metrics/guarding.py. 100 = plain rotation. Styles are global with a `gdc-` prefix (GuardCard.astro).

export type Guard = { id: number; vs: number; sec: number };
export type Threat = { id: number; sec: number; share: number; att: number; guards: Guard[] };
export type GuardData = { sec: number; threats: Threat[]; bands: (number | null)[]; names: Record<string, string>;
  habit?: [number, number] | null; takeaway?: string | null };

const LO = 80, HI = 120;  // the lane's ends, in attention points
const esc = (s: string) => s.replace(/&/g, '&amp;').replace(/"/g, '&quot;').replace(/</g, '&lt;').replace(/>/g, '&gt;');
const clock = (s: number) => `${Math.floor(Math.round(s) / 60)}:${String(Math.round(s) % 60).padStart(2, '0')}`;
const pos = (v: number) => (100 * (Math.min(HI, Math.max(LO, v)) - LO)) / (HI - LO);
const poss = (n: string) => (n.endsWith('s') ? `${n}’` : `${n}’s`);

export function attWords(v: number) {
  if (v >= 110) return 'much heavier defense than plain rotation';
  if (v >= 104) return 'heavier defense than plain rotation';
  if (v > 96) return 'about plain rotation';
  if (v > 90) return 'lighter defense than plain rotation';
  return 'much lighter defense than plain rotation';
}

/** The card's inner HTML. `nick` = the home team's nickname ("Red Wings"), `oppNick` the visitors'; `href` links a
 * player's name to his page when he has one; `habitMin` = home games before the club's habit is drawn. */
export function guardHtml(g: GuardData, nick: string, oppNick: string, href: (id: number) => string | null = () => null, habitMin = 5): string {
  const name = (id: number) => g.names[String(id)] ?? String(id);
  const link = (id: number) => {
    const h = href(id);
    return h ? `<a class="plink" href="${esc(h)}">${esc(name(id))}</a>` : esc(name(id));
  };
  const habit = g.habit && g.habit[1] >= habitMin ? g.habit : null;
  const rows = g.threats.map((t, i) => {
    const guards = t.guards.map((x) => {
      const on = t.sec ? x.vs / t.sec : 0;
      const rot = g.sec ? x.sec / g.sec : 0;
      const tip = `${name(x.id)} was on the ice for ${clock(x.vs)} of ${name(t.id)}’s ${clock(t.sec)} at 5-on-5 (${Math.round(100 * on)}%). He played ${Math.round(100 * rot)}% of the game at 5-on-5, so plain rotation would give about that.`;
      return `<span class="gdc-g" tabindex="0" data-tip="${esc(tip)}">${link(x.id)} <b>${Math.round(100 * on)}%</b></span>`;
    }).join('<span class="sep"> · </span>');
    const tip = `${name(t.id)} had ${clock(t.sec)} at 5-on-5. While he was on, the ${esc(nick)} sent ${attWords(t.att)}: ${Math.round(t.att)}, where 100 is what they spent over the whole game.`;
    const hab = i === 0 && habit ? `<i class="gdc-hab" style="--v:${pos(habit[0]).toFixed(1)}"></i>` : '';
    return `<div class="gdc-row">
      <div class="gdc-who"><span class="gdc-name">${link(t.id)}</span><span class="gdc-t">${clock(t.sec)} at 5-on-5</span></div>
      <div class="gdc-lane" role="img" aria-label="${esc(`${name(t.id)}: ${Math.round(t.att)}, ${attWords(t.att)}`)}"><i class="gdc-avg"></i>${hab}<i class="gdc-dot" style="--v:${pos(t.att).toFixed(1)}"></i></div>
      <div class="gdc-val"><span class="term" tabindex="0" data-tip="${esc(tip)}">${Math.round(t.att)}</span></div>
      <div class="gdc-guards">${guards ? `<span class="gdc-gl">Primary matchup</span>${guards}` : ''}</div>
    </div>`;
  }).join('');
  const bw = ["Top threats", "Middle", "Bottom"];
  const tier = ['most dangerous', 'middle', 'least dangerous'];
  const btip = (i: number) => `Defense the ${nick} sent out during the ${tier[i]} third of the ${poss(oppNick)} 5-on-5 ice time, ranked by how dangerous their skaters are. 100 = plain rotation.`;
  const bands = g.bands.every((b) => b != null)
    ? `<p class="gdc-bands"><span class="mini-h">Defense allocation</span>${g.bands.map((b, i) => `<span class="gdc-b term" tabindex="0" data-tip="${esc(btip(i))}">${bw[i]} <b>${Math.round(b as number)}</b></span>`).join('')}</p>`
    : '';
  const key = `<p class="gdc-key"><span class="k-dot">Tonight</span>${habit ? `<span class="k-ref" data-tip="${esc(`The ${poss(nick)} average against the visitors’ top threat over ${habit[1]} home games`)}">Usual at home (${Math.round(habit[0])})</span>` : ''}<span class="k-avg">100 = rotation</span></p>`;
  return `${g.takeaway ? `<p class="gdc-take">${esc(g.takeaway)}</p>` : ''}
    <div class="gdc-head"><span class="mini-h">The ${esc(poss(oppNick))} top threats</span><span class="gdc-ends"><span>Lighter</span><span>Heavier defense</span></span><span></span><span class="mini-h">Primary matchup</span></div>
    <div class="gdc-rows">${rows}</div>${key}${bands}`;
}
