from __future__ import annotations


class AppError(Exception):
    """Базовая ошибка приложения."""


class ValidationError(AppError):

    def __init__(self, errors: dict[str, str]):
        self.errors = errors
        super().__init__("; ".join(f"{k}: {v}" for k, v in errors.items()))


class ConflictError(AppError):

    def __init__(self, conflicts: list):
        self.conflicts = conflicts
        titles = ", ".join(f"«{e.title}»" for e in conflicts)
        super().__init__(f"Место занято в это время: {titles}")


class PermissionDenied(AppError):
    """Нет прав на действие."""


class NotFound(AppError):
    """Объект не найден."""
