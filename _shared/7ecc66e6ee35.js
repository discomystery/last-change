
  // Draws every finishing chart on the page at its real width, and again when the width changes.
  (() => {
    const NS = 'http://www.w3.org/2000/svg', Z = 1.2816;
    const el = (t, a, p) => { const e = document.createElementNS(NS, t); for (const k in a) e.setAttribute(k, a[k]); if (p) p.appendChild(e); return e; };
    const tx = (s, a, p) => { const t = el('text', a, p); t.textContent = s; return t; };
    const sgn = (n) => (n > 0 ? '+' + n : n < 0 ? '−' + -n : '0');
    const MON = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
    const day = (d) => `${MON[+d.slice(5, 7) - 1]} ${+d.slice(8, 10)}, ${d.slice(0, 4)}`;
    const season = (d) => { const y = +d.slice(0, 4) - (+d.slice(5, 7) < 8 ? 1 : 0); return `${y}-${String(y + 1).slice(2)}`; };
    function draw(fig) {
      const pts = JSON.parse(fig.dataset.pts), K = +fig.dataset.k, W = Math.round(fig.clientWidth); if (!W || pts.length < 2) return;
      if (fig.dataset.w === String(W)) return;
      fig.dataset.w = String(W);
      const narrow = W < 520, H = narrow ? 250 : 280, L = 46, R = 8, T = 12, B = 26;
      const est = pts.map(([d, g, x]) => [(g + K) / (x + K), Math.sqrt(g + K) / (x + K)]);
      const spread = Z / Math.sqrt(K);
      const lo = Math.min(0.8, ...est.map(([m, s]) => m - Z * s)) - 0.02, hi = Math.max(1.2, ...est.map(([m, s]) => m + Z * s)) + 0.02;
      const y = (v) => T + (hi - v) / (hi - lo) * (H - T - B);
      const x = (i) => L + i / (pts.length - 1) * (W - L - R);
      fig.textContent = '';
      const svg = el('svg', { viewBox: `0 0 ${W} ${H}`, width: W, height: H, class: 'fin-svg', 'aria-hidden': 'true' }, fig);
      for (let v = Math.ceil(lo * 10) / 10; v <= hi + 1e-9; v = Math.round((v + 0.1) * 10) / 10) {
        el('line', { x1: L, x2: W - R, y1: y(v), y2: y(v), class: Math.abs(v - 1) < 1e-9 ? 'fin-avg' : 'fin-grid' }, svg);
        tx(Math.abs(v - 1) < 1e-9 ? 'Average' : sgn(Math.round(100 * (v - 1))) + '%', { x: L - 6, y: y(v) + 4, 'text-anchor': 'end', class: 'fin-ax' }, svg);
      }
      for (const [v, w] of [[1 + spread, 'Top 10% of finishers'], [1 - spread, 'Bottom 10%']]) {
        el('line', { x1: L, x2: W - R, y1: y(v), y2: y(v), class: 'fin-ref' }, svg);
        tx(w, { x: W - R, y: y(v) - 6, 'text-anchor': 'end', class: 'fin-lab' }, svg);
      }
      let prev = null;
      pts.forEach((p, i) => {
        const s = season(p[0]); if (s === prev) return;
        if (prev !== null) el('line', { x1: x(i), x2: x(i), y1: T, y2: H - B, class: 'fin-grid' }, svg);
        const lab = narrow ? s.slice(2) : s, room = narrow ? 34 : 50;
        tx(lab, x(i) + 5 + room > W ? { x: W - R, y: H - 8, 'text-anchor': 'end', class: 'fin-yr' } : { x: x(i) + 5, y: H - 8, class: 'fin-yr' }, svg);
        prev = s;
      });
      const up = est.map(([m, s], i) => `${x(i).toFixed(1)} ${y(m + Z * s).toFixed(1)}`);
      const dn = est.map(([m, s], i) => `${x(i).toFixed(1)} ${y(m - Z * s).toFixed(1)}`).reverse();
      el('path', { d: `M${up.join(' L')} L${dn.join(' L')} Z`, class: 'fin-band' }, svg);
      el('path', { d: 'M' + est.map(([m], i) => `${x(i).toFixed(1)} ${y(m).toFixed(1)}`).join(' L'), class: 'fin-line' }, svg);
      const [mE] = est.at(-1);
      el('circle', { cx: x(pts.length - 1), cy: y(mE), r: 5.5, class: 'fin-dot' }, svg);
      // One invisible strip per game for the tooltip: where the line stood after that game.
      const w = (W - L - R) / Math.max(1, pts.length - 1);
      pts.forEach(([d, g, xg], i) => {
        const [m] = est[i], v = Math.round(100 * (m - 1));
        el('rect', { x: (x(i) - w / 2).toFixed(1), y: T, width: Math.max(1, w).toFixed(1), height: H - T - B, class: 'fin-hit',
          'data-tip': `After ${day(d)}: ${g} ${g === 1 ? 'goal' : 'goals'} on chances worth ${xg.toFixed(1)} since 2023-24. Best guess ${Math.abs(v) < 2 ? 'about average' : `${Math.abs(v)}% ${v > 0 ? 'more' : 'fewer'} goals than his chances are worth`}.` }, svg);
      });
    }
    const all = () => document.querySelectorAll('.fin-fig').forEach(draw);
    if (!window.lcFin) {
      window.lcFin = true;
      let t; addEventListener('resize', () => { clearTimeout(t); t = setTimeout(all, 150); });
      if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', all); else all();
    }
  })();
