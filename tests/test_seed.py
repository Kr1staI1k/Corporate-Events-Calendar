from datetime import datetime

import pytest

from calendar_app.db import connect, init_schema
from calendar_app.repositories import (
    CategoryRepository,
    EventRepository,
    LocationRepository,
    UserRepository,
)
from calendar_app.seed import DEMO_CATEGORIES, DEMO_LOCATIONS, DEMO_USERS, seed_demo
from conftest import TZ


@pytest.fixture()
def seed_conn(tmp_path):
    conn = connect(str(tmp_path / "seed.db"))
    init_schema(conn)
    yield conn
    conn.close()


def test_seed_demo_fills_users_categories_locations_and_events(seed_conn):
    today = datetime(2026, 12, 10, 8, 0, tzinfo=TZ)

    assert seed_demo(seed_conn, TZ, today=today) is True

    users = UserRepository(seed_conn).list()
    assert {(u.email, u.role) for u in users} == {(e, r) for e, _, r in DEMO_USERS}
    assert {c.name for c in CategoryRepository(seed_conn).list()} == {
        n for n, _ in DEMO_CATEGORIES
    }
    assert {loc.name for loc in LocationRepository(seed_conn).list()} == {
        n for n, _, _ in DEMO_LOCATIONS
    }

    events = EventRepository(seed_conn).list_range()
    assert len(events) == 6
    assert {e.organizer_id for e in events} == {u.id for u in users if u.role == "organizer"}
    assert sorted(e.starts_at.astimezone(TZ) for e in events) == [
        datetime(2026, 12, 11, 10, 0, tzinfo=TZ),
        datetime(2026, 12, 11, 14, 0, tzinfo=TZ),
        datetime(2026, 12, 13, 17, 0, tzinfo=TZ),
        datetime(2026, 12, 15, 10, 0, tzinfo=TZ),
        datetime(2026, 12, 16, 11, 0, tzinfo=TZ),
        datetime(2026, 12, 18, 15, 0, tzinfo=TZ),
    ]


def test_seed_demo_does_nothing_when_users_exist(seed_conn):
    assert seed_demo(seed_conn, TZ) is True
    before = (
        len(UserRepository(seed_conn).list()),
        len(EventRepository(seed_conn).list_range()),
    )

    assert seed_demo(seed_conn, TZ) is False
    assert (
        len(UserRepository(seed_conn).list()),
        len(EventRepository(seed_conn).list_range()),
    ) == before
