// Public collection preview: local-only filtering; no network requests.
(() => {
  const search = document.querySelector("#q");
  const filters = [...document.querySelectorAll("[data-filter]")];
  const cards = [...document.querySelectorAll("[data-category][data-search]")];
  const count = document.querySelector(".result-count");
  const empty = document.querySelector("#preview-empty");
  const apply = () => {
    const selected = new URLSearchParams(location.search).get("category") || "";
    const category = filters.some(link => link.dataset.filter === selected) ? selected : "";
    const query = search.value.trim().toLowerCase();
    let visible = 0;
    for (const link of filters) {
      const active = link.dataset.filter === category;
      link.classList.toggle("selected", active);
      if (active) link.setAttribute("aria-current", "page");
      else link.removeAttribute("aria-current");
    }
    for (const card of cards) {
      const match = (!category || card.dataset.category === category) &&
        card.dataset.search.toLowerCase().includes(query);
      card.hidden = !match;
      if (match) visible++;
    }
    count.textContent = visible + (visible === 1 ? " concept" : " concepts");
    empty.hidden = visible !== 0;
  };
  search.addEventListener("input", apply);
  apply();
})();
