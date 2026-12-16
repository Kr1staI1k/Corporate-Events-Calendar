from datetime import UTC, datetime, timedelta

import pytest

from calendar_app.domain.errors import ValidationError
from calendar_app.domain.models import Event, from_iso, to_iso
from calendar_app.services.validation import (
    DESCRIPTION_MAX,
    MAX_REMIND_MINUTES,
    TITLE_MAX,
    clean_event_data,
    parse_int,
    parse_local_datetime,
    validate_dates,
    validate_remind_minutes,
    year_in_range,
)
from conftest import TZ, form

T0 = datetime(2027, 3, 1, 10, 0, tzinfo=TZ)


# ---------- parse_local_datetime ----------
@pytest.mark.parametrize("text", ["2027-03-01T10:00", "2027-03-01 10:00", "2027-03-01T10:00:00",
                                  "  2027-03-01 10:00  "])
def test_parse_accepts_supported_formats(text):
    assert parse_local_datetime(text, TZ) == T0


@pytest.mark.parametrize("text", ["", "   ", "01.03.2027 10:00", "2027-02-29 10:00",
                                  "2027-03-01 25:00", "2027-03-01", "abc", None])
def test_parse_rejects_bad_text(text):
    with pytest.raises(ValueError):
        parse_local_datetime(text, TZ)


def test_parse_attaches_timezone():
    assert parse_local_datetime("2027-03-01 10:00", TZ).utcoffset() == timedelta(hours=7)


# ---------- validate_dates ----------
def test_end_must_be_after_start():
    assert "ends_at" in validate_dates(T0, T0)
    assert "ends_at" in validate_dates(T0, T0 - timedelta(minutes=1))
    assert validate_dates(T0, T0 + timedelta(minutes=1)) == {}


def test_duration_limit_is_31_days_exclusive():
    assert validate_dates(T0, T0 + timedelta(days=30, hours=23, minutes=59)) == {}
    assert "ends_at" in validate_dates(T0, T0 + timedelta(days=31))


# ---------- year_in_range ----------
@pytest.mark.parametrize("year,ok", [(1999, False), (2000, True), (2026, True), (2100, True),
                                     (2101, False), (1, False), (9999, False)])
def test_year_in_range(year, ok):
    assert year_in_range(year) is ok


# ---------- parse_int ----------
@pytest.mark.parametrize("value,expected", [("5", 5), (" 7 ", 7), (3, 3), ("0", 0)])
def test_parse_int_ok(value, expected):
    errors: dict = {}
    assert parse_int(value, "f", errors) == expected
    assert errors == {}


@pytest.mark.parametrize("value", ["", "abc", "1.5", None, "²"])
def test_parse_int_bad(value):
    errors: dict = {}
    assert parse_int(value, "f", errors) is None
    assert "f" in errors


# ---------- validate_remind_minutes ----------
@pytest.mark.parametrize("value,expected", [("1", 1), (60, 60), (MAX_REMIND_MINUTES, MAX_REMIND_MINUTES)])
def test_remind_minutes_boundaries_ok(value, expected):
    assert validate_remind_minutes(value) == expected


@pytest.mark.parametrize("value", ["0", "-1", MAX_REMIND_MINUTES + 1, "abc", None, ""])
def test_remind_minutes_rejected(value):
    with pytest.raises(ValidationError) as exc:
        validate_remind_minutes(value)
    assert "remind_before_minutes" in exc.value.errors


# ---------- clean_event_data ----------
def test_clean_returns_trimmed_values(data):
    out = clean_event_data(form(data, title="  Тема  ", description="  текст  "), TZ)
    assert out["title"] == "Тема" and out["description"] == "текст"
    assert out["starts_at"].tzinfo is not None and out["organizer_id"] is None


def test_clean_collects_all_errors_at_once(data):
    raw = form(data, title="", category_id="x", starts_at="bad", ends_at="")
    with pytest.raises(ValidationError) as exc:
        clean_event_data(raw, TZ)
    assert set(exc.value.errors) == {"title", "category_id", "starts_at", "ends_at"}


def test_title_and_description_length_boundaries(data):
    clean_event_data(form(data, title="я" * TITLE_MAX, description="я" * DESCRIPTION_MAX), TZ)
    for field, size in (("title", TITLE_MAX + 1), ("description", DESCRIPTION_MAX + 1)):
        with pytest.raises(ValidationError) as exc:
            clean_event_data(form(data, **{field: "я" * size}), TZ)
        assert field in exc.value.errors


def test_organizer_id_is_optional_but_must_be_number(data):
    assert clean_event_data(form(data, organizer_id="5"), TZ)["organizer_id"] == 5
    assert clean_event_data(form(data, organizer_id=""), TZ)["organizer_id"] is None
    with pytest.raises(ValidationError):
        clean_event_data(form(data, organizer_id="x"), TZ)


def test_end_before_start_error_is_attached_to_end_field(data):
    with pytest.raises(ValidationError) as exc:
        clean_event_data(form(data, starts_at="2027-03-01 10:00", ends_at="2027-03-01 09:00"), TZ)
    assert list(exc.value.errors) == ["ends_at"]


# ---------- Event.overlaps (правило пересечения) ----------
def make(start_h: int, end_h: int) -> Event:
    base = datetime(2027, 3, 1, tzinfo=UTC)
    return Event(id=None, title="e", category_id=1, location_id=1, organizer_id=1,
                 starts_at=base + timedelta(hours=start_h), ends_at=base + timedelta(hours=end_h))


@pytest.mark.parametrize("other,expected", [
    ((10, 12), True),    # совпадает
    ((9, 11), True),     # перекрывает начало
    ((11, 13), True),    # перекрывает конец
    ((10, 11), True),    # внутри
    ((8, 13), True),     # охватывает
    ((8, 10), False),    # заканчивается в момент начала
    ((12, 14), False),   # начинается в момент окончания
    ((1, 5), False),     # раньше
    ((20, 22), False),   # позже
])
def test_overlaps_rule(other, expected):
    base = make(10, 12)
    assert base.overlaps(make(*other)) is expected
    assert make(*other).overlaps(base) is expected  # симметрично


# ---------- время в БД ----------
def test_iso_roundtrip_and_utc_conversion():
    local = datetime(2027, 3, 1, 10, 0, tzinfo=TZ)
    assert to_iso(local) == "2027-03-01T03:00:00Z"
    assert from_iso("2027-03-01T03:00:00Z") == local


def test_to_iso_requires_timezone():
    with pytest.raises(ValueError):
        to_iso(datetime(2027, 3, 1, 10, 0))
