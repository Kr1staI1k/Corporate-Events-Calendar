from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta

from ..domain.models import Reminder, from_iso, to_iso
from .events import EventRepository


class ReminderRepository:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    def add(self, subscription_id: int, minutes: int, remind_at: datetime) -> bool:
        cur = self.conn.execute(
            "INSERT OR IGNORE INTO reminders(subscription_id, remind_before_minutes, remind_at)"
            " VALUES (?, ?, ?)",
            (subscription_id, minutes, to_iso(remind_at)),
        )
        return cur.rowcount == 1

    def list_by_subscription(self, subscription_id: int) -> list[Reminder]:
        rows = self.conn.execute(
            "SELECT * FROM reminders WHERE subscription_id = ? ORDER BY remind_before_minutes",
            (subscription_id,),
        ).fetchall()
        return [self._plain(r) for r in rows]

    @staticmethod
    def _plain(r: sqlite3.Row) -> Reminder:
        return Reminder(
            id=r["id"],
            subscription_id=r["subscription_id"],
            remind_before_minutes=r["remind_before_minutes"],
            remind_at=from_iso(r["remind_at"]),
            status=r["status"],
            attempts=r["attempts"],
        )

    def due(self, now: datetime) -> list[Reminder]:
        sql = (
            "SELECT r.id AS r_id, r.subscription_id, r.remind_before_minutes, r.remind_at,"
            " r.status AS r_status, r.attempts, u.email AS u_email, u.full_name AS u_name,"
            " e.id AS e_id FROM reminders r"
            " JOIN subscriptions s ON s.id = r.subscription_id"
            " JOIN users u ON u.id = s.user_id"
            " JOIN events e ON e.id = s.event_id"
            " WHERE r.status = 'pending' AND r.remind_at <= ?"
            " AND e.status = 'active' AND e.starts_at > ?"
            " ORDER BY r.remind_at, r.id"
        )
        iso = to_iso(now)
        events = EventRepository(self.conn)
        result = []
        for r in self.conn.execute(sql, (iso, iso)).fetchall():
            result.append(
                Reminder(
                    id=r["r_id"],
                    subscription_id=r["subscription_id"],
                    remind_before_minutes=r["remind_before_minutes"],
                    remind_at=from_iso(r["remind_at"]),
                    status=r["r_status"],
                    attempts=r["attempts"],
                    user_email=r["u_email"],
                    user_name=r["u_name"],
                    event=events.get(r["e_id"]),
                )
            )
        return result

    def mark_sent(self, reminder_id: int, now: datetime) -> None:
        self.conn.execute(
            "UPDATE reminders SET status = 'sent', sent_at = ?, last_error = NULL,"
            " attempts = attempts + 1 WHERE id = ?",
            (to_iso(now), reminder_id),
        )

    def mark_failed(self, reminder_id: int, error: str, max_attempts: int) -> None:
        self.conn.execute(
            "UPDATE reminders SET attempts = attempts + 1, last_error = ?,"
            " status = CASE WHEN attempts + 1 >= ? THEN 'failed' ELSE 'pending' END"
            " WHERE id = ?",
            (error[:500], max_attempts, reminder_id),
        )

    def reschedule_for_event(self, event_id: int, starts_at: datetime) -> None:
        rows = self.conn.execute(
            "SELECT r.id, r.remind_before_minutes FROM reminders r"
            " JOIN subscriptions s ON s.id = r.subscription_id"
            " WHERE s.event_id = ? AND r.status != 'sent'",
            (event_id,),
        ).fetchall()
        for r in rows:
            at = starts_at - timedelta(minutes=r["remind_before_minutes"])
            self.conn.execute(
                "UPDATE reminders SET remind_at = ?, status = 'pending', attempts = 0 WHERE id = ?",
                (to_iso(at), r["id"]),
            )

