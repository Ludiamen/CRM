"""Срез 033: коллабы с внешними гостями в браузере (SPEC-033, FR-1187…FR-1200, NFR-857, NFR-859).

Четыре сценария приёмки:
1. сотрудник создаёт коллабу и видит чат, задачи, диск и участников;
2. владелец приглашает гостя: письмо в Mailpit, ссылка с кодом во фрагменте,
   пароль и вход без TOTP; гость видит только свою коллабу, а `/staff/`,
   `/search/`, `/feed/` и чужая коллаба дают 404;
3. гость пишет в чат, создаёт задачу и загружает файл; сотрудник видит их;
   исключение гостя и мягкое удаление коллабы;
4. 360 px: список, страница коллабы и вход гостя без горизонтальной прокрутки.

Стенд — по образцу `test_t32_bots.py`: сотрудники заводятся фикстурой
`employee`, администратор — `admin_page`, отдельные контексты — `new_context`,
письмо читается из Mailpit через `helpers.wait_mail` по шаблону
`collab.invitation`. Код приглашения в тексте проверок не печатается.
"""
import re
import time
from uuid import uuid4

from playwright.sync_api import expect

from tests import factories
from tests.e2e import helpers, helpers_messenger, helpers_org

COLLAB_URL = re.compile(r"/collab/(\d+)/$")
JOIN_PASSWORD_URL = re.compile(r"/collab/join/password/$")
COLLAB_INDEX_URL = re.compile(r"/collab/$")


def _name(prefix: str) -> str:
    return f"{prefix}-{uuid4().hex[:8]}"


def _create_collab(page, title: str, description: str = "") -> int:
    """Создаёт коллабу формой `/collab/new/`; возвращает номер из адреса страницы."""
    page.goto("/collab/new/")
    form = page.locator("form[data-collab-new]")
    form.locator('input[name="title"]').fill(title)
    form.locator('textarea[name="description"]').fill(description)
    form.get_by_role("button", name="Создать").click()
    page.wait_for_url(COLLAB_URL)
    return int(COLLAB_URL.search(page.url).group(1))


def _invite_guest(owner_page, mailpit, new_context, collab_id: int, full_name: str):
    """Приглашает гостя, читает письмо и проходит ссылку и пароль.

    Возвращает `(страница_гостя, почта_гостя, пароль)`; пароль — только для формы,
    в вывод не попадает.
    """
    email = factories.new_email("guest33")
    owner_page.goto(f"/collab/{collab_id}/invites/")
    form = owner_page.locator("form[data-collab-invite-form]")
    form.locator('input[name="full_name"]').fill(full_name)
    form.locator('input[name="email"]').fill(email)
    form.get_by_role("button", name="Отправить приглашение").click()
    expect(owner_page.locator("[data-collab-invites]")).to_contain_text("Гость")

    mail = helpers.wait_mail(mailpit, email, "collab.invitation")
    link = helpers.link_in(mail, "/collab/join/")
    password = factories.new_password()
    guest = new_context().new_page()
    guest.goto(link)
    guest.wait_for_url(JOIN_PASSWORD_URL)
    guest.fill("input[name=password1]", password)
    guest.fill("input[name=password2]", password)
    guest.get_by_role("button", name="Задать пароль и войти").click()
    guest.wait_for_url(COLLAB_INDEX_URL)
    return guest, email, password


def test_t33_employee_creates_collab_with_chat_tasks_disk_and_members(admin_page, stand_admin):
    """FR-1187, FR-1193…FR-1195: созданная коллаба сразу показывает чат, задачи, диск и владельца."""
    page = admin_page

    page.goto("/collab/")
    expect(page.get_by_role("heading", name="Коллабы")).to_be_visible()
    page.get_by_role("link", name="Создать коллабу").click()
    expect(page.locator("form[data-collab-new]")).to_be_visible()

    title = _name("Коллаба")
    description = _name("Описание")
    form = page.locator("form[data-collab-new]")
    form.locator('input[name="title"]').fill(title)
    form.locator('textarea[name="description"]').fill(description)
    form.get_by_role("button", name="Создать").click()
    page.wait_for_url(COLLAB_URL)
    collab_id = int(COLLAB_URL.search(page.url).group(1))

    main = page.locator("main[data-collab-id]")
    expect(main).to_have_attribute("data-collab-id", str(collab_id))
    expect(page.get_by_role("heading", name=title)).to_be_visible()
    expect(page.locator("[data-collab-messages]")).to_be_visible()
    expect(page.locator("[data-collab-tasks]")).to_be_visible()
    expect(page.locator("[data-collab-files]")).to_be_visible()
    members = page.locator("[data-collab-members]")
    expect(members).to_contain_text(stand_admin.full_name)

    page.goto("/collab/")
    row = page.locator(f'[data-collab-id="{collab_id}"]')
    expect(row).to_contain_text(title)
    expect(row).to_contain_text(description)
    assert helpers.no_horizontal_scroll(page)


