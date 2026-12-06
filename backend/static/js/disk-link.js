(function () {
  "use strict";
  var form = document.getElementById("disk-link-open");
  var input = document.getElementById("disk-link-token");
  if (!form || !input) return;
  var token = decodeURIComponent((window.location.hash || "").replace(/^#/, ""));
  if (!token) return;
  input.value = token;
  form.submit();
})();