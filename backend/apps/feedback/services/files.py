"""Вложения обращений: StoredFile, ClamAV, эскизы (SPEC-045 FR-1304)."""
import logging
import pathlib

from django.conf import settings
from django.utils import timezone

from apps.core.models import StoredFile
from apps.core.services import files as core_files, thumbs, uploads
from apps.feedback.models import FeedbackAttachment
from apps.feedback.services.errors import FeedbackError

logger = logging.getLogger(__name__)
PURPOSE = StoredFile.Purpose.FEEDBACK.value
MAX_FILES = 5
MAX_FILE = 20 * 1024 * 1024
IMAGE_FORMATS = {"png", "jpeg", "webp"}
_REFUSALS = {"too_big": ("file_too_big", "Файл больше 20 МБ."),
             "executable": ("file_type", "Недопустимый тип файла."),
             "encrypted": ("file_type", "Зашифрованный файл не принимается.")}


def _check(uploaded) -> tuple[str, bytes]:
    if uploaded is None:
        raise FeedbackError("file_missing", "files", "Файл не выбран.")
    name = str(uploaded.name)[:255]
    data = uploaded.read()
    reason = uploads.reject_reason(name, data, len(data), MAX_FILE)
    if reason:
        code, message = _REFUSALS[reason]
        raise FeedbackError(code, "files", message)
    if name.lower().endswith(".pdf") and data.startswith(b"%PDF-"):
        return name, data
    try:
        image_format = uploads.detect_image(data)
    except uploads.ImageTooLarge:
        raise FeedbackError("file_type", "files", "Недопустимый тип файла.") from None
    except uploads.ImageError:
        raise FeedbackError("file_type", "files", "Недопустимый тип файла.") from None
    if image_format not in IMAGE_FORMATS:
        raise FeedbackError("file_type", "files", "Недопустимый тип файла.")
    return name, data


def add_uploads(user, item, uploaded_files) -> list:
    files = [upload for upload in (uploaded_files or []) if upload is not None]
    if not files:
        return []
    existing = item.attachments.count()
    if existing + len(files) > MAX_FILES:
        raise FeedbackError("too_many_files", "files", "Не больше 5 файлов.")
    checked = [_check(uploaded) for uploaded in files]
    created = []
    for name, data in checked:
        stored = uploads.store(data, name, PURPOSE)
        attachment = FeedbackAttachment.objects.create(
            item=item, file=stored, name=name, uploaded_by=user, uploaded_at=timezone.now())
        created.append(attachment)
    return created


def still_waiting(stored) -> bool:
    return stored.status == StoredFile.Status.PENDING and FeedbackAttachment.objects.filter(file=stored).exists()


def _remove_partial_thumbs(stored_id) -> None:
    folder = pathlib.Path(settings.PROTECTED_ROOT) / "attachments" / "thumbs"
    for path in folder.glob(f"{stored_id}.*"):
        try:
            path.unlink()
        except FileNotFoundError:
            pass


def clean(stored) -> list:
    leftovers = uploads.move(stored, StoredFile.Status.CLEAN)
    relative = ""
    try:
        relative = thumbs.build(core_files.attachment_path(stored), stored.pk)
    except Exception as exc:  # noqa: BLE001
        _remove_partial_thumbs(stored.pk)
        logger.warning("feedback thumbs: сбой построения эскиза (%s)", type(exc).__name__)
    if relative:
        FeedbackAttachment.objects.filter(file=stored).update(thumb=relative)
    return leftovers


def found(stored, signature: str) -> list:
    return uploads.move(stored, StoredFile.Status.QUARANTINE, signature)


def file_purposes() -> list:
    from apps.core.extensions import FilePurpose
    return [FilePurpose(purpose=PURPOSE, still_waiting=still_waiting, clean=clean, found=found)]
