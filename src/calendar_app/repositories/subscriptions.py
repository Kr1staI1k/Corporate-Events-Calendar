from __future__ import annotations

import sqlite3

from ..db import required
from ..domain.models import Subscription


class SubscriptionRepository:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    @staticmethod
    def _row(r: sqlite3.Row) -> Subscription:
        return Subscription(
            id=r["id"], event_id=r["event_id"], user_id=r["user_id"],
            user_name=r["full_name"], user_email=r["email"],
        )

    _SELECT = (
        "SELECT s.*, u.full_name, u.email FROM subscriptions s"
        " JOIN users u ON u.id = s.user_id"
    )

    def get(self, event_id: int, user_id: int) -> Subscription | None:
        r = self.conn.execute(
            self._SELECT + " WHERE s.event_id = ? AND s.user_id = ?", (event_id, user_id)
        ).fetchone()
        return self._row(r) if r else None

    def add(self, event_id: int, user_id: int) -> tuple[Subscription, bool]:
        cur = self.conn.execute(
            "INSERT OR IGNORE INTO subscriptions(event_id, user_id) VALUES (?, ?)",
            (event_id, user_id),
        )
        return required(self.get(event_id, user_id)), cur.rowcount == 1

    def remove(self, event_id: int, user_id: int) -> bool:
        cur = self.conn.execute(
            "DELETE FROM subscriptions WHERE event_id = ? AND user_id = ?", (event_id, user_id)
        )
        return cur.rowcount > 0

    def list_by_event(self, event_id: int) -> list[Subscription]:
        rows = self.conn.execute(
            self._SELECT + " WHERE s.event_id = ? ORDER BY u.full_name", (event_id,)
        ).fetchall()
        return [self._row(r) for r in rows]
