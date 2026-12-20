from __future__ import annotations

import csv
import io
from collections.abc import Iterable
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from ..domain.models import Event

CSV_HEADER = ["ID", "Название", "Категория", "Место", "Ответственный", "Начало", "Окончание",
              "Статус", "Описание"]
STATUS_TITLES = {"active": "Запланировано", "cancelled": "Отменено"}


def to_csv(events: Iterable[Event], tz: ZoneInfo) -> str:
    buf = io.StringIO()
    writer = csv.writer(buf, delimiter=";", lineterminator="\r\n")
    writer.writerow(CSV_HEADER)
    for e in events:
        writer.writerow([
            e.id, _safe(e.title), _safe(e.category_name), _safe(e.location_name),
            _safe(e.organizer_name),
            e.starts_at.astimezone(tz).strftime("%Y-%m-%d %H:%M"),
            e.ends_at.astimezone(tz).strftime("%Y-%m-%d %H:%M"),
            STATUS_TITLES.get(e.status, e.status), _safe(e.description),
        ])
    return "\ufeff" + buf.getvalue()


def _safe(value: str) -> str:
    if value and value[0] in "=+-@":
        return "'" + value
    return value


def _escape(text: str) -> str:
    return (text.replace("\\", "\\\\").replace(";", "\\;").replace(",", "\\,")
            .replace("\r\n", "\\n").replace("\n", "\\n").replace("\r", "\\n"))


def _fold(line: str) -> str:
    out: list[str] = []
    current, size = "", 0
    for ch in line:
        n = len(ch.encode("utf-8"))
        limit = 75 if not out else 74
        if size + n > limit:
            out.append(current)
            current, size = ch, n
        else:
            current += ch
            size += n
    out.append(current)
    return "\r\n ".join(out)


def _utc(dt: datetime) -> str:
    return dt.astimezone(UTC).strftime("%Y%m%dT%H%M%SZ")


def to_ical(events: Iterable[Event], now: datetime | None = None,
            calendar_name: str = "Корпоративные события") -> str:
    stamp = _utc(now or datetime.now(UTC))
    lines = [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//Corporate Calendar//PP01//RU",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        f"X-WR-CALNAME:{_escape(calendar_name)}",
    ]
    for e in events:
        lines += [
            "BEGIN:VEVENT",
            f"UID:event-{e.id}@corp-calendar",
            f"DTSTAMP:{stamp}",
            f"DTSTART:{_utc(e.starts_at)}",
            f"DTEND:{_utc(e.ends_at)}",
            f"SUMMARY:{_escape(e.title)}",
            f"LOCATION:{_escape(e.location_name)}",
            f"CATEGORIES:{_escape(e.category_name)}",
            f"STATUS:{'CANCELLED' if e.is_cancelled else 'CONFIRMED'}",
        ]
        if e.description:
            lines.append(f"DESCRIPTION:{_escape(e.description)}")
        lines.append("END:VEVENT")
    lines.append("END:VCALENDAR")
    return "\r\n".join(_fold(line) for line in lines) + "\r\n"
