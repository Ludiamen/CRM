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

# --- Этап 3: копии (T-37008…T-37010, FR-1230…FR-1237) ---------------------------------


def backup_script(name: str) -> str:
    return deploy_text("backup/" + name)


def test_backup_writes_checksums_and_marker():
    """FR-1230, FR-1231: sha256, атомарный маркер в backup-status."""
    text = backup_script("backup.sh")
    assert "sha256sum" in text
    assert "last-backup.json" in text and "/backup-status" in text
    assert "mktemp" in text and "mv " in text, "маркер пишется атомарно"
    for name in ("crm-", "protected-", "media-"):
        assert name in text, f"нет артефакта {name}"


def test_backup_keeps_14_days():
    """FR-1230: локальное хранение 14 дней не меняется."""
    assert "-mtime +14" in backup_script("backup.sh")


def test_verify_script_checks_dump_and_archives():
    """FR-1235: еженедельная проверка дампа и архивов, результат в маркере."""
    text = backup_script("verify.sh")
    assert "pg_restore --list" in text
    assert "tar -tzf" in text
    assert "last-verify.json" in text and "/backup-status" in text
    assert '"ok":%s' in text and "false" in text, "провал проверки тоже пишется в маркер"


def test_crontab_has_weekly_verify():
    """FR-1235: проверка раз в неделю, воскресенье 03:00 MSK."""
    text = deploy_text("backup/crontab")
    assert "0 3 * * 0" in text and "verify.sh" in text
    assert "30 1 * * *" in text and "backup.sh" in text, "ночная копия 01:30 не сломана"


def test_export_requires_age_key():
    """FR-1233: без ключа age вывоз не выполняется."""
    text = export_script()
    assert "BACKUP_AGE_KEY_FILE" in text
    assert "age -R" in text or "age --recipients-file" in text
    assert "exit 1" in text


def test_export_retention_90_days():
    """FR-1234: вывезенные копии хранятся 90 дней."""
    assert "-mtime +90" in export_script()


def test_export_keeps_latest_copy():
    """FR-1234: самая свежая копия не удаляется ротацией."""
    assert "NEWEST_DATE" in export_script()


def test_export_checks_checksums_before_encrypting():
    """FR-1232: контрольные суммы проверяются до вывоза."""
    text = export_script()
    assert "sha256sum -c" in text
    assert text.index("sha256sum -c") < text.index("age -R")


def test_backup_service_builds_custom_image():
    """FR-1233: образ backup с age, служба собирается из deploy/backup."""
    block = compose_services()["backup"]
    assert "build:" in block and "backup" in block
    dockerfile = deploy_text("backup/Dockerfile")
    assert "postgres:17-alpine" in dockerfile and "age" in dockerfile


def export_script() -> str:
    return backup_script("export.sh")


def test_shell_scripts_are_valid():
    """Синтаксис скриптов копий проверяется интерпретатором."""
    import subprocess

    from tests.support import repo_file

    for name in ("backup.sh", "verify.sh", "export.sh"):
        result = subprocess.run(["sh", "-n", str(repo_file("deploy", "backup", name))],
                                capture_output=True, text=True)
        assert result.returncode == 0, f"{name}: {result.stderr}"


# --- Этап 5: выпуск и откат (T-37015, FR-1240…FR-1242) ---------------------------------


def release_script(name: str) -> str:
    return deploy_text(name)


def test_release_runs_migrate_before_services():
    """FR-1240: миграции до пересоздания служб, health-gate, журнал выкладок."""
    text = release_script("release.sh")
    assert "migrate" in text
    assert text.index("migrate") < text.index("up -d"), "миграции до запуска служб"
    assert "restart nginx" in text
    assert "releases.md" in text


def test_release_uses_image_tag_and_health_gate():
    """FR-1240: тег версии и проверка /health/ после выпуска."""
    text = release_script("release.sh")
    assert "IMAGE_TAG" in text
    assert "/health/" in text
    assert "grep -qx ok" in text and "curl -ksfL" in text, "health-gate проверяет тело ответа, а не только код"
    assert "exit 1" in text, "отказ health-gate должен быть виден"


def test_rollback_uses_given_tag_and_records():
    """FR-1241, FR-1242: откат на переданный тег без миграций, с записью."""
    text = release_script("rollback.sh")
    assert "IMAGE_TAG" in text and "releases.md" in text
    assert "restart nginx" in text
    assert "migrate" not in text, "миграции назад не откатываются"
    assert "exit" in text


def test_ops_journals_exist():
    """FR-1242: журналы выкладок и эксплуатации ведутся и дополняются."""
    from tests.support import repo_file

    for name in ("releases.md", "incidents.md"):
        text = repo_file("docs", "ops", name).read_text(encoding="utf-8")
        assert "дополняется" in text.lower(), f"{name}: правило «только дополняется»"


def test_release_scripts_are_valid():
    """Синтаксис скриптов выпуска проверяется интерпретатором."""
    import subprocess

    from tests.support import repo_file

    for name in ("release.sh", "rollback.sh"):
        result = subprocess.run(["sh", "-n", str(repo_file("deploy", name))], capture_output=True, text=True)
        assert result.returncode == 0, f"{name}: {result.stderr}"
