
      // Matchup strips: pointing at (or tapping) an opposing line's box lights that line up in every strip of the card.
      (() => {
        const light = (e) => {
          const box = e.target.closest?.('.strip > span');
          const card = e.target.closest?.('.stripcard');
          if (!card) return;
          if (box) card.dataset.hl = String([...box.parentElement.children].indexOf(box));
          else delete card.dataset.hl;
        };
        document.addEventListener('pointerover', light);
        document.addEventListener('focusin', light);
        document.addEventListener('pointerout', (e) => { const card = e.target.closest?.('.stripcard'); if (card && !card.contains(e.relatedTarget)) delete card.dataset.hl; });
      })();
    