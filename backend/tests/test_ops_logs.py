"""T-37013: журналы JSON и без секретов (FR-1238, FR-1239, NFR-23).

Проверяет JSON-формат Django (валидный JSON, поля, отсутствие текста
исключения), формат nginx в обоих конфигах и отсутствие запрещённых
переменных.
"""
import json
import logging
import re

from config.log_format import JsonFormatter
from tests.test_deploy_files import deploy_text


class FakeRequest:
    def __init__(self, method="GET", path="/tickets/1/"):
        self.method = method
        self.path = path


def record(**extra):
    item = logging.LogRecord("django.request", logging.ERROR, __file__, 10,
                             "Internal Server Error: /tickets/1/", None, None)
    for key, value in extra.items():
        setattr(item, key, value)
    return item


def test_django_json_log_is_valid_and_has_fields():
    """FR-1238: запись — валидный JSON с временем, уровнем, логгером и путём."""
    line = JsonFormatter().format(record(request=FakeRequest(), status_code=500))
    data = json.loads(line)
    assert data["level"] == "ERROR" and data["logger"] == "django.request"
    assert data["method"] == "GET" and data["path"] == "/tickets/1/" and data["status"] == 500
    assert "time" in data and "message" in data


def test_django_json_log_hides_exception_text():
    """NFR-312, решение 64: текст исключения (возможные ПДн) в журнал не попадает."""
    try:
        raise ValueError("пароль заявителя: секрет")
    except ValueError:
        import sys

        line = JsonFormatter().format(record(exc_info=sys.exc_info()))
    assert "секрет" not in line
    data = json.loads(line)
    assert data["exception"].startswith("builtins.ValueError")


def test_nginx_log_format_is_json_without_forbidden_vars():
    """FR-1238: оба конфига пишут JSON с $uri и без куки/параметров/тела."""
    forbidden = ("$request_uri", "$args", "$query_string", "$http_cookie",
                 "$http_authorization", "$request_body", "$http_referer")
    numeric = {"$status": "0", "$body_bytes_sent": "0", "$request_time": "0.0"}
    for name in ("nginx.conf", "nginx.prod.conf"):
        text = deploy_text(name)
        assert "log_format portal escape=json" in text, name
        assert "$uri" in text, f"{name}: путь без параметров"
        match = re.search(r"log_format\s+portal\s+escape=json\s+(.*?);", text, re.S)
        assert match, f"{name}: не разобрать формат"
        for variable in forbidden:
            assert variable not in match.group(1), f"{name}: запрещённая переменная {variable}"
        template = "".join(re.findall(r"'([^']*)'", match.group(1)))
        for variable, value in numeric.items():
            template = template.replace(variable, value)
        template = re.sub(r"\$[A-Za-z0-9_]+", "x", template)
        json.loads(template)  # шаблон остаётся валидным JSON после подстановки


def test_django_logging_uses_json_formatter():
    """FR-1238: обработчик контейнера берёт JsonFormatter."""
    from django.conf import settings

    handler = settings.LOGGING["handlers"]["container"]
    assert handler["formatter"] == "json"
    assert settings.LOGGING["formatters"]["json"]["()"] == "config.log_format.JsonFormatter"