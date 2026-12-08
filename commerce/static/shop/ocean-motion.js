(() => {
  const hero = document.querySelector(".hero-ocean");
  if (!hero || !window.matchMedia) return;
  const button = hero.querySelector(".ocean-motion");
  const preference = window.matchMedia("(prefers-reduced-motion: reduce)");
  const syncPreference = () => {
    hero.classList.toggle("motion-ready", !preference.matches);
    button.hidden = preference.matches;
  };
  syncPreference();
  preference.addEventListener("change", syncPreference);
  button.addEventListener("click", () => {
    const paused = hero.classList.toggle("motion-paused");
    button.setAttribute("aria-pressed", String(paused));
    button.setAttribute("aria-label", paused ? "Resume background motion" : "Pause background motion");
    button.querySelector(".motion-icon").textContent = paused ? "▶" : "Ⅱ";
    button.querySelector(".motion-label").textContent = paused ? "Play" : "Pause";
  });
  if ("IntersectionObserver" in window) {
    const observer = new IntersectionObserver(([entry]) => {
      hero.classList.toggle("motion-offscreen", !entry.isIntersecting);
    });
    observer.observe(hero);
  }
})();
