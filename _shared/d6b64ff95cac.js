
      // Explainers: a "?" beside a heading (Section.astro, Explain.astro) opens and closes the explanation under it.
      document.addEventListener('click', (e) => {
        const q = e.target instanceof Element ? e.target.closest('.xp-q') : null;
        const panel = q && document.getElementById(q.getAttribute('aria-controls'));
        if (!panel) return;
        const open = q.getAttribute('aria-expanded') !== 'true';
        q.setAttribute('aria-expanded', String(open));
        panel.hidden = !open;
      });
    