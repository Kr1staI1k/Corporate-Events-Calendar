import smtplib
import sqlite3
from datetime import timedelta
from unittest.mock import MagicMock, patch

import pytest

from calendar_app.db import write_tx
from calendar_app.domain.errors import PermissionDenied
from calendar_app.notifications import MailError, MemoryMailer, SmtpMailer
from calendar_app.repositories import (
    CategoryRepository,
    EventRepository,
    LocationRepository,
    ReminderRepository,
    SubscriptionRepository,
    UserRepository,
)
from calendar_app.services import EventService, ReminderService, SubscriptionService
from calendar_app.services.access import AccessPolicy
from conftest import TZ, form, utc


def add_event(conn, data, **over):
    return EventService(conn, TZ).create(data["org"], form(data, **over))


# ---------- события: пересечения и выборки ----------
def test_find_conflicts_same_place_only(conn, data):
    base = add_event(conn, data)
    repo = EventRepository(conn)
    s, e = base.starts_at, base.ends_at
    assert [x.id for x in repo.find_conflicts(data["room1"].id, s, e)] == [base.id]
    assert repo.find_conflicts(data["room2"].id, s, e) == []


def test_find_conflicts_touching_boundaries_are_free(conn, data):
    base = add_event(conn, data)
    repo = EventRepository(conn)
    assert repo.find_conflicts(data["room1"].id, base.ends_at, base.ends_at + timedelta(hours=1)) == []
    assert repo.find_conflicts(data["room1"].id, base.starts_at - timedelta(hours=1), base.starts_at) == []


def test_find_conflicts_skips_cancelled_and_excluded(conn, data):
    base = add_event(conn, data)
    repo = EventRepository(conn)
    assert repo.find_conflicts(data["room1"].id, base.starts_at, base.ends_at, exclude_id=base.id) == []
    EventService(conn, TZ).cancel(data["org"], base.id)
    assert repo.find_conflicts(data["room1"].id, base.starts_at, base.ends_at) == []


def test_list_range_is_half_open(conn, data):
    ev = add_event(conn, data)
    repo = EventRepository(conn)
    assert len(repo.list_range(ev.ends_at, ev.ends_at + timedelta(days=1))) == 0
    assert len(repo.list_range(ev.starts_at - timedelta(days=1), ev.starts_at)) == 0
    assert len(repo.list_range(ev.starts_at, ev.ends_at)) == 1


def test_list_range_filters_and_order(conn, data):
    a = add_event(conn, data, title="A", starts_at="2027-03-02 10:00", ends_at="2027-03-02 11:00")
    b = add_event(conn, data, title="B", starts_at="2027-03-01 10:00", ends_at="2027-03-01 11:00",
                  category_id=data["party"].id)
    repo = EventRepository(conn)
    assert [e.title for e in repo.list_range()] == ["B", "A"]
    assert [e.title for e in repo.list_range(category_id=data["party"].id)] == ["B"]
    EventService(conn, TZ).cancel(data["org"], a.id)
    assert [e.title for e in repo.list_range(include_cancelled=False)] == ["B"]
    assert b.id is not None


def test_get_returns_none_for_unknown(conn, data):
    assert EventRepository(conn).get(424242) is None


def test_subscribers_count_and_list_by_subscriber(conn, data):
    ev = add_event(conn, data)
    subs = SubscriptionRepository(conn)
    with write_tx(conn):
        subs.add(ev.id, data["emp"].id)
        subs.add(ev.id, data["emp2"].id)
    repo = EventRepository(conn)
    assert repo.count_subscribers(ev.id) == 2
    assert [e.id for e in repo.list_by_subscriber(data["emp"].id)] == [ev.id]
    assert repo.list_by_subscriber(data["org"].id) == []


# ---------- пользователи, категории, места ----------
def test_user_lookup_and_roles(conn, data):
    users = UserRepository(conn)
    assert users.get_by_email("org@test.local").full_name == "Орлова Ольга"
    assert users.get_by_email("nobody@test.local") is None
    assert {u.full_name for u in users.list_organizers()} == {"Орлова Ольга", "Петров Пётр", "Админ Админов"}
    with write_tx(conn):
        users.set_role(data["emp"].id, "organizer")
    assert users.get(data["emp"].id).role == "organizer"


def test_unique_and_check_constraints(conn, data):
    with pytest.raises(sqlite3.IntegrityError):
        UserRepository(conn).add("org@test.local", "Дубль")
    with pytest.raises(sqlite3.IntegrityError):
        UserRepository(conn).add("x@test.local", "Икс", "root")
    with pytest.raises(sqlite3.IntegrityError):
        CategoryRepository(conn).add("Обучение")
    with pytest.raises(sqlite3.IntegrityError):
        LocationRepository(conn).add("Зал", capacity=0)


