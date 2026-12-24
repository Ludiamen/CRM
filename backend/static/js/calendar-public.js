(function () {
  "use strict";
  var app = document.querySelector("[data-public-booking]");
  if (!app) return;
  var booking = document.getElementById("booking");
  var slotsBox = document.getElementById("slots");
  var status = document.getElementById("status");
  var owner = document.getElementById("owner");
  var token = window.location.hash.slice(1);
  var chosen = "";

  function post(url, data) {
    return fetch(url, {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify(data)
    }).then(function (r) { return r.json(); });
  }

  post("/meetings/public/open/", {token: token}).then(function (res) {
    if (!res.ok) {
      status.textContent = res.error || "Ссылка недоступна.";
      return;
    }
    owner.textContent = "Запись к " + res.owner;
    res.slots.forEach(function (slot) {
      var label = document.createElement("label");
      var input = document.createElement("input");
      input.type = "radio";
      input.name = "slot";
      input.value = slot.start;
      input.addEventListener("change", function () { chosen = slot.start; });
      label.append(input, " " + slot.label);
      slotsBox.append(label);
    });
    if (!res.slots.length) status.textContent = "Свободных слотов нет.";
  });

  booking.addEventListener("submit", function (e) {
    e.preventDefault();
    var f = e.target;
    if (!chosen) {
      status.textContent = "Выберите время.";
      return;
    }
    post("/meetings/public/submit/", {
      token: token,
      start: chosen,
      name: f.name.value,
      email: f.email.value,
      topic: f.topic.value
    }).then(function (r) {
      status.textContent = r.ok ? "Заявка отправлена. Проверьте почту." : (r.error || "Ошибка.");
      if (r.ok) f.reset();
    });
  });
})();
