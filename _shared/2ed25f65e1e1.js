
  (() => {
    const reduce = matchMedia('(prefers-reduced-motion: reduce)').matches;
    const STEP = 2600;  // how long each note stays up while playing
    document.querySelectorAll('.cs:not([data-ready])').forEach((cs) => {
      cs.dataset.ready = '1';
      const story = cs.querySelector('.cs-story'), list = cs.querySelector('.cs-list'), btn = cs.querySelector('.cs-toggle');
      const val = cs.querySelector('.cs-val'), fill = cs.querySelector('.cs-fill'), needle = cs.querySelector('.cs-needle'), ghost = cs.querySelector('.cs-ghost');
      const texts = [...cs.querySelectorAll('.cs-text')], segs = [...cs.querySelectorAll('.cs-prog button')], play = cs.querySelector('.cs-play'), n = texts.length;
      let shown = 50, raf = 0, current = 0, timer = 0, state = 'idle';  // idle (not started), playing, paused, done
      const tween = (to) => {
        cancelAnimationFrame(raf);
        const from = shown, t0 = performance.now(), dur = 650;
        const step = (t) => {
          const k = Math.min(1, (t - t0) / dur), e = 1 - Math.pow(1 - k, 3);
          shown = from + (to - from) * e;
          val.textContent = Math.round(shown);
          if (k < 1) raf = requestAnimationFrame(step);
        };
        raf = requestAnimationFrame(step);
      };
      const setStep = (i) => {
        current = i;
        const t = texts[i], end = +t.dataset.end, before = +t.dataset.before, pts = +t.dataset.pts;
        fill.style.width = `${end}%`;
        needle.style.left = `${end}%`;
        ghost.style.left = `${before}%`;
        ghost.classList.toggle('seen', pts !== 0);
        texts.forEach((x, j) => x.classList.toggle('on', j === i));
        // Segment k belongs to step k + 1: filled once that step has shown, running while it is the one coming up.
        segs.forEach((g, k) => { g.classList.toggle('done', k + 1 <= i); g.classList.remove('run'); g.setAttribute('aria-current', k + 1 === i ? 'step' : 'false'); });
        tween(end);
      };
      const setState = (s) => { state = s; cs.dataset.state = s; play.setAttribute('aria-label', s === 'playing' ? 'Pause' : s === 'done' ? 'Play again' : 'Play'); };
      // The next step's segment fills while the current note is up, so the bar shows how long until it changes.
      const run = (wait) => {
        const g = segs[current];
        if (g) { g.style.setProperty('--dur', `${wait}ms`); void g.offsetWidth; g.classList.add('run'); }
        timer = setTimeout(tick, wait);
      };
      const tick = () => {
        if (current >= n - 1) { setState('done'); return; }
        setStep(current + 1);
        if (current >= n - 1) { setState('done'); return; }
        run(STEP);
      };
      const start = (from) => { clearTimeout(timer); setState('playing'); setStep(from); run(from === 0 ? 1600 : STEP); };
      const pause = () => { clearTimeout(timer); segs.forEach((g) => g.classList.remove('run')); setState('paused'); };
      play.addEventListener('click', () => (state === 'playing' ? pause() : start(state === 'done' ? 0 : current)));
      segs.forEach((g) => g.addEventListener('click', () => { pause(); setStep(+g.dataset.i); if (+g.dataset.i === n - 1) setState('done'); }));
      // Plays once, the first time most of the card is on screen; pauses if it scrolls away mid-way.
      const io = new IntersectionObserver((es) => es.forEach((e) => {
        if (e.isIntersecting && state === 'idle') start(0);
        else if (!e.isIntersecting && state === 'playing') pause();
      }), { threshold: 0.6 });
      const mode = (asStory) => { story.hidden = !asStory; list.hidden = asStory; cs.classList.toggle('as-story', asStory); };
      btn.hidden = false;
      btn.addEventListener('click', () => mode(story.hidden));
      setState('idle');
      setStep(0);
      mode(!reduce);
      io.observe(story);
    });
  })();
