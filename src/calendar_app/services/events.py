from __future__ import annotations

import sqlite3
from datetime import datetime
from zoneinfo import ZoneInfo

from ..db import write_tx
from ..domain.errors import ConflictError, NotFound, PermissionDenied, ValidationError
from ..domain.models import (
    ROLE_ADMIN,
    STATUS_ACTIVE,
    STATUS_CANCELLED,
    Event,
    User,
)
from ..repositories import (
    CategoryRepository,
    EventRepository,
    LocationRepository,
    ReminderRepository,
    UserRepository,
)
from .access import AccessPolicy
from .validation import clean_event_data


class EventService:
    def __init__(self, conn: sqlite3.Connection, tz: ZoneInfo, policy: AccessPolicy | None = None):
        self.conn = conn
        self.tz = tz
        self.policy = policy or AccessPolicy()
        self.events = EventRepository(conn)
        self.categories = CategoryRepository(conn)
        self.locations = LocationRepository(conn)
        self.users = UserRepository(conn)
        self.reminders = ReminderRepository(conn)

    # ---- чтение ----
    def get(self, event_id: int) -> Event:
        event = self.events.get(event_id)
        if event is None:
            raise NotFound("Событие не найдено")
        return event

    def list_range(
        self,
        start: datetime | None = None,
        end: datetime | None = None,
        category_id: int | None = None,
        include_cancelled: bool = True,
    ) -> list[Event]:
        return self.events.list_range(start, end, category_id, include_cancelled)

    # ---- запись ----
    def _validated(self, raw: dict) -> dict:
        data = clean_event_data(raw, self.tz)
        self._check_refs(data)
        return data

    def _check_refs(self, data: dict) -> None:
        errors: dict[str, str] = {}
        if self.categories.get(data["category_id"]) is None:
            errors["category_id"] = "Категория не найдена"
        if self.locations.get(data["location_id"]) is None:
            errors["location_id"] = "Место не найдено"
        if errors:
            raise ValidationError(errors)

    def _resolve_organizer(self, actor: User, data: dict, current: int | None = None) -> int:
        wanted = data.get("organizer_id")
        if actor.role == ROLE_ADMIN and wanted:
            user = self.users.get(wanted)
            if user is None or user.role not in ("organizer", ROLE_ADMIN):
                raise ValidationError(
                    {"organizer_id": "Ответственным может быть только пользователь с такой ролью"}
                )
            return wanted
        return current if current is not None else actor.id

    def create(self, actor: User, raw: dict) -> Event:
        if not self.policy.can_create_event(actor):
            raise PermissionDenied("Создавать события могут ответственные и администраторы")
        data = self._validated(raw)
        with write_tx(self.conn):
            conflicts = self.events.find_conflicts(
                data["location_id"], data["starts_at"], data["ends_at"]
            )
            if conflicts:
                raise ConflictError(conflicts)
            event = Event(
                id=None,
                title=data["title"],
                description=data["description"],
                category_id=data["category_id"],
                location_id=data["location_id"],
                organizer_id=self._resolve_organizer(actor, data),
                starts_at=data["starts_at"],
                ends_at=data["ends_at"],
            )
            return self.events.add(event)

    def update(self, actor: User, event_id: int, raw: dict) -> Event:
        event = self.get(event_id)
        if not self.policy.can_edit(actor, event):
            raise PermissionDenied("Редактировать событие может только его ответственный")
        if event.is_cancelled:
            raise ValidationError({"status": "Отменённое событие редактировать нельзя"})
        data = self._validated(raw)
        with write_tx(self.conn):
            conflicts = self.events.find_conflicts(
                data["location_id"], data["starts_at"], data["ends_at"], exclude_id=event.id
            )
            if conflicts:
                raise ConflictError(conflicts)
            time_changed = data["starts_at"] != event.starts_at
            event.title = data["title"]
            event.description = data["description"]
            event.category_id = data["category_id"]
            event.location_id = data["location_id"]
            event.organizer_id = self._resolve_organizer(actor, data, event.organizer_id)
            event.starts_at = data["starts_at"]
            event.ends_at = data["ends_at"]
            updated = self.events.update(event)
            if time_changed:
                self.reminders.reschedule_for_event(event.id, event.starts_at)
            return updated

    def cancel(self, actor: User, event_id: int) -> Event:
        event = self.get(event_id)
        if not self.policy.can_edit(actor, event):
            raise PermissionDenied("Отменить событие может только его ответственный")
        if event.is_cancelled:
            return event
        with write_tx(self.conn):
            event.status = STATUS_CANCELLED
            return self.events.update(event)


__all__ = ["STATUS_ACTIVE", "EventService"]
