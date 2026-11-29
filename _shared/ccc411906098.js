
      // Visitor settings: remembered in this browser only, applied before anything else runs.
      (() => {
        const defaults = { team: '', mode: 'blend', arena: 'adjusted', spell: window.lcSpell.get() };
        const read = (k) => { try { return localStorage.getItem('lc-' + k) || defaults[k]; } catch { return defaults[k]; } };
        const root = document.documentElement;
        const info = JSON.parse(document.getElementById('team-info').textContent);
        const words = { mode: { blend: 'Blended', season: 'This season' }, arena: { adjusted: 'Adjusted', raw: 'Recorded', custom: 'Custom' } };
        // Custom: which adjustments are on, saved as a list ("arena,score"). The page reads one flag per kind that is
        // shown as counted (data-raw-arena ...), so each stat follows its own switch; data-arena keeps the menu's word.
        const KINDS = ['arena', 'score', 'competition'];
        const readMix = () => { let v = null; try { v = localStorage.getItem('lc-adjmix'); } catch {} return v === null ? KINDS.slice() : v.split(',').filter((k) => KINDS.includes(k)); };
        let mix = readMix();
        const adjOn = (kind) => { const a = root.dataset.arena ?? defaults.arena; return a === 'adjusted' || (a === 'custom' && mix.includes(kind)); };
        const applyMix = () => {
          // Custom with no real mix saved (none yet, or every switch the same way) starts with every switch on.
          if ((root.dataset.arena ?? defaults.arena) === 'custom' && !(mix.length && mix.length < KINDS.length)) {
            mix = KINDS.slice();
            try { localStorage.setItem('lc-adjmix', mix.join(',')); } catch {}
          }
          KINDS.forEach((k) => { if (adjOn(k)) delete root.dataset['raw' + k[0].toUpperCase() + k.slice(1)]; else root.dataset['raw' + k[0].toUpperCase() + k.slice(1)] = ''; });
          const a = root.dataset.arena ?? defaults.arena;
          document.querySelectorAll('[data-adj-kind]').forEach((c) => (c.checked = mix.includes(c.dataset.adjKind)));
          document.querySelectorAll('[data-why]').forEach((p) => (p.hidden = p.dataset.why !== a));
          const box = document.getElementById('adjmix');
          if (box) box.hidden = a !== 'custom';
        };
        // A stat key (trait or rating) shown as counted right now?
        window.lcRaw = (key) => { const kind = (window.lcAdjKinds || {})[key]; return kind ? !adjOn(kind) : (root.dataset.arena ?? defaults.arena) === 'raw'; };
        // Every team pill (and the phone's settings row) shows the team in its colour; a pill names a setting only when
        // it is off its usual value, so a pill reading just "CAR" means the usual numbers. The phone row names both.
        const paint = () => {
          const team = root.dataset.team || '';
          const off = ['mode', 'arena'].filter((k) => (root.dataset[k] ?? defaults[k]) !== defaults[k]).map((k) => words[k][root.dataset[k]]);
          document.querySelectorAll('.tpill, .setrow').forEach((p) => {
            p.classList.toggle('no-team', !team);
            p.style.setProperty('--team', team && info[team] ? info[team].c : 'transparent');
            p.querySelector('.tp-ab').textContent = team || 'Your team';
            const chg = p.querySelector('.tp-chg');
            if (chg) { chg.textContent = off.join(' · '); chg.hidden = !off.length; }
            p.querySelectorAll('[data-show]').forEach((b) => (b.textContent = words[b.dataset.show][root.dataset[b.dataset.show] ?? defaults[b.dataset.show]]));
            p.setAttribute('aria-label', `Your team and settings: ${team ? info[team]?.n ?? team : 'no team picked'}, ${words.mode[root.dataset.mode ?? defaults.mode]}, ${words.arena[root.dataset.arena ?? defaults.arena]}`);
          });
        };
        const apply = (k, v) => {
          root.dataset[k] = v;
          document.querySelectorAll(`[data-pref="${k}"]`).forEach((b) => b.setAttribute('aria-pressed', String(b.dataset.value === v)));
          if (k === 'spell') window.lcSpell.set(v);
          if (k === 'team') {
            document.getElementById('team-pick').value = v;
            ['my-team-link', 'more-my-team'].forEach((id) => { const l = document.getElementById(id); l.hidden = !v; if (v) l.href = l.dataset.base + 'team/' + v + '/'; });
            if (v) document.getElementById('my-team-link').textContent = `${info[v]?.n ?? v} page →`;
          }
          if (k === 'arena') applyMix();
          if (k !== 'spell') paint();
        };
        const set = (k, v) => {
          try { localStorage.setItem('lc-' + k, v); } catch {}
          apply(k, v);
          document.dispatchEvent(new CustomEvent('prefs', { detail: { key: k, value: v } }));
        };
        window.lcPrefs = { get: (k) => root.dataset[k] ?? defaults[k], set };
        Object.keys(defaults).forEach((k) => apply(k, read(k)));
        document.querySelectorAll('[data-pref]').forEach((b) => b.addEventListener('click', () => set(b.dataset.pref, b.dataset.value)));
        document.getElementById('team-pick').addEventListener('change', (e) => set('team', e.target.value));
        // Custom's switches. All on is just Adjusted and all off just Recorded, so the menu moves there by itself (the
        // mix is kept, so picking Custom again brings it back; an all-on or all-off mix comes back with every switch on).
        document.querySelectorAll('[data-adj-kind]').forEach((c) => c.addEventListener('change', () => {
          mix = KINDS.filter((k) => document.querySelector(`[data-adj-kind="${k}"]`).checked);
          try { localStorage.setItem('lc-adjmix', mix.join(',')); } catch {}
          if (mix.length === KINDS.length) set('arena', 'adjusted');
          else if (!mix.length) set('arena', 'raw');
          else set('arena', 'custom');
        }));
        // Pop-up panels: the settings menu (from any team pill or the phone's settings row) and the page list (from the
        // three-line icon). On computers each opens under the button that opened it and follows it while scrolling;
        // on phones the settings menu is a sheet just above the tab bar.
        const phone = matchMedia('(max-width: 719px)');
        const prefs = document.getElementById('prefs'), scrim = document.getElementById('prefs-scrim'), nav = document.getElementById('navmenu');
        const more = document.getElementById('morepanel'), moreBtn = document.getElementById('more-toggle');
        let open = null; // { panel, opener }
        const place = () => {
          if (!open) return;
          const { panel, opener } = open;
          if (panel === prefs && phone.matches) { panel.style.left = panel.style.top = ''; return; }
          const r = opener.getBoundingClientRect();
          if (r.bottom < 0 || r.top > innerHeight || (!r.width && !r.height)) return close();
          const w = panel.offsetWidth;
          const right = panel === nav || r.left + r.width / 2 > innerWidth / 2;
          const left = Math.max(8, Math.min(innerWidth - w - 8, right ? r.right - w + 6 : r.left - 16));
          panel.style.left = left + 'px';
          panel.style.top = r.bottom + 10 + 'px';
          panel.style.setProperty('--ax', Math.round(r.left + r.width / 2 - left) + 'px');
        };
        const close = () => {
          if (!open) return;
          const { panel, opener } = open;
          panel.hidden = true;
          scrim.hidden = true;
          root.classList.remove('sheet-open');
          document.querySelectorAll('[aria-controls="' + panel.id + '"]').forEach((b) => b.setAttribute('aria-expanded', 'false'));
          open = null;
          if (panel.contains(document.activeElement)) opener.focus();
        };
        const show = (panel, opener) => {
          const again = open && open.panel === panel && open.opener === opener;
          close();
          setMore(false);
          if (again) return;
          open = { panel, opener };
          panel.hidden = false;
          opener.setAttribute('aria-expanded', 'true');
          if (panel === prefs && phone.matches) { scrim.hidden = false; root.classList.add('sheet-open'); }
          place();
        };
        document.querySelectorAll('[data-prefs-open]').forEach((b) => b.addEventListener('click', (e) => { e.stopPropagation(); show(prefs, b); }));
        document.querySelectorAll('[data-nav-open]').forEach((b) => b.addEventListener('click', (e) => { e.stopPropagation(); show(nav, b); }));
        document.querySelectorAll('[data-prefs-close]').forEach((b) => b.addEventListener('click', close));
        scrim.addEventListener('click', close);
        document.addEventListener('click', (e) => { if (open && !open.panel.contains(e.target)) close(); });
        addEventListener('scroll', () => { if (open) requestAnimationFrame(place); }, { passive: true });
        addEventListener('resize', () => { if (open) place(); });
        phone.addEventListener?.('change', close);

        const setMore = (on) => { more.hidden = !on; moreBtn.setAttribute('aria-expanded', String(on)); };
        moreBtn.addEventListener('click', (e) => { e.stopPropagation(); const on = more.hidden; close(); setMore(on); });
        document.addEventListener('click', (e) => { if (!more.hidden && !more.contains(e.target)) setMore(false); });
        document.addEventListener('keydown', (e) => { if (e.key === 'Escape') { setMore(false); close(); } });
        // Once the top menu has scrolled away, the team pill and page-list icon ride at the right of the pinned section
        // menu, or on their own in .navpin on pages without one.
        const head = document.querySelector('.site-head');
        if (head && 'IntersectionObserver' in window) new IntersectionObserver(([e]) => root.classList.toggle('prefs-away', !e.isIntersecting)).observe(head);
        // The phone's bottom dock (settings row and tab bar): its height keeps the page, the More list and the
        // settings sheet clear of it.
        const dock = document.querySelector('.dock');
        if (dock && 'ResizeObserver' in window) new ResizeObserver(() => root.style.setProperty('--dock-h', dock.offsetHeight + 'px')).observe(dock);
      })();
    