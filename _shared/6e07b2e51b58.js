
  // Name card: his sweater number spins up like a scoreboard and lands, while the stats count up to their totals.
  // Motion only; the number and stats are already on the page if this never runs. The real number stays where it is,
  // hidden, while one rolling column sits exactly over each of its digits (same spot, same width, same baseline), so
  // the number neither moves nor changes its spacing when the roll is swapped back for the plain text.
  (() => {
    const root = document.documentElement;
    const pn = document.querySelector('.phead .pnum');
    if (!root.classList.contains('motion') || !pn) return;
    const num = pn.textContent.trim();
    const text = pn.firstChild;
    if (!/^\d+$/.test(num) || !text || text.nodeType !== 3) return;
    const cells = [...document.querySelectorAll('.phead .pstats tbody td')].filter((td) => /^\d+$/.test(td.textContent.trim()));
    const final = cells.map((td) => +td.textContent.trim());
    pn.style.visibility = 'hidden';
    cells.forEach((td) => { td.textContent = '0'; });
    // Digits are measured once the display font is in, or the columns would sit where the fallback font put them.
    // This script runs before the font has even been asked for, so ask for it by name rather than trusting fonts.ready.
    // (The computed `font` shorthand comes back empty here because of the variation settings, so it is spelled out.)
    const cs = getComputedStyle(pn);
    const fonts = document.fonts ? document.fonts.load(`${cs.fontStyle} ${cs.fontWeight} ${cs.fontSize} ${cs.fontFamily}`, num).then(() => document.fonts.ready) : Promise.resolve();
    fonts.catch(() => {}).then(() => {
      const box = pn.getBoundingClientRect();
      const start = text.textContent.indexOf(num);
      const range = document.createRange();
      const at = [...num].map((_, i) => { range.setStart(text, start + i); range.setEnd(text, start + i + 1); return range.getBoundingClientRect(); });
      const roll = document.createElement('span');
      roll.style.cssText = 'position:absolute;inset:0;visibility:visible;letter-spacing:0';
      let longest = 0;
      const cols = [...num].map((d, i) => {
        // A window one line tall over the digit, clipped top and bottom only, so wider digits rolling past are not cut.
        const w = document.createElement('span');
        w.style.cssText = `position:absolute;top:0;height:1em;left:${at[i].left - box.left}px;width:${at[i].width}px;clip-path:inset(0 -1em);line-height:1`;
        const c = document.createElement('span');
        c.style.cssText = 'display:block;transition:transform 1.2s cubic-bezier(0.2, 0.75, 0.2, 1)';
        const loops = 1 + i;
        for (let l = 0; l <= loops; l++) for (let k = 0; k < 10; k++) { const s = document.createElement('span'); s.textContent = k; s.style.cssText = 'display:block;height:1em;white-space:nowrap'; c.append(s); }
        const dur = 1.1 + i * 0.35;
        longest = Math.max(longest, dur);
        c.style.transitionDuration = dur + 's';
        c.dataset.to = String(loops * 10 + +d);
        w.append(c);
        roll.append(w);
        return c;
      });
      pn.append(roll);
      requestAnimationFrame(() => requestAnimationFrame(() => {
        cols.forEach((c) => { c.style.transform = `translateY(-${c.dataset.to}em)`; });
        const t0 = performance.now();
        const step = (t) => {
          const k = Math.min(1, (t - t0) / 1300);
          const e = 1 - Math.pow(1 - k, 3);
          cells.forEach((td, i) => { td.textContent = String(Math.round(final[i] * e)); });
          if (k < 1) requestAnimationFrame(step);
        };
        requestAnimationFrame(step);
        setTimeout(() => { roll.remove(); pn.style.visibility = ''; }, longest * 1000 + 100);
      }));
    });
  })();
