(function () {
  "use strict";
  const viewport = document.querySelector("[data-schema-viewport]");
  const svg = document.querySelector("[data-schema-canvas]");
  const root = document.querySelector("[data-schema-transform]");
  const search = document.querySelector("[data-schema-search]");
  const status = document.querySelector("[data-schema-status]");
  if (!viewport || !svg || !root) return;
  const people = JSON.parse(document.getElementById("schema-people").textContent || "[]");
  const me = JSON.parse(document.getElementById("schema-me").textContent || "[]");
  const cards = Array.from(root.querySelectorAll(".schema-card"));
  const byUnit = new Map(cards.map((card) => [card.dataset.unit, card]));
  const W = 260, H = 176;
  let scale = 1, tx = 20, ty = 20;

  function apply() {
    root.setAttribute("transform", "translate(" + tx + " " + ty + ") scale(" + scale + ")");
  }
  function reset() {
    scale = 1; tx = 20; ty = 20; apply();
  }
  function center(card) {
    if (!card) return;
    const x = Number(card.dataset.x || 0) + W / 2;
    const y = Number(card.dataset.y || 0) + H / 2;
    tx = viewport.clientWidth / 2 - x * scale;
    ty = viewport.clientHeight / 2 - y * scale;
    apply();
  }
  function zoom(factor) {
    const next = Math.min(2.5, Math.max(0.25, scale * factor));
    const cx = viewport.clientWidth / 2, cy = viewport.clientHeight / 2;
    tx = cx - (cx - tx) * (next / scale);
    ty = cy - (cy - ty) * (next / scale);
    scale = next;
    apply();
  }
  function norm(value) {
    return String(value || "").toLowerCase().replace(/ё/g, "е").trim();
  }
  function clear() {
    cards.forEach((card) => {
      card.classList.remove("is-match", "is-me");
      const found = card.querySelector("[data-found]");
      if (found) found.textContent = "";
    });
  }
  function mark(card, className) {
    if (card) card.classList.add(className);
  }
  function doSearch() {
    clear();
    const q = norm(search.value);
    if (!q) { status.textContent = ""; return; }
    let first = null;
    cards.forEach((card) => {
      if (norm(card.dataset.name).indexOf(q) >= 0) {
        mark(card, "is-match");
        first = first || card;
      }
    });
    people.forEach((person) => {
      if (norm(person.name).indexOf(q) < 0) return;
      const card = byUnit.get(String(person.unit_id));
      if (!card) return;
      mark(card, "is-match");
      const found = card.querySelector("[data-found]");
      if (found) found.textContent = "Найден: " + person.name;
      first = first || card;
    });
    if (first) {
      center(first);
      status.textContent = "Совпадения подсвечены.";
    } else {
      status.textContent = "Ничего не найдено.";
    }
  }
  function findMe() {
    clear();
    const card = byUnit.get(String(me[0]));
    if (!card) { status.textContent = "Вы не состоите ни в одном узле структуры."; return; }
    me.forEach((unitId) => mark(byUnit.get(String(unitId)), "is-me"));
    center(card);
    status.textContent = "Показан ваш узел.";
  }

  let dragging = false, startX = 0, startY = 0, baseX = 0, baseY = 0;
  svg.addEventListener("pointerdown", (event) => {
    if (event.target.closest("a")) return;
    dragging = true; startX = event.clientX; startY = event.clientY; baseX = tx; baseY = ty;
    svg.classList.add("is-panning");
    svg.setPointerCapture(event.pointerId);
  });
  svg.addEventListener("pointermove", (event) => {
    if (!dragging) return;
    tx = baseX + event.clientX - startX;
    ty = baseY + event.clientY - startY;
    apply();
  });
  function endPan(event) {
    if (!dragging) return;
    dragging = false;
    svg.classList.remove("is-panning");
    if (svg.hasPointerCapture(event.pointerId)) svg.releasePointerCapture(event.pointerId);
  }
  svg.addEventListener("pointerup", endPan);
  svg.addEventListener("pointercancel", endPan);
  svg.addEventListener("wheel", (event) => {
    event.preventDefault();
    zoom(event.deltaY < 0 ? 1.12 : 0.89);
  }, { passive: false });

  document.querySelectorAll("[data-schema-action]").forEach((button) => {
    button.addEventListener("click", () => {
      const action = button.dataset.schemaAction;
      if (action === "zoom-in") zoom(1.2);
      else if (action === "zoom-out") zoom(1 / 1.2);
      else if (action === "reset") { clear(); reset(); status.textContent = ""; }
      else if (action === "find-me") findMe();
    });
  });
  if (search) search.addEventListener("input", doSearch);
  reset();
})();