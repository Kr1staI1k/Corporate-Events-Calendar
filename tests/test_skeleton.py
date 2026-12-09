import sqlite3

import pytest

from calendar_app.config import Config, load_dotenv
from calendar_app.db import connect, init_schema


def test_root_redirects_to_login_when_anonymous(client):
    resp = client.get("/", follow_redirects=True)
    assert resp.status_code == 200
    assert "Вход в тестовый контур" in resp.get_data(as_text=True)


def test_health(client):
    assert client.get("/health").get_json()["status"] == "ok"


def test_config_reads_environment(monkeypatch):
    monkeypatch.setenv("SMTP_PORT", "2525")
    monkeypatch.setenv("SMTP_PASSWORD", "from-env")
    cfg = Config.from_env()
    assert cfg.smtp_port == 2525
    assert cfg.smtp_password == "from-env"


def test_dotenv_does_not_override_environment(tmp_path, monkeypatch):
    env = tmp_path / ".env"
    env.write_text("MAIL_FROM=file@test.local\nSMTP_HOST=fromfile\n", encoding="utf-8")
    monkeypatch.setenv("MAIL_FROM", "env@test.local")
    monkeypatch.delenv("SMTP_HOST", raising=False)
    load_dotenv(env)
    cfg = Config.from_env()
    assert cfg.mail_from == "env@test.local"
    assert cfg.smtp_host == "fromfile"


@pytest.fixture()
def conn():
    c = connect(":memory:")
    init_schema(c)
    yield c
    c.close()


def test_schema_has_all_tables(conn):
    names = {r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {"users", "categories", "locations", "events", "subscriptions", "reminders"} <= names


def _seed(conn):
    conn.execute(
        "INSERT INTO users(email, full_name, role) VALUES ('o@test.local', 'Орг', 'organizer')"
    )
    conn.execute("INSERT INTO categories(name) VALUES ('Обучение')")
    conn.execute("INSERT INTO locations(name) VALUES ('Переговорная 1')")


def _event(conn, starts, ends):
    return conn.execute(
        "INSERT INTO events(title, category_id, location_id, organizer_id, starts_at, ends_at) "
        "VALUES ('Т', 1, 1, 1, ?, ?)",
        (starts, ends),
    )


def test_event_end_must_be_after_start(conn):
    _seed(conn)
    _event(conn, "2026-12-10T08:00:00Z", "2026-12-10T09:00:00Z")
    with pytest.raises(sqlite3.IntegrityError):
        _event(conn, "2026-12-10T10:00:00Z", "2026-12-10T09:00:00Z")


def test_duplicate_subscription_rejected(conn):
    _seed(conn)
    _event(conn, "2026-12-10T08:00:00Z", "2026-12-10T09:00:00Z")
    conn.execute("INSERT INTO subscriptions(event_id, user_id) VALUES (1, 1)")
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO subscriptions(event_id, user_id) VALUES (1, 1)")


def test_foreign_keys_enforced(conn):
    with pytest.raises(sqlite3.IntegrityError):
        _event(conn, "2026-12-10T08:00:00Z", "2026-12-10T09:00:00Z")


def test_schema_version_and_idempotent_init(conn):
    init_schema(conn)
    assert conn.execute("PRAGMA user_version").fetchone()[0] == 1
