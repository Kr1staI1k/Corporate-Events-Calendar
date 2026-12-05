
from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


def load_dotenv(path: str | os.PathLike[str] = ".env") -> None:
    
    env_file = Path(path)
    if not env_file.is_file():
        return
    for raw in env_file.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


@dataclass(frozen=True)
class Config:
    secret_key: str
    database_path: str
    timezone: str
    smtp_host: str
    smtp_port: int
    smtp_user: str
    smtp_password: str
    mail_from: str
    reminder_default_minutes: int

    @classmethod
    def from_env(cls) -> Config:
        return cls(
            secret_key=os.environ.get("APP_SECRET_KEY", "dev-only-change-me"),
            database_path=os.environ.get("APP_DATABASE_PATH", "instance/calendar.db"),
            timezone=os.environ.get("APP_TIMEZONE", "UTC"),
            smtp_host=os.environ.get("SMTP_HOST", "localhost"),
            smtp_port=int(os.environ.get("SMTP_PORT", "1025")),  # MailHog / тестовый SMTP
            smtp_user=os.environ.get("SMTP_USER", ""),
            smtp_password=os.environ.get("SMTP_PASSWORD", ""),
            mail_from=os.environ.get("MAIL_FROM", "calendar@test.local"),
            reminder_default_minutes=int(os.environ.get("REMINDER_DEFAULT_MINUTES", "60")),
        )
