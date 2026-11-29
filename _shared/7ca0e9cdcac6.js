
      (() => {
        const tip = document.getElementById('tip');
        let current = null;
        const show = (el) => {
          current = el;
          tip.textContent = el.dataset.tip;
          tip.hidden = false;
          const r = el.getBoundingClientRect();
          const t = tip.getBoundingClientRect();
          const left = Math.max(8, Math.min(window.innerWidth - t.width - 8, r.left + r.width / 2 - t.width / 2));
          const above = r.top - t.height - 8;
          tip.style.left = left + 'px';
          tip.style.top = (above > 8 ? above : r.bottom + 8) + 'px';
        };
        const hide = () => { current = null; tip.hidden = true; };
        const target = (e) => (e.target instanceof Element ? e.target.closest('[data-tip]') : null);
        document.addEventListener('pointerover', (e) => { const el = target(e); if (el && e.pointerType !== 'touch') show(el); });
        document.addEventListener('pointerout', (e) => { if (target(e) && e.pointerType !== 'touch') hide(); });
        document.addEventListener('focusin', (e) => { const el = target(e); if (el) show(el); });
        document.addEventListener('focusout', hide);
        document.addEventListener('click', (e) => { const el = target(e); if (!el) return hide(); current === el && !tip.hidden && e.pointerType === 'touch' ? hide() : show(el); });
        window.addEventListener('scroll', hide, { passive: true });
        document.addEventListener('keydown', (e) => { if (e.key === 'Escape') hide(); });
      })();
    