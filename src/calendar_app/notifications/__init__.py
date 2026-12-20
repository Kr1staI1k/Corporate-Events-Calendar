from __future__ import annotations

import smtplib
from email.message import EmailMessage
from typing import Protocol


class MailError(Exception):
    """Не удалось отправить письмо."""


class Mailer(Protocol):
    def send(self, to: str, subject: str, body: str) -> None: ...


class SmtpMailer:

    def __init__(self, host: str, port: int, sender: str, user: str = "", password: str = "",
                 timeout: float = 10.0):
        self.host, self.port, self.sender = host, port, sender
        self.user, self.password, self.timeout = user, password, timeout

    def send(self, to: str, subject: str, body: str) -> None:
        msg = EmailMessage()
        msg["From"] = self.sender
        msg["To"] = to
        msg["Subject"] = subject
        msg.set_content(body)
        try:
            with smtplib.SMTP(self.host, self.port, timeout=self.timeout) as smtp:
                if self.user:
                    smtp.starttls()
                    smtp.login(self.user, self.password)
                smtp.send_message(msg)
        except (OSError, smtplib.SMTPException) as exc:
            raise MailError(f"{type(exc).__name__}: {exc}") from exc


class MemoryMailer:

    def __init__(self, fail: bool = False):
        self.sent: list[tuple[str, str, str]] = []
        self.fail = fail

    def send(self, to: str, subject: str, body: str) -> None:
        if self.fail:
            raise MailError("SMTP недоступен (имитация)")
        self.sent.append((to, subject, body))
