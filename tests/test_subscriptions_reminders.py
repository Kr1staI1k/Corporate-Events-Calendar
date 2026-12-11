from datetime import timedelta

import pytest

from calendar_app.domain.errors import NotFound, PermissionDenied, ValidationError
from calendar_app.notifications import MemoryMailer
from calendar_app.services import EventService, ReminderService, SubscriptionService, UserService
from conftest import TZ, form, utc


@pytest.fixture()
def event(conn, data):
    return EventService(conn, TZ).create(data["org"], form(data))


@pytest.fixture()
def subs(conn):
    return SubscriptionService(conn, default_minutes=60)


def test_subscribe_creates_subscription_and_reminder(conn, subs, data, event):
    sub, created = subs.subscribe(data["emp"], event.id)
    assert created and subs.is_subscribed(data["emp"], event.id)
    rows = conn.execute("SELECT remind_at FROM reminders").fetchall()
    assert [r["remind_at"] for r in rows] == ["2026-12-10T02:00:00Z"]


def test_repeat_subscribe_makes_no_duplicates(conn, subs, data, event):
    subs.subscribe(data["emp"], event.id)
    _, created = subs.subscribe(data["emp"], event.id)
    assert not created
    assert conn.execute("SELECT COUNT(*) FROM subscriptions").fetchone()[0] == 1
    assert conn.execute("SELECT COUNT(*) FROM reminders").fetchone()[0] == 1


def test_unsubscribe_removes_reminders(conn, subs, data, event):
    subs.subscribe(data["emp"], event.id)
    assert subs.unsubscribe(data["emp"], event.id)
    assert conn.execute("SELECT COUNT(*) FROM reminders").fetchone()[0] == 0
    assert not subs.unsubscribe(data["emp"], event.id)


@pytest.mark.parametrize("bad", ["0", "-5", "abc", "999999"])
def test_bad_reminder_minutes(subs, data, event, bad):
    with pytest.raises(ValidationError):
        subs.subscribe(data["emp"], event.id, bad)


def test_cannot_subscribe_to_cancelled_or_missing(conn, subs, data, event):
    EventService(conn, TZ).cancel(data["org"], event.id)
    with pytest.raises(ValidationError):
        subs.subscribe(data["emp"], event.id)
    with pytest.raises(NotFound):
        subs.subscribe(data["emp"], 999)


def test_subscribers_visible_only_to_responsible(subs, data, event):
    subs.subscribe(data["emp"], event.id)
    subs.subscribe(data["emp2"], event.id)
    assert len(subs.subscribers(data["org"], event.id)) == 2
    assert len(subs.subscribers(data["admin"], event.id)) == 2
    for stranger in (data["emp"], data["org2"]):
        with pytest.raises(PermissionDenied):
            subs.subscribers(stranger, event.id)


def test_my_events(subs, data, event):
    subs.subscribe(data["emp"], event.id)
    assert [e.id for e in subs.my_events(data["emp"])] == [event.id]
    assert subs.my_events(data["emp2"]) == []


# ---- напоминания ----
def test_reminder_not_sent_before_time(conn, subs, data, event):
    subs.subscribe(data["emp"], event.id)
    mailer = MemoryMailer()
    ReminderService(conn, mailer, TZ).send_due(utc(2026, 12, 10, 1, 59))
    assert mailer.sent == []


def test_reminder_sent_once_even_on_rerun(conn, subs, data, event):
    subs.subscribe(data["emp"], event.id)
    mailer = MemoryMailer()
    svc = ReminderService(conn, mailer, TZ)
    now = utc(2026, 12, 10, 2, 0)
    assert svc.send_due(now) == (1, 0)
    assert svc.send_due(now + timedelta(minutes=5)) == (0, 0)
    assert len(mailer.sent) == 1
    to, subject, body = mailer.sent[0]
    assert to == "emp@test.local"
    assert "Обучение по ТБ" in subject and "10.12.2026 10:00" in subject
    assert "Переговорная 1" in body


def test_no_reminder_for_cancelled_or_started_event(conn, subs, data, event):
    subs.subscribe(data["emp"], event.id)
    mailer = MemoryMailer()
    svc = ReminderService(conn, mailer, TZ)
    assert svc.send_due(utc(2026, 12, 10, 3, 30)) == (0, 0)
    EventService(conn, TZ).cancel(data["org"], event.id)
    assert svc.send_due(utc(2026, 12, 10, 2, 30)) == (0, 0)
    assert mailer.sent == []


def test_smtp_failure_is_retried_then_marked_failed(conn, subs, data, event):
    subs.subscribe(data["emp"], event.id)
    bad = MemoryMailer(fail=True)
    svc = ReminderService(conn, bad, TZ, max_attempts=2)
    now = utc(2026, 12, 10, 2, 0)
    assert svc.send_due(now) == (0, 1)
    assert conn.execute("SELECT status FROM reminders").fetchone()[0] == "pending"
    assert svc.send_due(now) == (0, 1)
    row = conn.execute("SELECT status, attempts, last_error FROM reminders").fetchone()
    assert (row[0], row[1]) == ("failed", 2) and "SMTP" in row[2]
    assert svc.send_due(now) == (0, 0)


def test_failure_of_one_does_not_stop_others(conn, subs, data, event):
    subs.subscribe(data["emp"], event.id)
    subs.subscribe(data["emp2"], event.id)

    class Flaky(MemoryMailer):
        def send(self, to, subject, body):
            if to == "emp@test.local":
                self.fail = True
            else:
                self.fail = False
            super().send(to, subject, body)

    mailer = Flaky()
    assert ReminderService(conn, mailer, TZ).send_due(utc(2026, 12, 10, 2, 0)) == (1, 1)
    assert [m[0] for m in mailer.sent] == ["emp2@test.local"]


def test_reschedule_after_event_moved(conn, subs, data, event):
    subs.subscribe(data["emp"], event.id)
    EventService(conn, TZ).update(data["org"], event.id,
                                  form(data, starts_at="2026-12-10 14:00", ends_at="2026-12-10 15:00"))
    assert conn.execute("SELECT remind_at FROM reminders").fetchone()[0] == "2026-12-10T06:00:00Z"


# ---- роли ----
def test_only_admin_assigns_roles(conn, data):
    users = UserService(conn)
    assert users.assign_role(data["admin"], data["emp"].id, "organizer").role == "organizer"
    with pytest.raises(PermissionDenied):
        users.assign_role(data["org"], data["emp"].id, "admin")
    with pytest.raises(ValidationError):
        users.assign_role(data["admin"], data["emp"].id, "boss")
    with pytest.raises(ValidationError):
        users.assign_role(data["admin"], data["admin"].id, "employee")
    with pytest.raises(NotFound):
        users.assign_role(data["admin"], 999, "employee")


def test_new_organizer_can_create(conn, data):
    UserService(conn).assign_role(data["admin"], data["emp"].id, "organizer")
    emp = UserService(conn).get(data["emp"].id)
    assert EventService(conn, TZ).create(emp, form(data)).organizer_id == emp.id
