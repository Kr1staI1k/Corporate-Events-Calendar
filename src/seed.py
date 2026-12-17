"""Тестовые данные для тестового контура (без production-данных)."""
from __future__ import annotations

import sqlite3
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

from .db import write_tx
from .domain.models import Event
from .repositories import (
    CategoryRepository,
    EventRepository,
    LocationRepository,
    UserRepository,
)

DEMO_USERS = [
    ("admin@test.local", "Админов Алексей", "admin"),
    ("silvdjoni@test.local", "Сильверхенд Джонни", "organizer"),
    ("bismilax@test.local", "Бисмиляхов Алексей", "organizer"),
    ("NePishiMne@test.local", "Сократ", "employee"),
    ("doter@test.local", "Худвинк Никитос", "employee"),
    ("vanyaFACEIT@test.local", "Ванек", "employee"),
]
DEMO_CATEGORIES = [
    ("Обучение", "#2f80ed"),
    ("Корпоратив", "#eb5757"),
    ("Совещание", "#27ae60"),
    ("Конференция", "#9b51e0"),
]
DEMO_LOCATIONS = [
    ("Переговорная 1", "2 этаж", 8),
    ("Переговорная 2", "2 этаж", 12),
    ("Актовый зал", "1 этаж", 100),
    ("Учебный класс", "3 этаж", 20),
]


def seed_demo(conn: sqlite3.Connection, tz: ZoneInfo, today: datetime | None = None) -> bool:
    """Заполнить пустую БД. Возвращает False, если данные уже есть."""
    users = UserRepository(conn)
    if users.list():
        return False
    today = (today or datetime.now(UTC)).astimezone(tz)
    base = today.replace(hour=0, minute=0, second=0, microsecond=0)
    with write_tx(conn):
        for email, name, role in DEMO_USERS:
            users.add(email, name, role)
        cats = {n: CategoryRepository(conn).add(n, c) for n, c in DEMO_CATEGORIES}
        locs = {n: LocationRepository(conn).add(n, a, c) for n, a, c in DEMO_LOCATIONS}
        orlova = users.get_by_email("orlova@test.local")
        petrov = users.get_by_email("petrov@test.local")
        # (название, категория, место, ответственный, +дней от сегодня, час начала, часов)
        plan = [  # noqa: E501
            ("Вводный курс по ИБ", "Обучение", "Учебный класс", orlova, 1, 10, 2),
            ("Планёрка отдела разработки", "Совещание", "Переговорная 1", petrov, 1, 14, 1),
            ("Корпоративный тимбилдинг", "Корпоратив", "Актовый зал", orlova, 3, 17, 3),
            ("Конференция «Цифровизация 2026»", "Конференция", "Актовый зал", petrov, 5, 10, 6),
            ("Обучение: работа с Git", "Обучение", "Учебный класс", petrov, 6, 11, 2),
            ("Ретроспектива квартала", "Совещание", "Переговорная 2", orlova, 8, 15, 1),
        ]
        for title, cat, loc, org, days, hour, dur in plan:
            start = base + timedelta(days=days, hours=hour)
            EventRepository(conn).add(Event(
                id=None, title=title, category_id=cats[cat].id, location_id=locs[loc].id,
                organizer_id=org.id, starts_at=start, ends_at=start + timedelta(hours=dur),
                description="Тестовое событие",
            ))
    return True
