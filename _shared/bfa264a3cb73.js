
      // Spelling and units: pages are written in American spelling with imperial units, and readers can pick Canadian in
      // the footer (Canadian spelling, metric units; remembered in this browser; with nothing saved, a browser set to
      // Canadian English or French starts on Canadian). Text is changed as the page is read in, before it is first drawn,
      // so the other version never flashes, and again whenever the page adds text. Each changed text keeps its original,
      // so switching back restores it exactly. Spellings are mapped both ways, so older text written the other way reads
      // right too.
      (() => {
        const PAIRS = [
          ['defense', 'defence'], ['defenses', 'defences'], ['defenseman', 'defenceman'], ['defensemen', 'defencemen'],
          ['offense', 'offence'], ['offenses', 'offences'],
          ['center', 'centre'], ['centers', 'centres'], ['centered', 'centred'],
          ['color', 'colour'], ['colors', 'colours'], ['colored', 'coloured'],
          ['favor', 'favour'], ['favors', 'favours'], ['favored', 'favoured'], ['favorite', 'favourite'], ['favorites', 'favourites'], ['favorable', 'favourable'],
          ['behavior', 'behaviour'], ['behaviors', 'behaviours'], ['gray', 'grey'], ['grayed', 'greyed'], ['judgment', 'judgement'],
          ['canceled', 'cancelled'], ['traveled', 'travelled'], ['traveling', 'travelling'], ['labeled', 'labelled'], ['modeled', 'modelled'],
        ];
        const TO = { us: {}, ca: {} };
        PAIRS.forEach(([us, ca]) => { TO.us[ca] = us; TO.ca[us] = ca; });
        const RE = new RegExp('\\b(' + PAIRS.flat().join('|') + ')\\b', 'gi');
        const CAP = /^[A-Z]/;
        // Imperial to metric, Canadian only: a number with its unit keeps the number of decimals it had (feet get one).
        const KM = 1.609344, M = 0.3048;
        const num = (s) => parseFloat(s.replace(/,/g, ''));
        const dec = (s) => (s.split('.')[1] || '').length;
        const fmt = (v, d) => v.toLocaleString('en-US', { minimumFractionDigits: d, maximumFractionDigits: d });
        const metric = (s) => s
          .replace(/\b(\d[\d,]*(?:\.\d+)?)(\s*)mph\b/g, (_, n, sp) => fmt(num(n) * KM, dec(n)) + sp + 'km/h')
          .replace(/\b(\d[\d,]*(?:\.\d+)?)(\s*)miles?\b/g, (_, n, sp) => fmt(num(n) * KM, dec(n)) + sp + 'km')
          .replace(/\bmiles\b/g, 'kilometres')
          .replace(/\b(\d[\d,]*(?:\.\d+)?)(\s*)(feet|foot|ft)\b/g, (_, n, sp, u) => fmt(num(n) * M, Math.max(1, dec(n))).replace(/\.0$/, '') + sp + (u === 'ft' ? 'm' : 'metres'));
        const ATTRS = ['title', 'data-tip', 'aria-label', 'placeholder', 'alt'];
        const SKIP = 'script,style,textarea,input,code,a.plink,[data-nospell]';
        let target = 'us';
        try { target = localStorage.getItem('lc-spell') || ''; } catch {}
        if (target !== 'us' && target !== 'ca') target = (navigator.languages || [navigator.language]).some((l) => /^(en|fr)-CA$/i.test(l)) ? 'ca' : 'us';
        const spell = (s) => s.replace(RE, (w, _, i) => {
          const to = TO[target][w.toLowerCase()];
          if (!to) return w;
          if (w === w.toUpperCase()) return to.toUpperCase();
          if (CAP.test(w)) {
            // A capitalized word beside another capitalized word is part of a name ("Bell Centre", "United Center"): left as is.
            const before = s.slice(0, i).match(/(\S+)\s+$/), after = s.slice(i + w.length).match(/^\s+(\S+)/);
            if ((before && CAP.test(before[1]) && !/[.:·!?]$/.test(before[1])) || (after && CAP.test(after[1]))) return w;
            return to[0].toUpperCase() + to.slice(1);
          }
          return to;
        });
        // "Tonight" in text about one game (inside an element with data-game-start, the game's puck drop) is only true on
        // the game's own day, counted like window.lcDay (3 AM turnover, visitor's time zone): on other days it reads
        // "tomorrow", the weekday ("on Saturday", "Saturday’s") or, a week or more out, "next time out" ("Oct 23’s"),
        // so a preview read days ahead never says tonight.
        const NIGHT = /\b(tonight)(’s|'s)?\b/gi;
        const WEEKDAY = new Intl.DateTimeFormat('en-US', { weekday: 'long' });
        const MONTH_DAY = new Intl.DateTimeFormat('en-US', { month: 'short', day: 'numeric' });
        const gameWords = (start) => {
          const t = new Date(start);
          if (isNaN(t)) return null;
          const day = (d) => { const x = new Date(d - 3 * 3600e3); return Date.UTC(x.getFullYear(), x.getMonth(), x.getDate()); };
          const gap = Math.round((day(t) - day(Date.now())) / 864e5);
          if (gap === 0) return null;
          if (gap === 1) return ['tomorrow', 'tomorrow'];
          const d = new Date(t - 3 * 3600e3);
          if (gap > 6) return ['next time out', MONTH_DAY.format(d)];
          const wd = WEEKDAY.format(d);
          return [`on ${wd}`, wd];
        };
        // Earlier games in that text are told from the game's day ("last night", "on Tuesday"); read on another day they
        // are told from the reader's ("on Tuesday" read on Wednesday is "last night", "last night" read two days on is
        // "on Thursday", and a week or more back the date, "on Oct 21").
        const PAST = /\b(last night|on (Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday))\b/gi;
        const DAYS = ['sunday', 'monday', 'tuesday', 'wednesday', 'thursday', 'friday', 'saturday'];
        const pastWords = (start, phrase, wd) => {
          const t = new Date(start);
          if (isNaN(t)) return null;
          const day = (d) => { const x = new Date(d - 3 * 3600e3); return Date.UTC(x.getFullYear(), x.getMonth(), x.getDate()); };
          const g = day(t), now = day(Date.now());
          if (now === g) return null;
          let back = 1;  // days before the game
          if (wd) {
            back = (new Date(g).getUTCDay() - DAYS.indexOf(wd.toLowerCase()) + 7) % 7;
            if (back < 2) return null;  // "on Saturday" about the game's own day or later is not a past game
          }
          const src = g - back * 864e5, gap = Math.round((now - src) / 864e5);
          if (gap === back || gap < 1) return null;
          const d = new Date(src);
          if (gap === 1) return 'last night';
          if (gap <= 6) return `on ${WEEKDAY.format(new Date(d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate()))}`;
          return `on ${MONTH_DAY.format(new Date(d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate()))}`;
        };
        const when = (s, el) => {
          if (!/tonight|last night|on [MTWFS][a-z]+day/i.test(s)) return s;
          const g = el && el.closest && el.closest('[data-game-start]');
          if (!g) return s;
          s = s.replace(PAST, (m, phrase, wd) => {
            const out = pastWords(g.dataset.gameStart, phrase, wd);
            if (!out) return m;
            return m[0] === m[0].toUpperCase() ? out[0].toUpperCase() + out.slice(1) : out;
          });
          const w = gameWords(g.dataset.gameStart);
          if (!w) return s;
          return s.replace(NIGHT, (m, word, poss) => {
            const out = poss ? w[1] + poss : w[0];
            if (word === 'TONIGHT') return out.toUpperCase();
            return word[0] === 'T' ? out[0].toUpperCase() + out.slice(1) : out;
          });
        };
        // Possessives of words ending in s take only the apostrophe (Sora, 2026-10-16): "Matthews’", "Rangers’", "Islanders’".
        // Generated text writes "’s" after every name, so it is fixed here, for every page, tooltip and share card. A name
        // inside a link or other element, followed by ’s, is seen from the text right after it (`after`).
        const POSS = /([A-Za-zÀ-ÖØ-öø-ž]*[sS])([’'])s\b/g;
        const poss = (s, after) => {
          let t = s.replace(POSS, (m, w, ap) => w + ap);
          if (after && /^[’']s\b/.test(t)) t = t[0] + t.slice(2);
          return t;
        };
        const convert = (s, el, after) => { const t = when(poss(spell(s), after), el); return target === 'ca' ? metric(t) : t; };
        // The text node right after an element whose text ends in s (a linked or styled name).
        const afterS = (n) => n.nodeType === 3 && n.previousSibling?.nodeType === 1 && /[sS]$/.test(n.previousSibling.textContent || '');
        // Original and changed text, per text node and per element attribute, so a switch can start again from the original.
        const was = new WeakMap();
        const redo = (key, cur, write) => {
          const o = was.get(key);
          const src = o && cur === o.out ? o.src : cur;
          const after = afterS(key);
          if (!o && !after && !/[a-z]{2}/i.test(src)) return;
          const out = convert(src, key.nodeType === 3 ? key.parentElement : key, after);
          if (out === src) was.delete(key); else was.set(key, { src, out });
          if (cur !== out) write(out);
        };
        const skip = (el) => el && el.closest && el.closest(SKIP);
        // Numbers in the serif text are set in the sans (Sora, 2026-10-15, after the line-matchups mock-up): a stat inside
        // a sentence ("7:47 of their 11:28", "68%", "0.38 to 0.11", "3rd") reads as a figure. Only text drawn in the body
        // serif; dates ("Oct 13"), seasons (2025-26) and term-like numbers ("5-on-5", "L1") stay in the serif. A number
        // keeps its unit in the same piece ("34 ft") so the metric switch above still sees them together; each piece is
        // split off before it is converted, so it keeps its own original.
        const STAT = /(^|[^\w.\-–#])(\d+ G \/ \d+ A \/ \d+ P in \d+ GP|[+−-]?\d(?:[\d,]*\d)?(?:[.:]\d+)?(?:[-–]\d+)*(?:%|st|nd|rd|th)?(?:\s?(?:mph|ft|feet|miles?|km\/h|km|metres?))?)(?![\w\-–]|[.:]\d)/g;
        const DATE = /(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)[a-z]*\.?\s$/;
        const serif = new WeakMap();
        // Only body-size serif text (13-24 px; "per 60" is a unit, not a stat): decorative numbers (the sweater number behind a portrait, big display figures) are
        // left alone, and so is anything hidden from screen readers. The font is read once the page's stylesheets have
        // loaded (`styled`); before that every element still shows the body font, so text met earlier waits in `later`.
        const inSerif = (el) => {
          if (!el || el.closest('.sn,select,option,svg,title,head,[aria-hidden="true"],[data-serif-num]')) return false;
          if (!serif.has(el)) {
            const cs = getComputedStyle(el);
            serif.set(el, /Literata/.test(cs.fontFamily.split(',')[0]) && parseFloat(cs.fontSize) >= 13 && parseFloat(cs.fontSize) <= 24);
          }
          return serif.get(el);
        };
        let styled = false;
        const later = [];
        // A box-score line ("10 G / 4 A / 14 P in 13 GP", previews' scorers) is one stat, set in the sans whole.
        const sansNumbers = (t) => {
          const o = was.get(t);
          const s = o && t.data === o.out ? o.src : t.data;  // split the original, so each piece keeps its own
          if (!/\d/.test(s) || !t.parentElement) return null;
          if (!styled) { later.push(t); return null; }
          if (!inSerif(t.parentElement)) return null;
          const bits = [];
          let last = 0;
          s.replace(STAT, (m, pre, n, i) => {
            const at = i + pre.length;
            if (/^(19|20)\d\d(?:[-–]\d\d)?$/.test(n) || DATE.test(s.slice(0, at)) || /\bper\s$/.test(s.slice(0, at))) return m;
            bits.push([last, at, false], [at, at + n.length, true]);
            last = at + n.length;
            return m;
          });
          if (!bits.length) return null;
          bits.push([last, s.length, false]);
          const out = [], frag = document.createDocumentFragment();
          for (const [a, b, num] of bits) {
            if (a === b) continue;
            const tx = document.createTextNode(s.slice(a, b));
            if (num) { const sp = document.createElement('span'); sp.className = 'sn'; sp.append(tx); frag.append(sp); } else frag.append(tx);
            out.push(tx);
          }
          t.replaceWith(frag);
          return out;
        };
        const fixText = (t) => {
          if (skip(t.parentElement)) return;
          const parts = sansNumbers(t);
          if (parts) return parts.forEach((x) => redo(x, x.data, (v) => { x.data = v; }));
          redo(t, t.data, (v) => { t.data = v; });
        };
        const fixAttrs = (el) => {
          if (skip(el)) return;
          ATTRS.forEach((a) => {
            const v = el.getAttribute(a);
            if (v == null) return;
            let m = was.get(el);
            if (!m) { m = {}; was.set(el, m); }
            const o = m[a], src = o && v === o.out ? o.src : v, out = convert(src, el);
            m[a] = out === src ? undefined : { src, out };
            if (v !== out) el.setAttribute(a, out);
          });
        };
        const fix = (node) => {
          if (node.nodeType === 3) return fixText(node);
          if (node.nodeType !== 1) return;
          fixAttrs(node);
          const w = document.createTreeWalker(node, 5);
          const seen = [];
          for (let n = w.nextNode(); n; n = w.nextNode()) seen.push(n);
          seen.forEach((n) => (n.nodeType === 3 ? fixText(n) : fixAttrs(n)));  // collected first: fixText may split a text node
        };
        const root = document.documentElement;
        const sheetsReady = () => Promise.all([...document.querySelectorAll('link[rel="stylesheet"]')].map((l) =>
          l.sheet ? null : new Promise((ok) => { l.addEventListener('load', ok, { once: true }); l.addEventListener('error', ok, { once: true }); })));
        const whenStyled = () => sheetsReady().then(() => {
          styled = true;
          later.splice(0).forEach((t) => t.isConnected && !skip(t.parentElement) && sansNumbers(t)?.forEach((x) => redo(x, x.data, (v) => { x.data = v; })));
        });
        if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', whenStyled, { once: true }); else whenStyled();
        new MutationObserver((list) => list.forEach((m) => {
          if (m.type === 'childList') m.addedNodes.forEach(fix);
          else if (m.type === 'characterData') fixText(m.target);
          else fixAttrs(m.target);
        })).observe(root, { subtree: true, childList: true, characterData: true, attributes: true, attributeFilter: ATTRS });
        root.dataset.spell = target;
        window.lcSpell = { get: () => target, set: (v) => { if (v === target) return; target = v; root.dataset.spell = v; fix(root); } };
      })();
    