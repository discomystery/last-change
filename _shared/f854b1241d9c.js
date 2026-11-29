
  // The numbers: each bar starts even and leans to the team that had more once it is on screen. Without motion
  // (or before this runs) the bars simply show their split.
  (() => {
    const ropes = [...document.querySelectorAll('.rope')];
    if (!ropes.length || !document.documentElement.classList.contains('motion') || !('IntersectionObserver' in window)) return;
    ropes.forEach((r) => r.classList.add('mid'));
    const io = new IntersectionObserver((es) => {
      if (!es.some((e) => e.isIntersecting)) return;
      io.disconnect();
      ropes.forEach((r, i) => setTimeout(() => r.classList.remove('mid'), 150 + i * 140));
    }, { threshold: 0.4 });
    io.observe(ropes[0].closest('.tug'));
  })();

  // Run it again: deal the same 100 replays out in a random order, counting as they land, then let the dots slide back into their sorted seats.
  (() => {
    const btn = document.querySelector('.rp-again');
    const grid = document.querySelector('.replays');
    if (!btn || !grid) return;
    const dots = [...grid.children];
    const sorted = dots.map((d) => d.className);
    const nums = [...document.querySelectorAll('.rp-counts b')];
    const saved = nums.map((b) => b.textContent);
    const run = () => {
      if (!document.documentElement.classList.contains('motion') || btn.disabled) return;
      btn.disabled = true;
      // Close the button's tooltip so it doesn't sit over the dots while they land.
      setTimeout(() => document.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' })));
      const deal = sorted.map((c, i) => [c, Math.random(), i]).sort((a, b) => a[1] - b[1]);
      dots.forEach((d) => { d.className = 'rp-empty'; });
      const count = { 't-away': 0, 't-home': 0, tie: 0 };
      const show = () => nums.forEach((b) => { b.textContent = count[b.dataset.k]; });
      show();
      let n = 0;
      const step = () => {
        for (let k = 0; k < 2 && n < deal.length; k++, n++) {
          dots[n].className = `${deal[n][0]} rp-pop`;
          count[deal[n][0]]++;
        }
        show();
        if (n < deal.length) setTimeout(step, 28);
        else setTimeout(settle, 350);
      };
      const settle = () => {
        // FLIP: remember where each outcome sits now, put the sorted order back, then slide each dot from there.
        const from = deal.map(([, , seat], i) => [seat, dots[i].getBoundingClientRect()]);
        dots.forEach((d, i) => { d.className = sorted[i]; });
        let left = from.length;
        from.forEach(([seat, r], i) => {
          const to = dots[seat].getBoundingClientRect();
          const a = dots[seat].animate({ translate: [`${r.left - to.left}px ${r.top - to.top}px`, '0 0'] },
            { duration: 700, delay: Math.min(i, 60) * 4, easing: 'cubic-bezier(0.5, 0, 0.2, 1)', fill: 'backwards' });
          a.finished.catch(() => {}).then(() => {
            if (--left) return;
            nums.forEach((b, j) => { b.textContent = saved[j]; });
            btn.disabled = false;
          });
        });
      };
      setTimeout(step, 120);
    };
    btn.addEventListener('click', run);
    // The first time the dots come into view they are dealt out the same way. Until then they simply show,
    // so nothing is hidden if this never runs.
    if (document.documentElement.classList.contains('motion') && 'IntersectionObserver' in window) {
      const io = new IntersectionObserver((es) => { if (es.some((e) => e.isIntersecting)) { io.disconnect(); run(); } }, { threshold: 0.6 });
      io.observe(grid);
    }
  })();
