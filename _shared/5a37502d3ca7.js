
  // A link to #stats opens the fold.
  const openStats = () => { const f = document.getElementById('stats'); if (location.hash === '#stats' && f?.tagName === 'DETAILS') f.open = true; };
  openStats(); addEventListener('hashchange', openStats);
  document.querySelectorAll('.ldg-card').forEach((card) => {
    const g = card.querySelector('.ldg-g'), t = card.querySelector('.ldg-t');
    g?.addEventListener('change', () => card.querySelectorAll('.ldg').forEach((tb) => { tb.dataset.g = g.value; }));
    t?.addEventListener('change', () => card.querySelectorAll('.ldg-wrap').forEach((w) => { w.hidden = w.dataset.gt !== t.value; }));
  });