def test_t33_guest_invitation_link_password_and_isolation(admin_page, mailpit, new_context):
    """FR-1189…FR-1192, NFR-857, NFR-859: письмо, ссылка, пароль, вход без TOTP и изоляция гостя."""
    admin_page.goto("/")
    expect(admin_page.locator('a[href="/collab/"]').first).to_be_visible()

    owner = admin_page
    collab_id = _create_collab(owner, _name("Гостевая"))
    other_id = _create_collab(owner, _name("Чужая"))

    guest, _email, _password = _invite_guest(
        owner, mailpit, new_context, collab_id, f"Гость {uuid4().hex[:6]}")
    # Вход выполнен сразу после пароля, без шага TOTP `/login/code/`.
    assert "/login/code/" not in guest.url
    expect(guest.locator("#top-bar")).to_contain_text("Коллабы")

    guest.goto("/collab/")
    rows = guest.locator("[data-collab-id]")
    expect(rows).to_have_count(1)
    expect(rows.first).to_contain_text("Гостевая")

    for path in ("/staff/", "/search/", "/feed/", f"/collab/{other_id}/"):
        response = helpers_org.direct_get(guest, path)
        assert response.status == 404, f"гость открыл {path}: {response.status}"


def test_t33_guest_chat_task_file_are_seen_and_guest_removed_then_collab_deleted(
        admin_page, mailpit, new_context):
    """FR-1193…FR-1197: гость пишет, создаёт задачу и файл; сотрудник видит их; исключение и удаление."""
    owner = admin_page
    title = _name("Рабочая")
    collab_id = _create_collab(owner, title)
    guest, _email, _password = _invite_guest(
        owner, mailpit, new_context, collab_id, f"Гость {uuid4().hex[:6]}")

    chat_text = _name("Сообщение гостя")
    guest.goto(f"/collab/{collab_id}/chat/")
    form = guest.locator('form[action="/collab/%d/messages/"]' % collab_id)
    form.locator('input[name="text"]').fill(chat_text)
    form.get_by_role("button", name="Отправить").click()
    expect(guest.locator("[data-collab-history]")).to_contain_text(chat_text)
    expect(guest.locator("[data-collab-history]")).to_contain_text("Гость")

    task_title = _name("Задача гостя")
    guest.goto(f"/collab/{collab_id}/")
    task_form = guest.locator("form[data-collab-task-form]")
    task_form.locator('input[name="title"]').fill(task_title)
    task_form.locator('select[name="assignee"]').select_option(label="Гость")
    task_form.get_by_role("button", name="Создать задачу").click()
    expect(guest.locator("[data-collab-tasks]")).to_contain_text(task_title)

    file_name = _name("Файл гостя") + ".txt"
    guest.goto(f"/collab/{collab_id}/disk/")
    upload = guest.locator("form[data-collab-disk-upload]")
    upload.locator('input[type="file"]').set_input_files(
        {"name": file_name, "mimeType": "text/plain", "buffer": b"guest file 033"})
    upload.get_by_role("button", name="Загрузить").click()
    expect(guest.get_by_role("link", name=file_name)).to_be_visible()
    deadline = time.time() + 90
    while time.time() < deadline:
        guest.reload()
        if "проверяется" not in guest.locator("[data-collab-disk-files]").inner_text():
            break
        time.sleep(2)
    expect(guest.locator("[data-collab-disk-files]")).not_to_contain_text("проверяется")

    owner.goto(f"/collab/{collab_id}/")
    expect(owner.locator("[data-collab-messages]")).to_contain_text(chat_text)
    expect(owner.locator("[data-collab-tasks]")).to_contain_text(task_title)
    expect(owner.locator("[data-collab-files]")).to_contain_text(file_name)

    owner.goto(f"/collab/{collab_id}/members/")
    guest_row = owner.locator("[data-collab-members] li", has_text="Гость").first
    expect(guest_row).to_be_visible()
    guest_row.get_by_role("button", name="Исключить").click()
    expect(owner.locator("[role=status]")).to_contain_text("Участник исключён")
    assert owner.goto(f"/collab/{collab_id}/").status == 200
    expect(owner.locator("[data-collab-messages]")).to_contain_text(chat_text)

    response = guest.goto(f"/collab/{collab_id}/")
    assert response is not None and response.status == 404, "исключённый гость открыл коллабу"

    owner.on("dialog", lambda dialog: dialog.accept())
    owner.goto(f"/collab/{collab_id}/")
    owner.get_by_role("button", name="Удалить коллабу").click()
    owner.wait_for_url(COLLAB_INDEX_URL)
    expect(owner.locator(f'[data-collab-id="{collab_id}"]')).to_have_count(0)
    assert owner.goto(f"/collab/{collab_id}/").status == 404, "удалённая коллаба открывается"


def test_t33_collab_list_page_and_guest_login_360(admin_page, new_context):
    """FR-1147 (по образцу диска): список, страница коллабы и вход гостя без прокрутки на 360 px."""
    page = admin_page
    collab_id = _create_collab(page, _name("Узкая"))

    page.goto("/collab/")
    assert helpers_messenger.check_360(page), "список коллаб даёт горизонтальную прокрутку на 360 px"
    page.goto(f"/collab/{collab_id}/")
    assert helpers_messenger.check_360(page), "страница коллабы даёт горизонтальную прокрутку на 360 px"

    visitor = new_context().new_page()
    visitor.goto("/collab/login/")
    expect(visitor.get_by_role("heading", name="Вход в коллабу")).to_be_visible()
    assert helpers_messenger.check_360(visitor), "вход гостя даёт горизонтальную прокрутку на 360 px"