
  // Point at (or tap) a power-play name to light up his shots on the map.
  (() => {
    const card = document.getElementById('ppmap');
    if (!card) return;
    const fig = card.querySelector('.shotmap');
    const label = document.getElementById('map-who');
    let pinned = null;
    const show = (el) => {
      document.querySelectorAll('[data-shooter].on').forEach((x) => x.classList.remove('on'));
      fig.querySelectorAll('.shot.hl').forEach((c) => c.classList.remove('hl'));
      if (!el) { fig.classList.remove('picking'); label.innerHTML = '&nbsp;'; return; }
      const mine = fig.querySelectorAll(`svg:not([style*="display: none"]) .shot[data-p="${el.dataset.shooter}"]`);
      fig.querySelectorAll(`.shot[data-p="${el.dataset.shooter}"]`).forEach((c) => c.classList.add('hl'));
      fig.classList.add('picking');
      el.classList.add('on');
      const n = fig.querySelectorAll(`svg.full .shot[data-p="${el.dataset.shooter}"]`).length;
      label.textContent = n ? `${el.textContent}: ${n} of these shots` : `${el.textContent}: none of these shots`;
    };
    document.querySelectorAll('[data-shooter]').forEach((el) => {
      el.addEventListener('pointerenter', (e) => { if (e.pointerType !== 'touch') show(el); });
      el.addEventListener('pointerleave', (e) => { if (e.pointerType !== 'touch') show(pinned); });
      el.addEventListener('focus', () => show(el));
      el.addEventListener('blur', () => show(pinned));
      el.addEventListener('click', () => { pinned = pinned === el ? null : el; show(pinned); });
    });
  })();

  // Matchup grid: all games, home or road.
  (() => {
    const sel = document.getElementById('mu-venue');
    if (!sel) return;
    sel.addEventListener('change', () => document.querySelectorAll('[data-venue]').forEach((b) => { b.hidden = b.dataset.venue !== sel.value; }));
    const size = document.getElementById('mu-size');
    const section = document.getElementById('matchups');
    let saved = 'share';
    try { saved = localStorage.getItem('lc-mu-size') || 'share'; } catch {}
    const apply = (v) => { section.classList.toggle('even', v === 'even'); size.value = v; };
    apply(saved);
    size.addEventListener('change', () => { apply(size.value); try { localStorage.setItem('lc-mu-size', size.value); } catch {} });
  })();

  // Goal sources: scored or allowed.
  (() => {
    const sel = document.getElementById('src-side');
    if (!sel) return;
    sel.addEventListener('change', () => document.querySelectorAll('[data-src]').forEach((b) => { b.hidden = b.dataset.src !== sel.value; }));
  })();

  // Goalie picker.
  (() => {
    const sel = document.getElementById('g-pick');
    if (!sel) return;
    sel.addEventListener('change', () => document.querySelectorAll('[data-g]').forEach((b) => { b.hidden = b.dataset.g !== sel.value; }));
  })();
