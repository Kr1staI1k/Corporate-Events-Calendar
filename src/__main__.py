"""Точка входа: python -m calendar_app [run|init-db]. Команда send-reminders добавится в день 11."""
from __future__ import annotations

import argparse

from . import create_app
from .config import Config, load_dotenv
from .db import connect, init_schema


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="calendar_app")
    parser.add_argument("command", nargs="?", default="run", choices=["run", "init-db"])
    parser.add_argument("--port", type=int, default=5000)
    args = parser.parse_args(argv)

    load_dotenv()
    config = Config.from_env()

    if args.command == "init-db":
        conn = connect(config.database_path)
        init_schema(conn)
        conn.close()
        print(f"БД инициализирована: {config.database_path}")
        return 0

    create_app(config).run(host="127.0.0.1", port=args.port, debug=False)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
