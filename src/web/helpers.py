from __future__ import annotations

import secrets
from functools import wraps
from types import SimpleNamespace
from zoneinfo import ZoneInfo

from flask import abort, current_app, flash, g, redirect, request, session, url_for

from ..db import connect
from ..services import EventService, ReminderService, SubscriptionService, UserService


def config():
    return current_app.extensions["calendar_config"]


def tz() -> ZoneInfo:
    return ZoneInfo(config().timezone)


def conn():
    if "conn" not in g:
        g.conn = connect(config().database_path)
    return g.conn


def close_conn(_exc=None):
    c = g.pop("conn", None)
    if c is not None:
        c.close()


def services() -> SimpleNamespace:
    if "services" not in g:
        c = conn()
        g.services = SimpleNamespace(
            events=EventService(c, tz()),
            subs=SubscriptionService(c, config().reminder_default_minutes),
            users=UserService(c),
        )
    return g.services


def reminder_service(mailer) -> ReminderService:
    return ReminderService(conn(), mailer, tz())


def current_user():
    if "user" not in g:
        uid = session.get("user_id")
        g.user = services().users.get(uid) if uid else None
    return g.user


def login_required(view):
    @wraps(view)
    def wrapper(*args, **kwargs):
        if current_user() is None:
            flash("Войдите в систему, чтобы продолжить", "info")
            return redirect(url_for("main.login", next=request.full_path.rstrip("?")))
        return view(*args, **kwargs)

    return wrapper


def csrf_token() -> str:
    if "csrf" not in session:
        session["csrf"] = secrets.token_urlsafe(24)
    return session["csrf"]


def check_csrf():
    if request.method == "POST":
        sent = request.form.get("csrf_token", "")
        if not sent or not secrets.compare_digest(sent, session.get("csrf", "")):
            abort(400, "Неверный или устаревший токен формы. Обновите страницу.")
