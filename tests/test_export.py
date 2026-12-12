import csv
import io

import pytest

from calendar_app.export import to_csv, to_ical
from calendar_app.services import EventService
from conftest import TZ, form, utc


@pytest.fixture()
def events(conn, data):
    svc = EventService(conn, TZ)
    svc.create(data["org"], form(data, title="Тренинг, часть 1; важно", description="Строка 1\nСтрока 2"))
    svc.create(data["org"], form(data, title="=SUM(A1)", location_id=data["room2"].id))
    return svc.list_range()


def test_csv_opens_as_excel_format(events):
    text = to_csv(events, TZ)
    assert text.startswith("﻿")
    rows = list(csv.reader(io.StringIO(text.lstrip("﻿")), delimiter=";"))
    assert rows[0][:3] == ["ID", "Название", "Категория"]
    assert len(rows) == 3
    assert rows[1][1] == "Тренинг, часть 1; важно"
    assert rows[1][5] == "2026-12-10 10:00" and rows[1][6] == "2026-12-10 11:00"
    assert rows[1][8] == "Строка 1\nСтрока 2"


def test_csv_injection_escaped(events):
    rows = list(csv.reader(io.StringIO(to_csv(events, TZ).lstrip("﻿")), delimiter=";"))
    assert rows[2][1] == "'=SUM(A1)"


def test_ical_structure(events):
    ics = to_ical(events, now=utc(2026, 12, 1, 0, 0))
    assert ics.endswith("\r\n") and "\n" not in ics.replace("\r\n", "")
    assert ics.startswith("BEGIN:VCALENDAR\r\nVERSION:2.0\r\n")
    assert ics.count("BEGIN:VEVENT") == ics.count("END:VEVENT") == 2
    assert "DTSTART:20261210T030000Z" in ics
    assert "DTEND:20261210T040000Z" in ics
    assert "UID:event-1@corp-calendar" in ics
    assert "DTSTAMP:20261201T000000Z" in ics


def test_ical_escaping_and_folding(events):
    ics = to_ical(events, now=utc(2026, 12, 1))
    unfolded = ics.replace("\r\n ", "")
    assert r"SUMMARY:Тренинг\, часть 1\; важно" in unfolded
    assert "DESCRIPTION:Строка 1\\nСтрока 2" in unfolded
    for line in ics.split("\r\n"):
        assert len(line.encode("utf-8")) <= 75


def test_ical_cancelled_status(conn, data, events):
    EventService(conn, TZ).cancel(data["org"], events[0].id)
    ics = to_ical(EventService(conn, TZ).list_range(), now=utc(2026, 12, 1))
    assert "STATUS:CANCELLED" in ics and "STATUS:CONFIRMED" in ics


def test_empty_export_is_valid(conn):
    assert to_csv([], TZ).count("\r\n") == 1
    ics = to_ical([], now=utc(2026, 12, 1))
    assert "BEGIN:VCALENDAR" in ics and "VEVENT" not in ics
