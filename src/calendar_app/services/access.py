from __future__ import annotations

from ..domain.models import ROLE_ADMIN, ROLE_ORGANIZER, Event, User


class AccessPolicy:

    @staticmethod
    def can_create_event(actor: User) -> bool:
        return actor.role in (ROLE_ORGANIZER, ROLE_ADMIN)

    @staticmethod
    def can_edit(actor: User, event: Event) -> bool:
        if actor.role == ROLE_ADMIN:
            return True
        return actor.role == ROLE_ORGANIZER and event.organizer_id == actor.id

    @classmethod
    def can_view_subscribers(cls, actor: User, event: Event) -> bool:
        return cls.can_edit(actor, event)

    @staticmethod
    def can_assign_roles(actor: User) -> bool:
        return actor.role == ROLE_ADMIN