def test_foreign_keys_are_enforced(conn, data):
    ev = add_event(conn, data)
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("DELETE FROM categories WHERE id = ?", (ev.category_id,))


def test_ends_after_starts_check_in_schema(conn, data):
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute(
            "INSERT INTO events(title, category_id, location_id, organizer_id, starts_at, ends_at)"
            " VALUES ('x', ?, ?, ?, '2027-01-01T10:00:00Z', '2027-01-01T10:00:00Z')",
            (data["training"].id, data["room1"].id, data["org"].id),
        )


# ---------- подписки и напоминания ----------
def test_subscription_add_is_idempotent_and_remove_reports(conn, data):
    ev = add_event(conn, data)
    repo = SubscriptionRepository(conn)
    with write_tx(conn):
        first, created1 = repo.add(ev.id, data["emp"].id)
        second, created2 = repo.add(ev.id, data["emp"].id)
    assert created1 and not created2 and first.id == second.id
    with write_tx(conn):
        assert repo.remove(ev.id, data["emp"].id) is True
        assert repo.remove(ev.id, data["emp"].id) is False


def test_reminder_add_is_idempotent(conn, data):
    ev = add_event(conn, data)
    with write_tx(conn):
        sub, _ = SubscriptionRepository(conn).add(ev.id, data["emp"].id)
        repo = ReminderRepository(conn)
        assert repo.add(sub.id, 30, ev.starts_at - timedelta(minutes=30)) is True
        assert repo.add(sub.id, 30, ev.starts_at - timedelta(minutes=30)) is False
        assert repo.add(sub.id, 60, ev.starts_at - timedelta(minutes=60)) is True
    assert [r.remind_before_minutes for r in repo.list_by_subscription(sub.id)] == [30, 60]


def _subscribe(conn, data, ev, minutes=60, user="emp"):
    return SubscriptionService(conn).subscribe(data[user], ev.id, minutes)


def test_due_selects_only_ready_pending_active_future(conn, data):
    ev = add_event(conn, data)
    _subscribe(conn, data, ev, 60)
    repo = ReminderRepository(conn)
    assert repo.due(utc(2026, 12, 10, 1, 59)) == []
    assert len(repo.due(utc(2026, 12, 10, 2, 0))) == 1
    assert repo.due(utc(2026, 12, 10, 3, 0)) == []
    EventService(conn, TZ).cancel(data["org"], ev.id)
    assert repo.due(utc(2026, 12, 10, 2, 30)) == []


def test_mark_failed_counts_attempts_then_fails(conn, data):
    ev = add_event(conn, data)
    _subscribe(conn, data, ev)
    repo = ReminderRepository(conn)
    rid = repo.due(utc(2026, 12, 10, 2, 30))[0].id
    for expected_status in ("pending", "pending", "failed"):
        with write_tx(conn):
            repo.mark_failed(rid, "boom", max_attempts=3)
        row = conn.execute("SELECT status, attempts, last_error FROM reminders").fetchone()
        assert row["status"] == expected_status and row["last_error"] == "boom"
    assert row["attempts"] == 3
    assert repo.due(utc(2026, 12, 10, 2, 30)) == []


def test_reschedule_moves_unsent_and_keeps_sent(conn, data):
    ev = add_event(conn, data)
    _subscribe(conn, data, ev, 60, "emp")
    _subscribe(conn, data, ev, 30, "emp2")
    repo = ReminderRepository(conn)
    first = repo.due(utc(2026, 12, 10, 2, 45))[0]
    with write_tx(conn):
        repo.mark_sent(first.id, utc(2026, 12, 10, 2, 45))
        repo.reschedule_for_event(ev.id, utc(2026, 12, 11, 3, 0))
    rows = {r["remind_before_minutes"]: r["remind_at"]
            for r in conn.execute("SELECT remind_before_minutes, remind_at FROM reminders")}
    assert rows[60] == "2026-12-10T02:00:00Z"
    assert rows[30] == "2026-12-11T02:30:00Z"


# ---------- транзакции ----------
def test_write_tx_rolls_back_on_error(conn, data):
    with pytest.raises(RuntimeError), write_tx(conn):
        UserRepository(conn).add("temp@test.local", "Временный")
        raise RuntimeError("сбой")
    assert UserRepository(conn).get_by_email("temp@test.local") is None


