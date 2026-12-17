import cProfile
import pstats
import statistics
import sys
import tempfile
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from zoneinfo import ZoneInfo

from calendar_app import create_app
from calendar_app.config import Config
from calendar_app.db import connect, init_schema
from calendar_app.domain.models import to_iso
from calendar_app.notifications import MemoryMailer
from calendar_app.services import ReminderService

N_MONTH = int(sys.argv[1]) if len(sys.argv) > 1 else 1000
N_HISTORY = int(sys.argv[2]) if len(sys.argv) > 2 else 10000
TZ = ZoneInfo("Asia/Barnaul")
MONTH_START = datetime(2027, 6, 1, tzinfo=TZ)


def seed(conn):
    conn.execute("INSERT INTO users(email, full_name, role) VALUES ('o@t.l', 'Орг', 'organizer')")
    for i in range(3):
        conn.execute("INSERT INTO users(email, full_name) VALUES (?, ?)", (f"e{i}@t.l", f"Сотр {i}"))
    conn.execute("INSERT INTO categories(name) VALUES ('Обучение'), ('Корпоратив')")
    conn.executemany("INSERT INTO locations(name) VALUES (?)", [(f"Зал {i}",) for i in range(20)])
    rows = []
    for i in range(N_MONTH):
        start = MONTH_START + timedelta(days=i % 28, hours=8 + (i // 28) % 10)
        rows.append((f"Событие {i}", 1 + i % 2, 1 + i % 20, 1, to_iso(start),
                     to_iso(start + timedelta(minutes=45))))
    for i in range(N_HISTORY):
        base = datetime(2025, 1, 1, tzinfo=TZ) if i % 2 else datetime(2028, 1, 1, tzinfo=TZ)
        start = base + timedelta(days=i % 700, hours=8 + i % 10)
        rows.append((f"История {i}", 1 + i % 2, 1 + i % 20, 1, to_iso(start),
                     to_iso(start + timedelta(hours=1))))
    conn.executemany(
        "INSERT INTO events(title, category_id, location_id, organizer_id, starts_at, ends_at)"
        " VALUES (?, ?, ?, ?, ?, ?)", rows)
    conn.commit()


def median_ms(fn, repeat=7):
    times = []
    for _ in range(repeat):
        t = time.perf_counter()
        fn()
        times.append((time.perf_counter() - t) * 1000)
    return statistics.median(times)


def main():
    tmp = tempfile.mkdtemp()
    db = str(Path(tmp) / "bench.db")
    cfg = Config("k", db, "Asia/Barnaul", "localhost", 1025, "", "", "c@t.l", 60)
    app = create_app(cfg)
    conn = connect(db)
    init_schema(conn)
    seed(conn)
    print(f"Событий в июне 2027: {N_MONTH}; в остальные периоды: {N_HISTORY}")

    client = app.test_client()
    with client.session_transaction() as s:
        s["user_id"] = 2
    r = client.get("/calendar?month=2027-06")
    assert r.status_code == 200 and f"Событие {N_MONTH - 1}".encode() in r.data, "страница не открылась"
    print(f"Страница месяца (HTTP, тестовый клиент): {median_ms(lambda: client.get('/calendar?month=2027-06')):.0f} мс")
    print(f"Список (30 дней) : {median_ms(lambda: client.get('/calendar?view=list&date_from=2027-06-01&date_to=2027-06-30')):.0f} мс")
    print(f"Экспорт CSV      : {median_ms(lambda: client.get('/export.csv?date_from=2027-06-01&date_to=2027-06-30')):.0f} мс")

    from calendar_app.repositories import EventRepository
    repo = EventRepository(conn)
    lo, hi = MONTH_START - timedelta(days=7), MONTH_START + timedelta(days=37)
    print(f"Запрос list_range (месяц)  : {median_ms(lambda: repo.list_range(lo, hi)):.1f} мс")
    plan = conn.execute(
        "EXPLAIN QUERY PLAN SELECT * FROM events e WHERE e.ends_at > ? AND e.starts_at > ?"
        " AND e.starts_at < ? ORDER BY e.starts_at, e.id",
        (to_iso(lo), to_iso(lo - timedelta(days=31)), to_iso(hi))).fetchall()
    print("План list_range:", " | ".join(r["detail"] for r in plan))

    conn.execute("INSERT INTO subscriptions(event_id, user_id) SELECT id, 2 FROM events"
                 " WHERE title LIKE 'Событие %'")
    conn.execute("INSERT INTO reminders(subscription_id, remind_before_minutes, remind_at)"
                 " SELECT id, 60, '2020-01-01T00:00:00Z' FROM subscriptions")
    conn.commit()
    now = datetime(2027, 5, 31, tzinfo=UTC)
    from calendar_app.repositories import ReminderRepository
    rrepo = ReminderRepository(conn)
    print(f"Выборка напоминаний due() ({len(rrepo.due(now))} шт.): {median_ms(lambda: rrepo.due(now), 3):.0f} мс")
    mailer = MemoryMailer()
    t = time.perf_counter()
    ReminderService(conn, mailer, TZ).send_due(now)
    print(f"Отправка {len(mailer.sent)} напоминаний (память): {(time.perf_counter() - t) * 1000:.0f} мс")

    if "--profile" in sys.argv:
        prof = cProfile.Profile()
        prof.enable()
        client.get("/calendar?month=2027-06")
        prof.disable()
        pstats.Stats(prof).sort_stats("cumulative").print_stats(14)


if __name__ == "__main__":
    main()
