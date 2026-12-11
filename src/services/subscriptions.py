from __future__ import annotations

import sqlite3
from datetime import timedelta

from ..db import write_tx
from ..domain.errors import NotFound, PermissionDenied, ValidationError
from ..domain.models import Event, Subscription, User
from ..repositories import EventRepository, ReminderRepository, SubscriptionRepository
from .access import AccessPolicy
from .validation import validate_remind_minutes


class SubscriptionService:
    def __init__(self, conn: sqlite3.Connection, default_minutes: int = 60,
                 policy: AccessPolicy | None = None):
        self.conn = conn
        self.default_minutes = default_minutes
        self.policy = policy or AccessPolicy()
        self.events = EventRepository(conn)
        self.subs = SubscriptionRepository(conn)
        self.reminders = ReminderRepository(conn)

    def _event(self, event_id: int) -> Event:
        event = self.events.get(event_id)
        if event is None:
            raise NotFound("Событие не найдено")
        return event

    def subscribe(self, user: User, event_id: int, minutes=None) -> tuple[Subscription, bool]:
        event = self._event(event_id)
        if event.is_cancelled:
            raise ValidationError({"status": "Событие отменено, подписаться нельзя"})
        n = validate_remind_minutes(self.default_minutes if minutes in (None, "") else minutes)
        with write_tx(self.conn):
            sub, created = self.subs.add(event_id, user.id)
            self.reminders.add(sub.id, n, event.starts_at - timedelta(minutes=n))
        return sub, created

    def unsubscribe(self, user: User, event_id: int) -> bool:
        self._event(event_id)
        with write_tx(self.conn):
            return self.subs.remove(event_id, user.id)

    def is_subscribed(self, user: User, event_id: int) -> bool:
        return self.subs.get(event_id, user.id) is not None

    def subscribers(self, actor: User, event_id: int) -> list[Subscription]:
        event = self._event(event_id)
        if not self.policy.can_view_subscribers(actor, event):
            raise PermissionDenied("Список подписчиков доступен только ответственному")
        return self.subs.list_by_event(event_id)

    def my_events(self, user: User) -> list[Event]:
        return self.events.list_by_subscriber(user.id)
