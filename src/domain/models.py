from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime

ROLE_EMPLOYEE = "employee"
ROLE_ORGANIZER = "organizer"
ROLE_ADMIN = "admin"
ROLES = (ROLE_EMPLOYEE, ROLE_ORGANIZER, ROLE_ADMIN)
ROLE_TITLES = {
    ROLE_EMPLOYEE: "Сотрудник",
    ROLE_ORGANIZER: "Ответственный",
    ROLE_ADMIN: "Администратор",
}

STATUS_ACTIVE = "active"
STATUS_CANCELLED = "cancelled"

ISO_FORMAT = "%Y-%m-%dT%H:%M:%SZ"
MAX_EVENT_DAYS = 31


def to_iso(dt: datetime) -> str:
    if dt.tzinfo is None:
        raise ValueError("Нужен datetime с часовым поясом")
    return dt.astimezone(UTC).strftime(ISO_FORMAT)


def from_iso(value: str) -> datetime:
    if not value.endswith("Z"):
        raise ValueError(f"Ожидается время в UTC с суффиксом Z: {value!r}")
    return datetime.fromisoformat(value)


@dataclass
class User:
    id: int
    email: str
    full_name: str
    role: str = ROLE_EMPLOYEE

    @property
    def role_title(self) -> str:
        return ROLE_TITLES.get(self.role, self.role)


@dataclass
class Category:
    id: int
    name: str
    color: str = "#4f81bd"


@dataclass
class Location:
    id: int
    name: str
    address: str | None = None
    capacity: int | None = None


@dataclass
class Event:
    id: int | None
    title: str
    category_id: int
    location_id: int
    organizer_id: int
    starts_at: datetime
    ends_at: datetime
    description: str = ""
    status: str = STATUS_ACTIVE
    category_name: str = ""
    category_color: str = ""
    location_name: str = ""
    organizer_name: str = ""
    extra: dict = field(default_factory=dict)

    @property
    def is_cancelled(self) -> bool:
        return self.status == STATUS_CANCELLED

    def overlaps(self, other: Event) -> bool:
        return self.starts_at < other.ends_at and self.ends_at > other.starts_at


@dataclass
class Subscription:
    id: int
    event_id: int
    user_id: int
    user_name: str = ""
    user_email: str = ""


@dataclass
class Reminder:
    id: int
    subscription_id: int
    remind_before_minutes: int
    remind_at: datetime
    status: str = "pending"
    attempts: int = 0
    user_email: str = ""
    user_name: str = ""
    event: Event | None = None
