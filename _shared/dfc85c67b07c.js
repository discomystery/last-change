
      // Season switch: on screen, the scales' dots glide to their new spots a card at a time, each leaving an open ring
      // where it was and a bar over the distance it moved (the chart guide's gap), which stay a few seconds and fade
      // (styles/motion.css). The whisker steps aside while the gap shows. Off screen they simply change.
      document.addEventListener('prefs', (e) => {
        const root = document.documentElement;
        if (e.detail.key !== 'mode' || !root.classList.contains('motion')) return;
        const vh = window.innerHeight;
        const lanes = [...document.querySelectorAll('.lane')].filter((l) => {
          if (!l.querySelector('.dot') || !l.offsetParent) return false;
          const r = l.getBoundingClientRect();
          return r.bottom > -40 && r.top < vh + 40;
        }).slice(0, 240);
        const groups = [...new Set(lanes.map((l) => l.closest('.card') || l.parentElement))];
        lanes.forEach((l) => l.style.setProperty('--sd', Math.min(groups.indexOf(l.closest('.card') || l.parentElement), 12) * 45 + 'ms'));
        lanes.forEach((l) => {
          const dot = l.querySelector('.dot');
          if (!l.clientWidth) return;
          const was = (100 * parseFloat(getComputedStyle(dot).left)) / l.clientWidth;
          const now = parseFloat(getComputedStyle(l).getPropertyValue('--v'));
          l.querySelectorAll('.sw-gap, .dot-ghost').forEach((x) => x.remove());
          if (!isFinite(was) || !isFinite(now) || Math.abs(now - was) < 1.5) return;
          const g = document.createElement('i');
          g.className = 'dot-ghost';
          g.style.left = was + '%';
          const bar = document.createElement('i');
          bar.className = 'sw-gap';
          bar.style.left = Math.min(was, now) + '%';
          bar.style.width = Math.abs(now - was) + '%';
          bar.style.transformOrigin = now > was ? 'left' : 'right';
          // Previews compare two teams on one card; there the ring alone marks where each was (no bar between them).
          if (l.closest('.fpp')) l.append(g); else { l.append(bar, g); l.classList.add('gapping'); }
          clearTimeout(l.lcGapT);
          l.lcGapT = setTimeout(() => { bar.remove(); g.remove(); l.classList.remove('gapping'); }, 4200);
        });
        root.classList.add('mode-switch');
        clearTimeout(window.lcModeT);
        window.lcModeT = setTimeout(() => root.classList.remove('mode-switch'), 700);
      });
    