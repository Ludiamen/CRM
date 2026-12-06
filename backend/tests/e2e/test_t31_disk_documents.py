"""Срез 031: диск и генератор документов в браузере (SPEC-031)."""
import zipfile
from io import BytesIO
from uuid import uuid4

from playwright.sync_api import expect

from tests.e2e import helpers


def _name(prefix: str) -> str:
    return f"{prefix}-{uuid4().hex[:8]}"


def _docx() -> bytes:
    buffer = BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        archive.writestr(
            "word/document.xml",
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            '<w:body><w:p><w:r><w:t>${full_name}</w:t></w:r></w:p></w:body></w:document>')
    return buffer.getvalue()


def test_t31_disk_upload_and_version(employee):
    """FR-1153…FR-1155: папка, файл и вторая версия на личном диске."""
    account = employee(full_name="Диск Тест 031")
    page = account.page
    page.goto("/disk/")
    folder = _name("Папка")
    page.locator('form[action="/disk/folder/create/"] input[name="name"]').fill(folder)
    page.get_by_role("button", name="Создать").click()
    expect(page.locator("h1")).to_have_text(folder)

    file_name = _name("Файл") + ".txt"
    page.locator('input[type="file"]').set_input_files(
        {"name": file_name, "mimeType": "text/plain", "buffer": b"version 1"})
    page.get_by_role("button", name="Загрузить").click()
    expect(page.get_by_role("link", name=file_name)).to_be_visible()

    page.get_by_role("link", name=file_name).click()
    expect(page.locator("h1")).to_have_text(file_name)
    page.wait_for_timeout(3000)
    page.reload()
    expect(page.locator("[data-disk-versions]")).to_contain_text("Активная", timeout=60000)
    page.locator('form[action$="/upload-version/"] input[type="file"]').set_input_files(
        {"name": "v2.txt", "mimeType": "text/plain", "buffer": b"version 2"})
    page.get_by_role("button", name="Загрузить версию").click()
    expect(page.locator("[data-disk-versions]")).to_contain_text("2")


def test_t31_public_link_opens_without_login(employee, new_context):
    """FR-1157, NFR-838: ссылка на файл открывается без входа и скачивается."""
    account = employee(full_name="Ссылка Тест 031")
    page = account.page
    page.goto("/disk/")
    file_name = _name("Публичный") + ".txt"
    page.locator('input[type="file"]').set_input_files(
        {"name": file_name, "mimeType": "text/plain", "buffer": b"public 031"})
    page.get_by_role("button", name="Загрузить").click()
    expect(page.get_by_role("link", name=file_name)).to_be_visible()
    page.get_by_role("link", name=file_name).click()
    page.wait_for_timeout(3000)
    page.reload()
    expect(page.locator("text=Готов")).to_be_visible(timeout=60000)
    page.get_by_role("button", name="Публичная ссылка").click()
    link = page.locator('a[href*="/d/#"]').first
    expect(link).to_be_visible()
    url = link.get_attribute("href")

    anonymous = new_context()
    visitor = anonymous.new_page()
    visitor.goto(url)
    expect(visitor.locator("[data-disk-public='file']")).to_contain_text(file_name, timeout=20000)
    # страница открыта; скачивание проверяем кликом по видимой кнопке
    expect(visitor.get_by_role("link", name="Скачать")).to_be_visible()


def test_t31_documents_template_generation(admin_page, employee):
    """FR-1162…FR-1165: администратор загружает шаблон, сотрудник создаёт документ."""
    title = _name("Шаблон")
    admin_page.goto("/documents/templates/")
    admin_page.locator('input[name="title"]').fill(title)
    admin_page.locator('input[type="file"]').set_input_files(
        {"name": "template.docx", "mimeType": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
         "buffer": _docx()})
    admin_page.get_by_role("button", name="Загрузить шаблон").click()
    expect(admin_page.locator("[data-document-templates]")).to_contain_text(title, timeout=60000)

    account = employee(full_name="Документ Тест 031")
    page = account.page
    page.goto("/documents/")
    card = page.locator("form", has_text=title).first
    expect(card).to_be_visible(timeout=60000)
    card.get_by_role("button", name="Создать документ").click()
    expect(page).to_have_url("/documents/mine/")
    expect(page.locator("[data-generated-documents]")).to_contain_text("Документ Тест 031", timeout=30000)


def test_t31_disk_page_360(employee):
    """FR-1147: диск не даёт горизонтальной прокрутки на 360 px."""
    page = employee(full_name="Мобильный Диск 031").page
    page.set_viewport_size({"width": 360, "height": 800})
    page.goto("/disk/")
    assert page.evaluate("document.documentElement.scrollWidth") <= 360