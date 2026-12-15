from __future__ import annotations

from datetime import datetime
from zoneinfo import ZoneInfo

from ..domain.errors import ValidationError
from ..domain.models import MAX_EVENT_DAYS

TITLE_MAX = 200
DESCRIPTION_MAX = 2000
INPUT_FORMATS = ("%Y-%m-%dT%H:%M", "%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M:%S")
MAX_REMIND_MINUTES = 60 * 24 * 30
MIN_YEAR = 2000
MAX_YEAR = 2100


def year_in_range(year: int) -> bool:
    return MIN_YEAR <= year <= MAX_YEAR


RANGE_MESSAGE = f"Допустимы даты с {MIN_YEAR} по {MAX_YEAR} год"


def parse_local_datetime(value: str, tz: ZoneInfo) -> datetime:
    value = (value or "").strip()
    for fmt in INPUT_FORMATS:
        try:
            return datetime.strptime(value, fmt).replace(tzinfo=tz)
        except ValueError:
            continue
    raise ValueError(value)


def validate_dates(starts_at: datetime, ends_at: datetime) -> dict[str, str]:
    errors: dict[str, str] = {}
    if ends_at <= starts_at:
        errors["ends_at"] = "Дата и время окончания должны быть позже начала"
    elif (ends_at - starts_at).days >= MAX_EVENT_DAYS:
        errors["ends_at"] = f"Событие не может длиться {MAX_EVENT_DAYS} дней и более"
    return errors


def parse_int(value, field_name: str, errors: dict[str, str]) -> int | None:
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        errors[field_name] = "Выберите значение из списка"
        return None


def _clean_text(raw: dict, errors: dict[str, str]) -> tuple[str, str]:
    title = (raw.get("title") or "").strip()
    if not title:
        errors["title"] = "Укажите название"
    elif len(title) > TITLE_MAX:
        errors["title"] = f"Название длиннее {TITLE_MAX} символов"
    description = (raw.get("description") or "").strip()
    if len(description) > DESCRIPTION_MAX:
        errors["description"] = f"Описание длиннее {DESCRIPTION_MAX} символов"
    return title, description


def _clean_dates(raw: dict, tz: ZoneInfo, errors: dict[str, str]) -> tuple[datetime | None, ...]:
    parsed: dict[str, datetime | None] = {"starts_at": None, "ends_at": None}
    for key, label in (("starts_at", "начала"), ("ends_at", "окончания")):
        text = (raw.get(key) or "").strip()
        if not text:
            errors[key] = f"Укажите дату и время {label}"
            continue
        try:
            value = parse_local_datetime(text, tz)
        except ValueError:
            errors[key] = "Неверный формат даты. Пример: 2026-12-10 14:00"
            continue
        if not year_in_range(value.year):
            errors[key] = RANGE_MESSAGE
            continue
        parsed[key] = value
    starts_at, ends_at = parsed["starts_at"], parsed["ends_at"]
    if starts_at and ends_at:
        errors.update(validate_dates(starts_at, ends_at))
    return starts_at, ends_at


def clean_event_data(raw: dict, tz: ZoneInfo) -> dict:

    errors: dict[str, str] = {}
    title, description = _clean_text(raw, errors)
    category_id = parse_int(raw.get("category_id"), "category_id", errors)
    location_id = parse_int(raw.get("location_id"), "location_id", errors)
    organizer_id = None
    if raw.get("organizer_id") not in (None, ""):
        organizer_id = parse_int(raw.get("organizer_id"), "organizer_id", errors)
    starts_at, ends_at = _clean_dates(raw, tz, errors)
    if errors:
        raise ValidationError(errors)
    return {
        "title": title,
        "description": description,
        "category_id": category_id,
        "location_id": location_id,
        "organizer_id": organizer_id,
        "starts_at": starts_at,
        "ends_at": ends_at,
    }


def validate_remind_minutes(value) -> int:
    errors: dict[str, str] = {}
    minutes = parse_int(value, "remind_before_minutes", errors)
    if minutes is None:
        errors["remind_before_minutes"] = "Укажите число минут"
    elif minutes <= 0 or minutes > MAX_REMIND_MINUTES:
        errors["remind_before_minutes"] = "Напоминание: от 1 минуты до 30 дней до события"
    if errors:
        raise ValidationError(errors)
    return minutes
