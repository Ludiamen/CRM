"""Ошибки служб встреч: код, поле и текст для формы (PLAN-016)."""


class CalendarError(Exception):
    def __init__(self, code: str, message: str, field: str = ""):
        super().__init__(message)
        self.code = code
        self.message = message
        self.field = field
