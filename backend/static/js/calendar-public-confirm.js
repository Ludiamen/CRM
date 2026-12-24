(function () {
  "use strict";
  var box = document.querySelector("[data-public-confirm]");
  if (!box) return;
  var status = document.getElementById("status");
  var action = box.getAttribute("data-action");
  var token = window.location.hash.slice(1);
  var url = action === "confirm" ? "/meetings/public/confirm/check/" : "/meetings/public/cancel/check/";
  fetch(url, {
    method: "POST",
    headers: {"Content-Type": "application/json"},
    body: JSON.stringify({token: token})
  }).then(function (r) { return r.json(); }).then(function (r) {
    status.textContent = r.ok ? r.message : (r.error || "Ссылка недействительна.");
  });
})();
