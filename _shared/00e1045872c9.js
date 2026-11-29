
      // Motion (styles/motion.css) only for visitors who have not asked for less of it, and never in automated browsers,
      // so screenshots and checks see every card. If the reveal script below never starts, the class comes off again.
      if (!navigator.webdriver && matchMedia('(prefers-reduced-motion: no-preference)').matches) {
        document.documentElement.classList.add('motion');
        setTimeout(() => { if (!window.lcMotion) document.documentElement.classList.remove('motion'); }, 3000);
      }
    