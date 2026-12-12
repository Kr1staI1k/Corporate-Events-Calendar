import socket

import pytest

from conftest import TZ, form, utc

aiosmtpd = pytest.importorskip("aiosmtpd")
from aiosmtpd.controller import Controller

from calendar_app.notifications import MailError, SmtpMailer
from calendar_app.services import EventService, ReminderService, SubscriptionService


class Sink:
    def __init__(self):
        self.messages = []

    async def handle_DATA(self, server, session, envelope):
        self.messages.append(envelope)
        return "250 OK"


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture()
def smtp():
    sink, port = Sink(), free_port()
    ctl = Controller(sink, hostname="127.0.0.1", port=port)
    ctl.start()
    yield sink, port
    ctl.stop()


def test_smtp_mailer_delivers_utf8(smtp):
    sink, port = smtp
    SmtpMailer("127.0.0.1", port, "calendar@test.local").send("a@test.local", "Тема", "Привет, мир")
    assert sink.messages[0].rcpt_tos == ["a@test.local"]
    assert "Привет, мир" in sink.messages[0].content.decode("utf-8")


def test_smtp_unavailable_raises_mail_error():
    with pytest.raises(MailError):
        SmtpMailer("127.0.0.1", free_port(), "calendar@test.local", timeout=2).send("a@b.c", "s", "b")


def test_full_chain_subscribe_to_real_email(conn, data, smtp):
    sink, port = smtp
    ev = EventService(conn, TZ).create(data["org"], form(data))
    SubscriptionService(conn).subscribe(data["emp"], ev.id, 60)
    mailer = SmtpMailer("127.0.0.1", port, "calendar@test.local")
    svc = ReminderService(conn, mailer, TZ)
    assert svc.send_due(utc(2026, 12, 10, 2, 0)) == (1, 0)
    assert svc.send_due(utc(2026, 12, 10, 2, 1)) == (0, 0)
    assert len(sink.messages) == 1
