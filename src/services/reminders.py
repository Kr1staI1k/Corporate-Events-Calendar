from __future__ import annotations

import logging
import sqlite3
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from ..db import write_tx
from ..domain.models import Reminder
from ..notifications import Mailer, MailError
from ..repositories import ReminderRepository

log = logging.getLogger(__name__)
MAX_ATTEMPTS = 3


def build_message(reminder: Reminder, tz: ZoneInfo) -> tuple[str, str]:
    e = reminder.event
    assert e is not None
    start = e.starts_at.astimezone(tz).strftime("%d.%m.%Y %H:%M")
    end = e.ends_at.astimezone(tz).strftime("%H:%M")
    subject = f"Напоминание: {e.title} — {start}"
    body = (
        f"Здравствуйте, {reminder.user_name}!\n\n"
        f"Напоминаем о событии «{e.title}».\n"
        f"Когда: {start}–{end}\n"
        f"Где: {e.location_name}\n"
        f"Категория: {e.category_name}\n"
        f"Ответственный: {e.organizer_name}\n"
    )
    if e.description:
        body += f"\n{e.description}\n"
    return subject, body


class ReminderService:
    def __init__(self, conn: sqlite3.Connection, mailer: Mailer, tz: ZoneInfo,
                 max_attempts: int = MAX_ATTEMPTS):
        self.conn = conn
        self.mailer = mailer
        self.tz = tz
        self.max_attempts = max_attempts
        self.reminders = ReminderRepository(conn)

    def send_due(self, now: datetime | None = None) -> tuple[int, int]:

        now = now or datetime.now(UTC)
        sent = failed = 0
        for rem in self.reminders.due(now):
            subject, body = build_message(rem, self.tz)
            try:
                self.mailer.send(rem.user_email, subject, body)
            except MailError as exc:
                failed += 1
                log.warning("Напоминание %s не отправлено: %s", rem.id, exc)
                with write_tx(self.conn):
                    self.reminders.mark_failed(rem.id, str(exc), self.max_attempts)
                continue
            sent += 1
            with write_tx(self.conn):
                self.reminders.mark_sent(rem.id, now)
        return sent, failed
