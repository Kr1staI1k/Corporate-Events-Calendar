from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import pytest

from calendar_app import create_app
from calendar_app.config import Config
from calendar_app.db import connect, init_schema, write_tx
from calendar_app.repositories import (
    CategoryRepository,
    LocationRepository,
    UserRepository,
)

TZ = ZoneInfo("Asia/Barnaul")  #UTC+7


@pytest.fixture()
def config(tmp_path):
    return Config(
        secret_key="test",
        database_path=str(tmp_path / "test.db"),
        timezone="Asia/Barnaul",
        smtp_host="localhost",
        smtp_port=1025,
        smtp_user="",
        smtp_password="",
        mail_from="calendar@test.local",
        reminder_default_minutes=60,
    )


@pytest.fixture()
def app(config):
    app = create_app(config)
    app.config["TESTING"] = True
    return app


@pytest.fixture()
def client(app):
    return app.test_client()


@pytest.fixture()
def conn():
    c = connect(":memory:")
    init_schema(c)
    yield c
    c.close()


@pytest.fixture()
def data(conn):
    """Тестовые данные"""
    with write_tx(conn):
        users = UserRepository(conn)
        cats = CategoryRepository(conn)
        locs = LocationRepository(conn)
        d = {
            "admin": users.add("admin@test.local", "Админ Админов", "admin"),
            "org": users.add("org@test.local", "Орлова Ольга", "organizer"),
            "org2": users.add("org2@test.local", "Петров Пётр", "organizer"),
            "emp": users.add("emp@test.local", "Иванов Иван", "employee"),
            "emp2": users.add("emp2@test.local", "Сидоров Сидор", "employee"),
            "training": cats.add("Обучение"),
            "party": cats.add("Корпоратив"),
            "room1": locs.add("Переговорная 1"),
            "room2": locs.add("Переговорная 2"),
        }
    return d


def form(data, **over):
    """Данные формы события."""
    base = {
        "title": "Обучение по ТБ",
        "description": "",
        "category_id": data["training"].id,
        "location_id": data["room1"].id,
        "starts_at": "2026-12-10 10:00",
        "ends_at": "2026-12-10 11:00",
    }
    base.update(over)
    return base


def utc(*args):
    return datetime(*args, tzinfo=UTC)


@pytest.fixture()
def world(app, config):
    conn = connect(config.database_path)
    with write_tx(conn):
        u, c, loc = UserRepository(conn), CategoryRepository(conn), LocationRepository(conn)
        ids = {
            "admin": u.add("admin@t.local", "Админ", "admin").id,
            "org": u.add("org@t.local", "Орлова", "organizer").id,
            "org2": u.add("org2@t.local", "Петров", "organizer").id,
            "emp": u.add("emp@t.local", "Иванов", "employee").id,
            "cat": c.add("Обучение").id,
            "cat2": c.add("Корпоратив").id,
            "room": loc.add("Переговорная 1").id,
            "room2": loc.add("Переговорная 2").id,
        }
    conn.close()
    return ids
