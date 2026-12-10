from __future__ import annotations

from flask import Flask

from .config import Config, load_dotenv
from .db import connect, init_schema

__version__ = "0.1.0"


def create_app(config: Config | None = None) -> Flask:
    if config is None:
        load_dotenv()
        config = Config.from_env()

    app = Flask(__name__)
    app.config["SECRET_KEY"] = config.secret_key
    app.extensions["calendar_config"] = config

    conn = connect(config.database_path)
    init_schema(conn)
    conn.close()

    from .web.helpers import close_conn
    from .web.routes import bp

    app.register_blueprint(bp)
    app.teardown_appcontext(close_conn)
    return app
