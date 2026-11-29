
  // "Show [team]": opens on the visitor's own team when it played, otherwise the away team.
  (() => {
    const pick = document.getElementById('jobs-team');
    if (!pick) return;
    const mine = [...pick.options].find((o) => o.value === window.lcPrefs?.get('team'));
    if (mine) pick.value = mine.value;
    // Masonry: lay the cards of each visible list into two columns, each card going to the shorter column.
    const wide = window.matchMedia('(min-width: 760px)');
    const lay = (list) => {
      if (!list.offsetParent) return; // hidden (other team, or a closed fold): laid out when it is shown
      if (!list.cards) list.cards = [...list.children];
      list.replaceChildren();
      list.classList.toggle('mason', wide.matches);
      if (!wide.matches) { list.append(...list.cards); return; }
      const cols = [0, 1].map(() => { const c = document.createElement('li'); c.className = 'pcol'; list.append(c); return c; });
      for (const card of list.cards) {
        const [a, b] = cols;
        (b.offsetHeight < a.offsetHeight ? b : a).append(card);
      }
    };
    const layAll = () => document.querySelectorAll('.jblock:not([hidden]) .pcs').forEach(lay);
    const show = () => { document.querySelectorAll('.jblock').forEach((b) => { b.hidden = b.dataset.team !== pick.value; }); layAll(); };
    pick.addEventListener('change', show);
    document.querySelectorAll('.more-cards').forEach((d) => d.addEventListener('toggle', layAll));
    wide.addEventListener('change', layAll);
    document.fonts?.ready.then(layAll); // card heights change once the real fonts arrive
    show();
  })();
