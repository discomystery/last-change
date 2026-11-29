
  // Draws every season-by-season chart on the page at its real width, and again when the width changes.
  (() => {
    const NS = 'http://www.w3.org/2000/svg';
    const el = (t, a, p) => { const e = document.createElementNS(NS, t); for (const k in a) e.setAttribute(k, a[k]); if (p) p.appendChild(e); return e; };
    const tx = (s, a, p) => { const t = el('text', a, p); t.textContent = s; return t; };
    const sign = (v, d) => { const r = Math.abs(v).toFixed(d); return Number(r) === 0 ? r : (v > 0 ? '+' : '−') + r; };
    const ord = (n) => { const s = ['th', 'st', 'nd', 'rd'], v = n % 100; return n + (s[(v - 20) % 10] || s[v] || s[0]); };
    function draw(fig) {
      const C = (window.lcWarCloud || {})[fig.dataset.g]; if (!C) return;
      const me = JSON.parse(fig.dataset.me), W = Math.round(fig.clientWidth); if (!W) return;
      const narrow = W < 520, H = narrow ? 280 : 320, L = 34, R = 8, T = 10, B = narrow ? 38 : 40;
      // The scale covers the middle 98% of every season's cloud and his whole range; the rare season past it sits on the edge.
      const q = (vals, f) => vals[Math.min(vals.length - 1, Math.floor(f * vals.length))] ?? 0;
      const lo = Math.min(-1, Math.floor(Math.min(...C.v.map((v) => q(v, 0.01)), ...me.map((m) => m.lo))));
      const hi = Math.max(2, Math.ceil(Math.max(...C.v.map((v) => q(v, 0.99)), ...me.map((m) => m.hi))));
      const y = (v) => T + (hi - Math.max(lo, Math.min(hi, v))) / (hi - lo) * (H - T - B);
      const n = C.years.length, step = (W - L - R) / n, cx = (i) => L + step * (i + 0.5);
      fig.textContent = '';
      const svg = el('svg', { viewBox: `0 0 ${W} ${H}`, width: W, height: H, class: 'wvs-svg', 'aria-hidden': 'true' }, fig);
      for (let v = lo; v <= hi; v++) {
        if (v !== 0) el('line', { x1: L, x2: W - R, y1: y(v), y2: y(v), class: 'wvs-grid' }, svg);
        tx(v === 0 ? '0' : sign(v, 0), { x: L - 8, y: y(v) + 4, 'text-anchor': 'end', class: 'wvs-ax' }, svg);
      }
      el('line', { x1: L, x2: W - R, y1: y(0), y2: y(0), class: 'wvs-zero' }, svg);
      C.v.forEach((vals, i) => {
        let s = 7 + i * 101;
        const rnd = () => { s = (s * 16807) % 2147483647; return s / 2147483647; };
        const half = step * 0.38, med = vals[Math.floor(vals.length / 2)] ?? 0, sd = 0.9;
        for (const v of vals) {
          const dens = Math.exp(-((v - med) ** 2) / sd);
          el('circle', { cx: (cx(i) + (rnd() * 2 - 1) * half * (0.2 + 0.8 * dens)).toFixed(1), cy: y(v).toFixed(1), r: narrow ? 1.7 : 2, class: 'wvs-c' }, svg);
        }
        const name = C.years[i], m = me.find((x) => x.name === name);
        tx(narrow ? name.slice(2) : name + (name === C.now ? ' so far' : ''), { x: cx(i), y: H - B + 18, 'text-anchor': 'middle', class: 'wvs-yr' }, svg);
        if (m) tx(`${m.gp} GP`, { x: cx(i), y: H - B + 33, 'text-anchor': 'middle', class: 'wvs-ax' }, svg);
      });
      const at = (m) => [cx(C.years.indexOf(m.name)), y(m.r)];
      const runs = []; let run = [];
      C.years.forEach((name) => { const m = me.find((x) => x.name === name); if (m) run.push(m); else if (run.length) { runs.push(run); run = []; } });
      if (run.length) runs.push(run);
      for (const r of runs) if (r.length > 1) el('path', { d: 'M' + r.map((m) => at(m).map((v) => v.toFixed(1)).join(' ')).join(' L'), class: 'wvs-line' }, svg);
      for (const m of me) {
        const [x0, y0] = at(m);
        el('line', { x1: x0, x2: x0, y1: y(m.lo), y2: y(m.hi), class: 'wvs-rng' }, svg);
        el('circle', { cx: x0, cy: y0, r: 6.5, class: m.now ? 'wvs-me open' : 'wvs-me', tabindex: 0,
          'data-tip': `${m.name}${m.now ? ' so far' : ''}: ${sign(m.war, 2)} wins above replacement in ${m.gp} games, ${sign(m.r, 1)} per 82 (likely ${sign(m.lo, 1)} to ${sign(m.hi, 1)}). ${ord(m.rank)} of ${m.of} ${fig.dataset.who === 'forward' ? 'forwards' : 'defensemen'} in total.` }, svg);
      }
    }
    const all = () => document.querySelectorAll('.wvs-fig').forEach(draw);
    if (!window.lcWvs) {
      window.lcWvs = true;
      let t; addEventListener('resize', () => { clearTimeout(t); t = setTimeout(all, 150); });
      if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', all); else all();
    }
  })();
