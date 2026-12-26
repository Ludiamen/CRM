"""Срез 045: показ пароля на странице входа по нажатию пиктограммы «глаз» (FR-1313)."""
from pathlib import Path

import pytest

from tests import support

pytestmark = pytest.mark.django_db

BACKEND = Path(__file__).resolve().parents[1]


def test_login_password_has_accessible_toggle_button():
    response = support.make_client().get("/login/")
    assert response.status_code == 200
    html = response.content.decode("utf-8")
    assert 'id="id_password" name="password" type="password"' in html
    assert 'class="password-field"' in html
    assert 'type="button" class="password-toggle" data-password-toggle aria-controls="id_password" aria-pressed="false" aria-label="Показать пароль"' in html
    assert "password-eye-open" in html and "password-eye-closed" in html
    assert 'src="/static/js/password-toggle.js"' in html


def test_password_toggle_uses_external_script_and_theme_styles():
    script = (BACKEND / "static" / "js" / "password-toggle.js").read_text(encoding="utf-8")
    assert "data-password-toggle" in script
    assert "field.type = show ? 'text' : 'password'" in script
    assert "aria-pressed" in script and "aria-label" in script
    css = (BACKEND / "static" / "theme" / "portal.css").read_text(encoding="utf-8")
    for marker in (".password-field", ".password-toggle", 'password-toggle[aria-pressed="true"]'):
        assert marker in css
