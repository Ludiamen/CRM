"""Срез 016: встреча и планёрка (T-16039)."""
import secrets

import pytest
from playwright.sync_api import expect

pytestmark = pytest.mark.e2e


def test_t16_create_event_and_meeting(admin_page):
    page = admin_page
    title = f"Встреча {secrets.token_hex(3)}"
    page.goto("/meetings/events/new/")
    expect(page.locator("[data-event-form]")).to_be_visible()
    page.select_option("select[name=kind]", "user")
    page.fill("input[name=title]", title)
    page.fill("input[name=date]", "2030-12-01")
    page.fill("input[name=start_time]", "10:00")
    page.fill("input[name=end_time]", "11:00")
    page.click("button[type=submit]")
    expect(page.locator("h1.page-title")).to_have_text(title)
    expect(page.locator("[data-event-card]")).to_be_visible()

    page.click("text=Сделать планёркой")
    expect(page.get_by_role("heading", name="Повестка")).to_be_visible()
    page.fill("[data-agenda-form] input[name=title]", "Первый вопрос")
    page.click("[data-agenda-form] button[type=submit]")
    expect(page.locator("[data-agenda]")).to_contain_text("Первый вопрос")

    page.fill("[data-protocol-form] textarea[name=text]", "Решение по вопросу")
    page.check("[data-protocol-form] input[name=outside]")
    page.click("[data-protocol-form] button[type=submit]")
    expect(page.locator("[data-protocol]")).to_contain_text("Решение по вопросу")


def _activate_without_mail(admin_page, new_context):
    import subprocess

    from tests import factories
    from tests.e2e import helpers

    guest = helpers.Account(email=factories.new_email("emp"), password=factories.new_password(),
                            full_name="Гость Встречи")
    helpers.create_employee(admin_page, guest.email, full_name=guest.full_name)
    code = (
        "from apps.core.models import User; from apps.core.services import links; "
        f"u=User.objects.get(email='{guest.email}'); "
        "print(links.invitation_url(links.issue(u, 'activation')[1]))"
    )
    cmd = ["docker", "compose", "-f", "/home/gpgr/Документы/CRM/deploy/docker-compose.yml",
           "--profile", "dev", "exec", "-T", "standtools", "python", "manage.py", "shell", "-c", code]
    link = subprocess.run(cmd, capture_output=True, text=True, check=True, timeout=120).stdout.strip().splitlines()[-1]
    context = new_context()
    guest.page = context.new_page()
    guest.totp_secret, guest.backup_codes = helpers.walk_activation(guest.page, link, guest.password)
    return guest


def test_t16_invitation_and_answer(admin_page, mailpit, new_context):
    import secrets

    from tests.e2e import helpers

    guest = _activate_without_mail(admin_page, new_context)
    title = f"С приглашением {secrets.token_hex(3)}"
    admin_page.goto("/meetings/events/new/")
    admin_page.select_option("select[name=kind]", "user")
    admin_page.fill("input[name=title]", title)
    admin_page.fill("input[name=date]", "2030-12-03")
    admin_page.fill("input[name=start_time]", "10:00")
    admin_page.fill("input[name=end_time]", "11:00")
    select = admin_page.locator("select[name=participants]")
    option = select.locator("option", has_text=guest.email).first
    select.select_option(value=option.get_attribute("value"))
    admin_page.click("button[type=submit]")
    expect(admin_page.locator("[data-participants]")).to_contain_text(guest.full_name)

    context = new_context()
    page = context.new_page()
    helpers.sign_in(page, guest)
    page.goto("/meetings/invitations/")
    page.get_by_role("link", name=title).click()
    page.click("button[value=accepted]")
    expect(page.locator("[data-participants]")).to_contain_text("Да")
