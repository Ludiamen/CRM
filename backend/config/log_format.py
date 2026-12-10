"""Форматтер журнала ошибок запросов без текста исключения.

В тексте ошибок базы данных бывают значения полей записей (персональные данные, 152-ФЗ), поэтому в вывод
контейнера идут время, уровень, логгер, сообщение Django («Internal Server Error: /путь/»), метод запроса,
класс исключения и строки стека, но не `str(exc)`; для исключений цепочки (`__cause__`, `__context__`) — то же
самое (решение 64 задач среза 006)."""

import logging
import traceback


class NoExceptionTextFormatter(logging.Formatter):
    """Как обычная строка журнала, но исключение — только класс и стек, без текста."""

    def __init__(self):
        super().__init__("%(asctime)s %(levelname)s %(name)s %(message)s")

    def format(self, record):
        # Строку без исключения строит logging.Formatter; исключение добавляем сами один раз. exc_text записи не
        # используется: его мог заполнить полным текстом другой обработчик раньше нашего.
        exc_info, exc_text = record.exc_info, record.exc_text
        record.exc_info, record.exc_text = None, None
        try:
            line = super().format(record)
        finally:
            record.exc_info, record.exc_text = exc_info, exc_text
        method = getattr(getattr(record, "request", None), "method", None)
        if method:
            line += f" [{method}]"
        if exc_info and exc_info[1] is not None:
            line += "\n" + self._without_text(exc_info[1])
        return line

    @staticmethod
    def _without_text(exc):
        parts, seen = [], set()
        while exc is not None and id(exc) not in seen:
            seen.add(id(exc))
            parts.append(_frame_lines(exc))
            if exc.__cause__ is not None:
                exc = exc.__cause__
            elif not exc.__suppress_context__:
                exc = exc.__context__
            else:
                exc = None
        return "\n".join(parts)


import json


def exception_without_text(exc) -> str:
    """Класс исключения и строки стека без `str(exc)` (ПДн, 152-ФЗ; решение 64)."""
    parts, seen = [], set()
    while exc is not None and id(exc) not in seen:
        seen.add(id(exc))
        parts.append(_frame_lines(exc))
        exc = exc.__cause__ or exc.__context__
    return "\n".join(parts)


def _frame_lines(exc) -> str:
    """Класс исключения и кадры стека без строк исходника (в них бывают литералы и данные)."""
    frames = ""
    if exc.__traceback__ is not None:
        frames = "".join(
            f'  File "{frame.filename}", line {frame.lineno}, in {frame.name}\n'
            for frame in traceback.extract_tb(exc.__traceback__)
        )
    return f"{type(exc).__module__}.{type(exc).__qualname__}\n{frames}".rstrip("\n")


class JsonFormatter(logging.Formatter):
    """Журнал одной строкой JSON (NFR-23): без текста исключения и без параметров запроса."""

    def format(self, record):
        payload = {
            "time": self.formatTime(record, "%Y-%m-%dT%H:%M:%S%z"),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
        }
        request = getattr(record, "request", None)
        if request is not None:
            payload["method"] = getattr(request, "method", None)
            payload["path"] = getattr(request, "path", None)
        status = getattr(record, "status_code", None)
        if status is not None:
            payload["status"] = status
        if record.exc_info and record.exc_info[1] is not None:
            payload["exception"] = exception_without_text(record.exc_info[1])
        return json.dumps(payload, ensure_ascii=False)