# ---------- моки: почта ----------
@patch("calendar_app.notifications.smtplib.SMTP")
def test_smtp_mailer_sends_without_tls_for_local_server(smtp_cls):
    smtp = smtp_cls.return_value.__enter__.return_value
    SmtpMailer("localhost", 1025, "from@test.local").send("to@test.local", "Тема", "Текст")
    smtp_cls.assert_called_once_with("localhost", 1025, timeout=10.0)
    smtp.starttls.assert_not_called()
    sent = smtp.send_message.call_args.args[0]
    assert sent["To"] == "to@test.local" and sent["Subject"] == "Тема"


@patch("calendar_app.notifications.smtplib.SMTP")
def test_smtp_mailer_uses_starttls_and_login_when_user_set(smtp_cls):
    smtp = smtp_cls.return_value.__enter__.return_value
    SmtpMailer("smtp.example", 587, "f@t.local", "user", "secret").send("a@t.local", "s", "b")
    smtp.starttls.assert_called_once()
    smtp.login.assert_called_once_with("user", "secret")


@pytest.mark.parametrize("error", [OSError("нет сети"), smtplib.SMTPAuthenticationError(535, b"bad"),
                                   TimeoutError("таймаут")])
@patch("calendar_app.notifications.smtplib.SMTP")
def test_smtp_errors_become_mail_error(smtp_cls, error):
    smtp_cls.return_value.__enter__.return_value.send_message.side_effect = error
    with pytest.raises(MailError):
        SmtpMailer("localhost", 1025, "f@t.local").send("a@t.local", "s", "b")


def test_reminder_service_continues_after_one_failure(conn, data):
    ev = add_event(conn, data)
    _subscribe(conn, data, ev, 60, "emp")
    _subscribe(conn, data, ev, 60, "emp2")
    mailer = MagicMock()
    mailer.send.side_effect = [MailError("первое не ушло"), None]
    sent, failed = ReminderService(conn, mailer, TZ).send_due(utc(2026, 12, 10, 2, 30))
    assert (sent, failed) == (1, 1) and mailer.send.call_count == 2


def test_reminder_service_does_not_resend(conn, data):
    ev = add_event(conn, data)
    _subscribe(conn, data, ev)
    mailer = MemoryMailer()
    svc = ReminderService(conn, mailer, TZ)
    assert svc.send_due(utc(2026, 12, 10, 2, 30)) == (1, 0)
    assert svc.send_due(utc(2026, 12, 10, 2, 31)) == (0, 0)
    assert len(mailer.sent) == 1


# ---------- моки: права ----------
def test_service_respects_policy_decision(conn, data):
    policy = MagicMock(spec=AccessPolicy)
    policy.can_create_event.return_value = False
    with pytest.raises(PermissionDenied):
        EventService(conn, TZ, policy).create(data["org"], form(data))
    policy.can_create_event.assert_called_once_with(data["org"])
    assert EventRepository(conn).list_range() == []


def test_list_range_finds_long_event_that_started_before_window(conn, data):
    long_event = add_event(conn, data, title="Длинное", starts_at="2027-01-01 00:00",
                           ends_at="2027-01-31 23:59")
    repo = EventRepository(conn)
    window_start = long_event.ends_at - timedelta(minutes=5)
    assert [e.id for e in repo.list_range(window_start, window_start + timedelta(days=1))] == [
        long_event.id
    ]
    assert repo.list_range(long_event.ends_at, long_event.ends_at + timedelta(days=1)) == []


def test_get_many_returns_requested_events_in_chunks(conn, data):
    ids = [add_event(conn, data, title=f"E{i}", starts_at=f"2027-03-{i + 1:02d} 10:00",
                     ends_at=f"2027-03-{i + 1:02d} 11:00").id for i in range(3)]
    repo = EventRepository(conn)
    assert set(repo.get_many(ids + [999999])) == set(ids)
    assert repo.get_many([]) == {}
    many = repo.get_many(ids * 400)
    assert set(many) == set(ids)


def test_defensive_checks_of_data_helpers(conn, data):
    from calendar_app.db import inserted_id, required
    from calendar_app.domain.models import Event, from_iso

    with pytest.raises(LookupError):
        required(None)
    assert required(5) == 5
    cursor = conn.execute("SELECT 1")
    cursor.fetchall()
    with pytest.raises(RuntimeError):
        inserted_id(MagicMock(lastrowid=None))
    with pytest.raises(ValueError):
        from_iso("2027-03-01T03:00:00+07:00")
    ev = Event(id=None, title="x", category_id=1, location_id=1, organizer_id=1,
               starts_at=utc(2027, 1, 1), ends_at=utc(2027, 1, 2))
    with pytest.raises(ValueError):
        EventRepository(conn).update(ev)
