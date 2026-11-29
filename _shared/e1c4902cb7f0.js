
  (() => {
    const host = document.getElementById('next');
    const me = host.dataset.team, base = host.dataset.base;
    const names = JSON.parse(document.getElementById('team-names').textContent);
    const games = JSON.parse(document.getElementById('team-games').textContent).map((g) => ({ ...g, t: new Date(g.start) })).sort((a, b) => a.t - b.t);
    window.lcLive.watch(games);
    const MC = JSON.parse(document.getElementById('mcol').textContent);
    const colourOf = (a, g) => (a === g.away ? MC.s[`${g.away}@${g.home}`] : null) ?? MC.c[a];
    const el = (tag, cls, text) => { const n = document.createElement(tag); if (cls) n.className = cls; if (text != null) n.textContent = text; return n; };
    const time = new Intl.DateTimeFormat(undefined, { hour: 'numeric', minute: '2-digit' });
    const RECAPS = new Set(JSON.parse(document.getElementById('team-recaps').textContent));
    const PREVIEWS = Object.fromEntries(JSON.parse(document.getElementById('team-previews').textContent).map((id) => [id, 'Preview']));
    const now = new Date();
    const next = games.find((g) => !g.final && g.t > new Date(now - 4 * 3600e3));
    // Next game and latest post-game as two ticket stubs, each one opening its preview or post-game page (same as home).
    const places = JSON.parse(document.getElementById('team-places').textContent);
    const tickets = [];
    if (next) {
      const when = [el('strong', 'lv-clock', time.format(next.t)), ` · ${next.venue ?? ''}`];
      if (!PREVIEWS[next.id]) when.push(el('br'), 'Preview opens a week before the game');
      tickets.push(window.lcTicket(next, { eyebrow: 'Next game', href: PREVIEWS[next.id] ? `${base}preview/${next.id}/` : null, sub: when, colour: colourOf }));
    }
    const last = [...games].reverse().find((g) => g.final && RECAPS.has(g.id));
    if (last) {
      const [ms, ts] = last.home === me ? [last.hs, last.as] : [last.as, last.hs];
      const opp = last.home === me ? last.away : last.home;
      tickets.push(window.lcTicket(last, { eyebrow: 'Latest post-game', href: `${base}recap/${last.id}/`, sub: [`${ms > ts ? 'Won' : 'Lost'} ${last.home === me ? 'against' : 'at'} ${places[opp] ?? opp}`], colour: colourOf }));
    }
    if (tickets.length) document.getElementById('tickets').replaceChildren(...tickets);
    else document.getElementById('tickets').replaceWith(el('p', 'next-meta', 'No upcoming games on the schedule.'));
  })();
