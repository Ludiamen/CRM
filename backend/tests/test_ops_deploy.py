"""T-37001/T-37002: конфигурация развёртывания среза 037 (FR-1226, FR-1228, FR-1239, FR-1240).

Читает файлы `deploy/` (сервис `test` монтирует их в /app/deploy только для
чтения) и `backend/config/settings.py`. Проверки этапа 1: журналы с
ограничением роста, тег образа, том статуса копий вместо дампов, healthcheck
служб периодики.
"""
import re

from tests.support import repo_file
from tests.test_deploy_files import compose_services, deploy_text


def env_example() -> str:
    return deploy_text(".env.example")


def test_env_example_has_health_and_backup_vars():
    """FR-1226, FR-1232: новые переменные описаны в .env.example; значений секретов нет."""
    text = env_example()
    for name in ("HEALTH_ALLOWED_IPS", "BACKUP_EXPORT_DIR", "BACKUP_AGE_KEY_FILE"):
        assert name in text, f"в .env.example нет {name}"
    assert "IMAGE_TAG" in deploy_text("docker-compose.yml"), "тег образа не описан"
    assert "HEALTH_ALLOWED_IPS=127.0.0.1" in text
    assert "BACKUP_EXPORT_DIR=/mnt/backup/crm" in text
    assert "BACKUP_AGE_KEY_FILE=/etc/crm/backup-age.key" in text
    assert re.search(r"#\s*IMAGE_TAG", text), "нет комментария про IMAGE_TAG"
    for line in text.splitlines():
        if line.startswith(("HEALTH_ALLOWED_IPS=", "BACKUP_EXPORT_DIR=", "BACKUP_AGE_KEY_FILE=")):
            assert "PASSWORD" not in line and "SECRET" not in line and "TOKEN" not in line


def test_compose_has_logging_limits_for_every_service():
    """FR-1239, NFR-884: у каждой службы json-file с max-size и max-file."""
    compose = deploy_text("docker-compose.yml")
    assert re.search(r"x-logging:\s*&\S+", compose), "нет общего якоря x-logging"
    logging_block = re.search(r"x-logging:\s*&\S+\s*\n((?:  +.*\n)+)", compose)
    assert logging_block, "не разобрать x-logging"
    block = logging_block.group(1)
    assert "json-file" in block and "max-size: 10m" in block and 'max-file: "5"' in block, block
    services = compose_services()
    assert services, "не удалось разобрать службы"
    for name, text in services.items():
        assert "logging: *default-logging" in text, f"у службы {name} нет logging"


def test_images_use_image_tag():
    """FR-1240: образы портала и nginx собираются с тегом версии."""
    compose = deploy_text("docker-compose.yml")
    assert "crm-portal:${IMAGE_TAG:-local}" in compose
    assert "crm-portal-nginx:${IMAGE_TAG:-local}" in compose


def test_backup_status_volume_is_not_backups():
    """FR-1237, риск ПДн: в web монтируются только маркеры, дампы backups — нет."""
    compose = deploy_text("docker-compose.yml")
    services = compose_services()
    for name in ("web", "web-heavy"):
        text = services[name]
        assert "backup-status:/backup-status:ro" in text, f"у {name} нет тома статуса копий"
        assert "backups:/" not in text, f"дампы backups не должны монтироваться в {name}"
    assert re.search(r"^  backup-status:", compose, re.M), "нет тома backup-status"


def test_scheduler_and_poller_have_healthchecks():
    """FR-1228: у scheduler и notify-poller healthcheck по ключу Valkey."""
    services = compose_services()
    for name, key in (("scheduler", "crm:heartbeat:scheduler"),
                      ("notify-poller", "crm:heartbeat:notify_poller")):
        text = services[name]
        assert "healthcheck:" in text, f"у {name} нет healthcheck"
        assert key in text, f"healthcheck {name} не проверяет {key}"


def test_backup_has_healthcheck_on_marker():
    """FR-1230, FR-1236: у backup healthcheck по свежести маркера копии."""
    text = compose_services()["backup"]
    assert "healthcheck:" in text, "у backup нет healthcheck"
    assert "last-backup.json" in text, "healthcheck backup не смотрит маркер"
    assert "-mmin -1560" in text, "порог свежести копии должен быть 26 часов"


def test_settings_parse_health_and_backup_paths(settings):
    """FR-1226, FR-1236: настройки разобраны; пустой allowlist — fail-closed."""
    assert isinstance(settings.HEALTH_ALLOWED_IPS, list)
    assert settings.HEALTH_ALLOWED_IPS == [] or all(isinstance(item, str) for item in settings.HEALTH_ALLOWED_IPS)
    assert str(settings.BACKUP_STATUS_DIR).endswith("backup-status")