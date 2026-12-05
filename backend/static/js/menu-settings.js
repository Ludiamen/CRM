// Личная настройка меню: перестановка и подтверждение возврата (PLAN-027, FR-1083, FR-1085).
(function () {
  "use strict";
  const form = document.querySelector("[data-menu-form]");
  if (!form) return;

  function moveRow(row, direction) {
    if (!row) return;
    if (direction === "up" && row.previousElementSibling) {
      row.parentNode.insertBefore(row, row.previousElementSibling);
      row.querySelector("[data-move='up']")?.focus();
    } else if (direction === "down" && row.nextElementSibling) {
      row.parentNode.insertBefore(row.nextElementSibling, row);
      row.querySelector("[data-move='down']")?.focus();
    }
  }

  form.addEventListener("click", function (event) {
    const button = event.target.closest("[data-move]");
    if (!button) return;
    event.preventDefault();
    moveRow(button.closest("[data-menu-row]"), button.getAttribute("data-move"));
  });

  document.querySelectorAll("[data-menu-list], [data-menu-hidden]").forEach(function (list) {
    if (window.Sortable) {
      new window.Sortable(list, { handle: "[data-drag]", animation: 120 });
    }
  });

  const dialog = document.querySelector("[data-menu-reset-dialog]");
  const opener = document.querySelector("[data-menu-reset-open]");
  if (dialog && opener) {
    opener.addEventListener("click", function () { dialog.showModal(); });
    dialog.querySelector("[data-menu-reset-cancel]")?.addEventListener("click", function () { dialog.close(); });
  }
})();
