from __future__ import annotations

import sqlite3

from ..db import write_tx
from ..domain.errors import NotFound, PermissionDenied, ValidationError
from ..domain.models import ROLE_ADMIN, ROLES, User
from ..repositories import UserRepository
from .access import AccessPolicy


class UserService:
    def __init__(self, conn: sqlite3.Connection, policy: AccessPolicy | None = None):
        self.conn = conn
        self.policy = policy or AccessPolicy()
        self.users = UserRepository(conn)

    def list(self) -> list[User]:
        return self.users.list()

    def get(self, user_id: int) -> User | None:
        return self.users.get(user_id)

    def assign_role(self, actor: User, user_id: int, role: str) -> User:
        if not self.policy.can_assign_roles(actor):
            raise PermissionDenied("Назначать роли может только администратор")
        if role not in ROLES:
            raise ValidationError({"role": "Неизвестная роль"})
        target = self.users.get(user_id)
        if target is None:
            raise NotFound("Пользователь не найден")
        if target.id == actor.id and role != ROLE_ADMIN:
            raise ValidationError({"role": "Нельзя снять роль администратора с самого себя"})
        with write_tx(self.conn):
            self.users.set_role(user_id, role)
        return self.users.get(user_id)
