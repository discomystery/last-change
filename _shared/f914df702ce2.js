
      // The two ticket stubs (styles above) for home and team pages: next game and latest post-game, each a link.
      // g: a schedule game with t (Date); final games carry as/hs and end. colour(abbr, g) gives a team's colour.
      window.lcTicket = (g, { eyebrow, href, sub, colour }) => {
        const el = (tag, cls, text) => { const n = document.createElement(tag); if (cls) n.className = cls; if (text != null) n.textContent = text; return n; };
        const card = el(href ? 'a' : 'div', 'card tk');
        if (href) card.href = href;
        const stub = el('div', 'tk-stub');
        stub.append(el('span', null, g.t.toLocaleDateString(undefined, { weekday: 'short' })), el('span', 'tk-d', String(g.t.getDate())), el('span', null, g.t.toLocaleDateString(undefined, { month: 'short' })));
        const ab = (a) => { const s = el('span', 'tk-ab', a); const c = colour(a, g); if (c) s.style.setProperty('--team', c); return s; };
        const row = el('p', 'tk-m');
        if (g.final) {
          row.append(ab(g.away), el('span', 'tk-sc', String(g.as)), el('span', 'tk-dash', '–'), el('span', 'tk-sc', String(g.hs)), ab(g.home));
          if (g.end && g.end !== 'REG') row.append(el('span', 'tk-end', g.end));
          row.setAttribute('aria-label', `${g.away} ${g.as}, ${g.home} ${g.hs}${g.end && g.end !== 'REG' ? ` (${g.end})` : ''}`);
        } else {
          row.append(ab(g.away), ...window.lcLive.middle(), ab(g.home));
          card.dataset.live = g.id;
        }
        const main = el('div', 'tk-main');
        main.append(el('span', 'eyebrow', eyebrow), row);
        if (sub) { const p = el('p', 'tk-sub'); p.append(...sub); main.append(p); }
        card.append(stub, main);
        window.lcLive.paint(card);
        return card;
      };

    