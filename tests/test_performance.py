import time
from datetime import datetime, timedelta

import pytest

from calendar_app.db import connect
from calendar_app.domain.models import to_iso
from conftest import TZ

N_MONTH = 1000
N_HISTORY = 5000
MONTH = datetime(2027, 6, 1, tzinfo=TZ)


@pytest.fixture()
def loaded(app, config):
    conn = connect(config.database_path)
    conn.execute("INSERT INTO users(email, full_name, role) VALUES ('o@t.l', 'Орг', 'organizer')")
    conn.execute("INSERT INTO users(email, full_name) VALUES ('e@t.l', 'Сотрудник')")
    conn.execute("INSERT INTO categories(name) VALUES ('Обучение'), ('Корпоратив')")
    conn.executemany("INSERT INTO locations(name) VALUES (?)", [(f"Зал {i}",) for i in range(20)])
    rows = []
    for i in range(N_MONTH):
        start = MONTH + timedelta(days=i % 28, hours=8 + (i // 28) % 10)
        rows.append((f"Событие {i}", 1 + i % 2, 1 + i % 20, 1, to_iso(start),
                     to_iso(start + timedelta(minutes=45))))
    for i in range(N_HISTORY):
        start = datetime(2025, 1, 1, tzinfo=TZ) + timedelta(days=i % 400, hours=8 + i % 10)
        rows.append((f"История {i}", 1 + i % 2, 1 + i % 20, 1, to_iso(start),
                     to_iso(start + timedelta(hours=1))))
    conn.executemany(
        "INSERT INTO events(title, category_id, location_id, organizer_id, starts_at, ends_at)"
        " VALUES (?, ?, ?, ?, ?, ?)", rows)
    conn.commit()
    conn.close()
    client = app.test_client()
    with client.session_transaction() as s:
        s["user_id"] = 2
    return client


def elapsed(fn) -> float:
    t = time.perf_counter()
    fn()
    return time.perf_counter() - t


def test_month_page_with_1000_events_opens_within_one_second(loaded):
    r = loaded.get("/calendar?month=2027-06")
    assert r.status_code == 200 and "Событие 999" in r.get_data(as_text=True)
    assert min(elapsed(lambda: loaded.get("/calendar?month=2027-06")) for _ in range(3)) < 1.0


def test_list_and_export_with_1000_events_are_fast(loaded):
    url = "date_from=2027-06-01&date_to=2027-06-30"
    for path in (f"/calendar?view=list&{url}", f"/export.csv?{url}", f"/export.ics?{url}"):
        assert loaded.get(path).status_code == 200
        assert min(elapsed(lambda p=path: loaded.get(p)) for _ in range(3)) < 1.0


def test_month_query_uses_date_index(config, loaded):
    conn = connect(config.database_path)
    plan = " ".join(r["detail"] for r in conn.execute(
        "EXPLAIN QUERY PLAN SELECT * FROM events e WHERE e.ends_at > ? AND e.starts_at > ?"
        " AND e.starts_at < ?", ("2027-06-01T00:00:00Z", "2027-05-01T00:00:00Z",
                                 "2027-07-01T00:00:00Z")))
    conn.close()
    assert "idx_events_starts_at" in plan and "SCAN" not in plan
