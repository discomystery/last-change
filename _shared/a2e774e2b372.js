
  (() => {
    const box = document.getElementById('ppx');
    if (!box) return;
    const pick = document.getElementById('ppx-team');
    if (pick) {
      // Opens on the visitor's own team when it had a power play, otherwise the visitors.
      const mine = [...pick.options].find((o) => o.value === window.lcPrefs?.get('team'));
      if (mine) pick.value = mine.value;
      const show = () => box.querySelectorAll('.ppx-block').forEach((b) => { b.hidden = b.dataset.team !== pick.value; });
      pick.addEventListener('change', show);
      show();
    }
    // A power play to the chart: its band is outlined and the chart stops at its end. Tapping it again lets go.
    const rows = [...box.querySelectorAll('.ppl > li')];
    let chosen = null;
    const choose = (li) => {
      chosen = chosen === li ? null : li;
      rows.forEach((r) => r.classList.toggle('sel', r === chosen));
      const d = chosen ? { a: +chosen.dataset.a, b: +chosen.dataset.b, h: +chosen.dataset.h } : null;
      document.dispatchEvent(new CustomEvent('lc-flow-pp', { detail: d }));
    };
    rows.forEach((li) => li.addEventListener('click', (e) => {
      // the arrow opens the power play's shots, chances and goals both ways; it doesn't move the chart
      const x = e.target.closest('.ppl-x');
      if (x) { const open = x.getAttribute('aria-expanded') !== 'true'; x.setAttribute('aria-expanded', String(open)); li.querySelector('.ppl-more').hidden = !open; li.classList.toggle('open', open); return; }
      if (e.target.closest('a, .term, .ppl-more')) return;
      choose(li);
    }));
    // the chart's moment back here: the power play under it lights up
    document.addEventListener('lc-flow-at', (e) => {
      const t = e.detail?.t;
      rows.forEach((r) => r.classList.toggle('now', t != null && t >= +r.dataset.a && t < +r.dataset.b));
    });
    document.addEventListener('lc-flow-pp-clear', () => { chosen = null; rows.forEach((r) => r.classList.remove('sel')); });
  })();
