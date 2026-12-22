from __future__ import annotations

import sqlite3
from datetime import datetime, timedelta

from ..db import inserted_id, required
from ..domain.models import MAX_EVENT_DAYS, Event, from_iso, to_iso

_SELECT = """
SELECT e.*, c.name AS category_name, c.color AS category_color,
       l.name AS location_name, u.full_name AS organizer_name
FROM events e
JOIN categories c ON c.id = e.category_id
JOIN locations  l ON l.id = e.location_id
JOIN users      u ON u.id = e.organizer_id
"""


class EventRepository:
    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn

    @staticmethod
    def _row(r: sqlite3.Row) -> Event:
        return Event(
            id=r["id"],
            title=r["title"],
            description=r["description"] or "",
            category_id=r["category_id"],
            location_id=r["location_id"],
            organizer_id=r["organizer_id"],
            starts_at=from_iso(r["starts_at"]),
            ends_at=from_iso(r["ends_at"]),
            status=r["status"],
            category_name=r["category_name"],
            category_color=r["category_color"],
            location_name=r["location_name"],
            organizer_name=r["organizer_name"],
        )

    def add(self, e: Event) -> Event:
        cur = self.conn.execute(
            "INSERT INTO events(title, description, category_id, location_id, organizer_id,"
            " starts_at, ends_at, status) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (
                e.title, e.description, e.category_id, e.location_id, e.organizer_id,
                to_iso(e.starts_at), to_iso(e.ends_at), e.status,
            ),
        )
        return required(self.get(inserted_id(cur)))

    def update(self, e: Event) -> Event:
        if e.id is None:
            raise ValueError("Нельзя обновить событие без идентификатора")
        self.conn.execute(
            "UPDATE events SET title = ?, description = ?, category_id = ?, location_id = ?,"
            " organizer_id = ?, starts_at = ?, ends_at = ?, status = ?,"
            " updated_at = strftime('%Y-%m-%dT%H:%M:%SZ', 'now') WHERE id = ?",
            (
                e.title, e.description, e.category_id, e.location_id, e.organizer_id,
                to_iso(e.starts_at), to_iso(e.ends_at), e.status, e.id,
            ),
        )
        return required(self.get(e.id))

    def get(self, event_id: int) -> Event | None:
        r = self.conn.execute(_SELECT + " WHERE e.id = ?", (event_id,)).fetchone()
        return self._row(r) if r else None

    def get_many(self, event_ids: list[int]) -> dict[int, Event]:
        found: dict[int, Event] = {}
        for i in range(0, len(event_ids), 500):
            chunk = event_ids[i:i + 500]
            marks = ", ".join("?" * len(chunk))
            for r in self.conn.execute(_SELECT + f" WHERE e.id IN ({marks})", chunk):
                found[r["id"]] = self._row(r)
        return found

    def list_range(
        self,
        start: datetime | None = None,
        end: datetime | None = None,
        category_id: int | None = None,
        include_cancelled: bool = True,
    ) -> list[Event]:
        sql = _SELECT + " WHERE 1 = 1"
        params: list = []
        if start is not None:
            sql += " AND e.ends_at > ? AND e.starts_at > ?"
            params.append(to_iso(start))
            params.append(to_iso(start - timedelta(days=MAX_EVENT_DAYS)))
        if end is not None:
            sql += " AND e.starts_at < ?"
            params.append(to_iso(end))
        if category_id is not None:
            sql += " AND e.category_id = ?"
            params.append(category_id)
        if not include_cancelled:
            sql += " AND e.status = 'active'"
        sql += " ORDER BY e.starts_at, e.id"
        return [self._row(r) for r in self.conn.execute(sql, params).fetchall()]

    def find_conflicts(
        self, location_id: int, start: datetime, end: datetime, exclude_id: int | None = None
    ) -> list[Event]:
        sql = (
            _SELECT
            + " WHERE e.location_id = ? AND e.status = 'active'"
            " AND e.starts_at < ? AND e.ends_at > ?"
        )
        params: list = [location_id, to_iso(end), to_iso(start)]
        if exclude_id is not None:
            sql += " AND e.id != ?"
            params.append(exclude_id)
        sql += " ORDER BY e.starts_at"
        return [self._row(r) for r in self.conn.execute(sql, params).fetchall()]

    def list_by_subscriber(self, user_id: int) -> list[Event]:
        sql = (
            _SELECT
            + " JOIN subscriptions s ON s.event_id = e.id WHERE s.user_id = ?"
            " ORDER BY e.starts_at"
        )
        return [self._row(r) for r in self.conn.execute(sql, (user_id,)).fetchall()]

    def count_subscribers(self, event_id: int) -> int:
        r = self.conn.execute(
            "SELECT COUNT(*) AS n FROM subscriptions WHERE event_id = ?", (event_id,)
        ).fetchone()
        return int(r["n"])
