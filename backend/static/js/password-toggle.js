/* Показ пароля на странице входа: внешний обработчик под CSP (FR-1313). */
(function () {
  document.addEventListener('click', function (event) {
    var button = event.target && event.target.closest ? event.target.closest('[data-password-toggle]') : null;
    if (!button) { return; }
    var id = button.getAttribute('aria-controls');
    var field = id ? document.getElementById(id) : null;
    if (!field || field.type !== 'password' && field.type !== 'text') { return; }
    event.preventDefault();
    var show = field.type === 'password';
    field.type = show ? 'text' : 'password';
    var pressed = show ? 'true' : 'false';
    var label = show ? 'Скрыть пароль' : 'Показать пароль';
    button.setAttribute('aria-pressed', pressed);
    button.setAttribute('aria-label', label);
    button.setAttribute('title', label);
  });
})();
