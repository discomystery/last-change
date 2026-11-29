
  // "Show [both teams together | team] highlighting [line]": opens on every player of both teams in one ranked list,
  // each bar in his own team's colour (Sora, 2026-10-29). Picking one team shows its card and the line menu; picking a
  // line or pair fades everyone else and names how long the group played together. Pointing at a line tag does the
  // same in either view (in the shared list, only that team's line).
  (() => {
    const team = document.getElementById('sw-team');
    if (!team) return;
    const hl = document.querySelector('.sw-hl');
    const both = document.querySelector('.sw-team[data-team="all"]');
    const homes = [...document.querySelectorAll('.sw-team:not([data-team="all"])')].map((box) => ({
      box, list: box.querySelector('.sw-rows'), key: box.querySelector('.sw-key'),
      items: [...box.querySelectorAll('.sw-item')], units: [...box.querySelectorAll('.sw-unit')],
    }));
    const ranked = homes.flatMap((h) => h.items).sort((a, b) => b.dataset.s - a.dataset.s);
    const lineFor = (t) => document.querySelector(`.sw-line[data-team="${t}"]`);
    // The line picked in a box: its team's menu in a team card, the last tapped tag in the shared list.
    const picked = (box) => box === both ? (box.dataset.sel || '|').split('|') : [box.dataset.team, lineFor(box.dataset.team)?.value ?? ''];
    const mark = (box, t, key) => {
      box.classList.toggle('lit', !!key);
      box.querySelectorAll('.sw-item').forEach((r) => r.classList.toggle('on', !!key && r.dataset.t === t && (r.dataset.unit ?? '').split(' ').includes(key)));
      box.querySelectorAll('.sw-unit').forEach((p) => { p.hidden = !key || p.dataset.t !== t || p.dataset.unit !== key; });
    };
    let together = null;
    const show = () => {
      const all = team.value === 'all';
      if (all !== together) {
        together = all;
        if (all) { both.querySelector('.sw-key').before(...homes.flatMap((h) => h.units)); both.querySelector('.sw-rows').append(...ranked); }
        else homes.forEach((h) => { h.key.before(...h.units); h.list.append(...h.items); });
      }
      if (hl) hl.hidden = all;
      document.querySelectorAll('.sw-line').forEach((s) => { s.hidden = all || s.dataset.team !== team.value; });
      document.querySelectorAll('.sw-team').forEach((b) => {
        b.hidden = b.dataset.team !== team.value;
        if (!b.hidden) mark(b, ...picked(b));
      });
    };
    team.addEventListener('change', show);
    document.querySelectorAll('.sw-line').forEach((s) => s.addEventListener('change', show));
    document.querySelectorAll('.sw-tag').forEach((tag) => {
      const key = tag.dataset.key, t = tag.closest('.sw-item')?.dataset.t;
      if (!key) return;
      const box = () => tag.closest('.sw-team');
      tag.addEventListener('mouseenter', () => mark(box(), t, key));
      tag.addEventListener('mouseleave', () => mark(box(), ...picked(box())));
      tag.addEventListener('click', (e) => {
        e.stopPropagation();
        if (box() === both) both.dataset.sel = both.dataset.sel === `${t}|${key}` ? '' : `${t}|${key}`;
        else { const s = lineFor(t); s.value = s.value === key ? '' : key; }
        show();
      });
    });
    const dist = JSON.parse(document.getElementById('sw-dist')?.textContent || '{}');
    const draw = (lane) => {
      const at = (v) => Math.max(0, Math.min(100, 50 + (50 * v) / dist.m)).toFixed(1);
      const me = lane.querySelector('.me');
      const mine = parseFloat(me.style.left);
      let skipped = false;
      (dist[lane.dataset.k] || []).forEach((v) => {
        if (!skipped && Math.abs(at(v) - mine) < 0.05) { skipped = true; return; }
        const i = document.createElement('i'); i.style.left = at(v) + '%'; lane.insertBefore(i, me);
      });
      lane.classList.add('drawn');
    };
    // His breakdown cards, built on first open with the same markup (and scoped-style marker) the page itself uses.
    const parts = JSON.parse(document.getElementById('sw-parts')?.textContent || '[]');
    const LABEL = { sheet: 'Scoresheet', play: '5-on-5', special: 'Special teams', net: 'Saves' };
    const esc = (v) => String(v).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
    const dets = [...document.querySelectorAll('.sw-det')];
    const build = (det) => {
      const me = parts[dets.indexOf(det)];
      if (!me || det.querySelector('.sw-scs')) return;
      const cid = [...det.attributes].find((a) => /^data-(s-|astro-cid-)/.test(a.name));
      const c = cid ? ` ${cid.name}` : '';
      const tag = (n, inner, attrs = '') => `<${n}${attrs}${c}>${inner}</${n}>`;
      const cards = me.p.map(([k, v, at, rows, cols, rank]) => tag('div', [
        tag('p', tag('span', esc(LABEL[k])) + tag('b', esc(v)), ' class="sw-sch"'),
        tag('div', `<i class="me" style="left:${at}%"${c}></i>`, ` class="sw-lane" data-k="${k}" data-me="${me.id}" aria-hidden="true"`),
        tag('p', tag('span', 'Cost them') + tag('span', 'Swung it'), ' class="sw-ends" aria-hidden="true"'),
        tag('table', (cols ? tag('thead', tag('tr', cols.map((h) => tag('th', esc(h), ' scope="col"')).join(''))) : '')
          + tag('tbody', rows.map(([l, ...vs]) => tag('tr', tag('th', esc(l), ' scope="row"') + vs.map((x) => tag('td', esc(x))).join(''))).join('')), ' class="sw-tab"'),
        tag('p', tag('b', esc(rank)), ' class="sw-sen"'),
      ].join(''), ' class="sw-sc"'));
      det.insertAdjacentHTML('afterbegin', tag('div', cards.join(''), ' class="sw-scs"'));
    };
    // Tapping a player opens his breakdown (and closes any other); links inside the row still go to his page.
    document.querySelectorAll('.sw-row').forEach((row) => {
      const det = row.nextElementSibling;
      const toggle = () => {
        const open = row.getAttribute('aria-expanded') !== 'true';
        row.closest('.sw-rows').querySelectorAll('.sw-row[aria-expanded="true"]').forEach((o) => { o.setAttribute('aria-expanded', 'false'); o.nextElementSibling.hidden = true; o.parentElement.classList.remove('open'); });
        row.setAttribute('aria-expanded', String(open)); det.hidden = !open; row.parentElement.classList.toggle('open', open);
        if (open) { build(det); det.querySelectorAll('.sw-lane:not(.drawn)').forEach(draw); }
      };
      row.addEventListener('click', (e) => { if (!e.target.closest('a, .sw-tag')) toggle(); });
      row.addEventListener('keydown', (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); toggle(); } });
    });
    show();
  })();
