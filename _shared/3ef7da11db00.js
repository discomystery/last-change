
  // The map heats up the first time it comes into view: areas darken one at a time, quietest first, and each
  // count ticks up once its area is in. Motion only; without it (or before this runs) the map simply shows.
  // One copy of this runs per map on the page, so the setup is guarded to happen once.
  if (!window.lcAreaHeat) {
    window.lcAreaHeat = true;
    const start = () => {
      if (!document.documentElement.classList.contains('motion') || !('IntersectionObserver' in window)) return;
      const ease = (k) => 1 - Math.pow(1 - k, 3);
      const tween = (ms, f) => { const t0 = performance.now(); const step = (t) => { const k = Math.min(1, (t - t0) / ms); f(ease(k)); if (k < 1) requestAnimationFrame(step); }; requestAnimationFrame(step); };
      const heat = (fig) => {
        const areas = [...fig.querySelectorAll('.am-area')];
        const s0 = areas.map((a) => parseFloat(a.style.getPropertyValue('--s')) || 0);
        const texts = new Map([...fig.querySelectorAll('.am-labels text')].map((t) => [t.dataset.i, t]));
        const order = areas.map((_, i) => i).sort((a, b) => s0[a] - s0[b]);
        const gap = Math.min(110, 1500 / order.length);
        areas.forEach((a) => a.style.setProperty('--s', '0'));
        texts.forEach((t) => { t.style.opacity = '0'; });
        order.forEach((i, n) => setTimeout(() => {
          tween(500, (k) => areas[i].style.setProperty('--s', String(s0[i] * k)));
          const t = texts.get(areas[i].dataset.i);
          if (!t) return;
          const full = t.textContent;
          const m = full.match(/\d+/);
          setTimeout(() => {
            t.style.transition = 'opacity 0.3s';
            t.style.opacity = '';
            if (m) tween(450, (k) => { t.textContent = full.replace(m[0], String(Math.round(+m[0] * k))); });
          }, 250);
        }, 150 + n * gap));
      };
      const io = new IntersectionObserver((es) => es.forEach((e) => { if (e.isIntersecting) { io.unobserve(e.target); heat(e.target); } }), { threshold: 0.5 });
      document.querySelectorAll('.areamap').forEach((f) => io.observe(f));
    };
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start); else start();
  }
