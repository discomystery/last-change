
  // Runs once the page has loaded: the sections it tracks come after this menu in the page.
  const secnavStart = () => {
    const pick = document.getElementById('secnav-pick');
    if (!pick) return;
    const bar = document.querySelector('.secnav-bar');
    const row = document.querySelector('.secnav-pills');
    const names = [...row.querySelectorAll('a')];
    const labels = names.map((a) => a.textContent);
    const ids = [...pick.options].map((o) => o.value);
    const secs = ids.map((id) => document.getElementById(id));
    const next = bar.querySelector('.secnav-next');
    const reduce = matchMedia('(prefers-reduced-motion: reduce)').matches;
    pick.addEventListener('change', () => {
      const el = document.getElementById(pick.value);
      if (el) el.scrollIntoView({ behavior: reduce ? 'auto' : 'smooth', block: 'start' });
    });
    // Each track: where its dots sit along it (centre of each name on the row, evenly spaced on phones).
    const tracks = [];
    if (row.classList.contains('pinned')) tracks.push({ box: row, xs: () => names.map((a) => a.offsetLeft + a.offsetWidth / 2) });
    const dots = bar.querySelector('.secnav-dots');
    tracks.push({ box: dots, xs: () => ids.map((_, i) => (ids.length > 1 ? (dots.clientWidth * i) / (ids.length - 1) : 0)) });
    const lay = () => tracks.forEach((t) => {
      const x = t.xs();
      t.x = x;
      t.ticks = [...t.box.querySelectorAll('.secnav-tick')];
      t.ticks.forEach((d, i) => (d.style.left = x[i] + 'px'));
      const line = t.box.querySelector('.secnav-line');
      line.style.left = x[0] + 'px';
      line.style.width = x[x.length - 1] - x[0] + 'px';
      t.box.querySelector('.secnav-fill').style.left = x[0] + 'px';
    });
    let queued = false, cur = -1;
    const update = () => {
      queued = false;
      const visible = getComputedStyle(bar).display !== 'none';
      const reach = scrollY + (visible ? bar.offsetHeight : row.offsetHeight) + 40;
      // Page position of each section's top; a missing section borrows the one before it.
      let prev = 0;
      const tops = secs.map((s) => (prev = s ? s.getBoundingClientRect().top + scrollY : prev));
      let i = 0;
      tops.forEach((t, k) => { if (t <= reach) i = k; });
      const atEnd = scrollY + innerHeight >= document.documentElement.scrollHeight - 2;
      // How far through the section being read: the puck sits between its dot and the next one.
      let f = i;
      if (atEnd) f = i = ids.length - 1;
      else if (i < ids.length - 1 && tops[i + 1] > tops[i]) f = i + Math.min(1, Math.max(0, (reach - tops[i]) / (tops[i + 1] - tops[i])));
      if (reach < tops[0]) f = 0;
      tracks.forEach((t) => {
        if (!t.x) return;
        const k = Math.floor(f), b = Math.min(k + 1, t.x.length - 1);
        const px = t.x[k] + (t.x[b] - t.x[k]) * (f - k);
        t.box.querySelector('.secnav-puck').style.translate = `${px}px 0`;
        t.box.querySelector('.secnav-fill').style.width = Math.max(0, px - t.x[0]) + 'px';
        t.ticks.forEach((d, j) => d.classList.toggle('past', j <= f + 0.001));
      });
      if (i === cur) return;
      cur = i;
      if (document.activeElement !== pick) pick.value = ids[i];
      next.textContent = i < ids.length - 1 ? 'Next: ' + labels[i + 1] : '';
      names.forEach((a, k) => a.classList.toggle('here', k === i));
      const here = names[i];
      if (here && row.classList.contains('pinned')) {
        const want = here.offsetLeft - row.clientWidth / 2 + here.offsetWidth / 2;
        if (Math.abs(row.scrollLeft - want) > 4) row.scrollTo({ left: want, behavior: reduce ? 'auto' : 'smooth' });
      }
    };
    // Fade whichever side of the row has names out of view.
    const edges = () => {
      const max = row.scrollWidth - row.clientWidth;
      row.classList.toggle('more-l', max > 2 && row.scrollLeft > 2);
      row.classList.toggle('more-r', max > 2 && row.scrollLeft < max - 2);
    };
    row.addEventListener('scroll', edges, { passive: true });
    const refresh = () => { lay(); cur = -1; update(); edges(); };
    addEventListener('scroll', () => { if (!queued) { queued = true; requestAnimationFrame(update); } }, { passive: true });
    if ('ResizeObserver' in window) { const ro = new ResizeObserver(refresh); ro.observe(row); ro.observe(dots); }
    else addEventListener('resize', refresh);
    if (document.fonts) document.fonts.ready.then(refresh);
    refresh();
  };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', secnavStart);
  else secnavStart();
