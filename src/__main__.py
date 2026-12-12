from __future__ import annotations

import argparse

from . import create_app
from .config import Config, load_dotenv
from .db import connect, init_schema
from .notifications import SmtpMailer
from .seed import seed_demo
from .services import ReminderService


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="calendar_app")
    parser.add_argument("command", nargs="?", default="run",
                        choices=["run", "init-db", "seed-demo", "send-reminders"])
    parser.add_argument("--port", type=int, default=5000)
    args = parser.parse_args(argv)

    load_dotenv()
    config = Config.from_env()

    if args.command == "run":
        create_app(config).run(host="127.0.0.1", port=args.port, debug=False)
        return 0

    from zoneinfo import ZoneInfo

    conn = connect(config.database_path)
    init_schema(conn)
    tz = ZoneInfo(config.timezone)
    try:
        if args.command == "init-db":
            print(f"БД инициализирована: {config.database_path}")
        elif args.command == "seed-demo":
            done = seed_demo(conn, tz)
            print("Тестовые данные добавлены" if done else "В БД уже есть данные, без изменений")
        elif args.command == "send-reminders":
            mailer = SmtpMailer(config.smtp_host, config.smtp_port, config.mail_from,
                                config.smtp_user, config.smtp_password)
            sent, failed = ReminderService(conn, mailer, tz).send_due()
            print(f"Напоминания: отправлено {sent}, ошибок {failed}")
            return 1 if failed else 0
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
