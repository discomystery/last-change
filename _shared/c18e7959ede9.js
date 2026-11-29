
      // Reveal cards, headings and charts as they scroll into view (see styles/motion.css). Cards a page script adds
      // later, like a day's games, are picked up too. Ones that arrive together come in one after another.
      (() => {
        window.lcMotion = true;
        const root = document.documentElement;
        if (!root.classList.contains('motion') || !('IntersectionObserver' in window)) return root.classList.remove('motion');
        const main = document.querySelector('main');
        const SEL = '.card, .sec-head, .takeaway, .fold';
        const io = new IntersectionObserver((entries) => {
          let n = 0;
          entries.filter((e) => e.isIntersecting).forEach((e) => {
            e.target.style.setProperty('--rv-delay', Math.min(n++, 6) * 70 + 'ms');
            e.target.classList.add('seen');
            io.unobserve(e.target);
          });
        });
        const watch = (el) => {
          // A copied card (the teams page clones some) may carry `rv` without having been seen: watch it again.
          if (el.classList.contains('rv')) return el.classList.contains('seen') || io.observe(el);
          if (el.parentElement?.closest('.rv')) return;
          el.classList.add('rv');
          io.observe(el);
        };
        const scan = (node) => { if (node.matches?.(SEL)) watch(node); node.querySelectorAll?.(SEL).forEach(watch); };
        scan(main);
        new MutationObserver((ms) => ms.forEach((m) => m.addedNodes.forEach((node) => node.nodeType === 1 && scan(node)))).observe(main, { childList: true, subtree: true });
      })();
    