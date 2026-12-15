from __future__ import annotations

import calendar as pycalendar
from datetime import UTC, date, datetime, timedelta

from flask import (
    Blueprint,
    Response,
    abort,
    flash,
    jsonify,
    redirect,
    render_template,
    request,
    session,
    url_for,
)

from .. import __version__
from ..domain.errors import ConflictError, NotFound, PermissionDenied, ValidationError
from ..domain.models import ROLE_TITLES, ROLES
from ..export import to_csv, to_ical
from ..repositories import CategoryRepository, LocationRepository, UserRepository
from ..services import AccessPolicy
from ..services.validation import RANGE_MESSAGE, year_in_range
from . import helpers as h

bp = Blueprint("main", __name__, template_folder="templates")
policy = AccessPolicy()


# ---------- служебное ----------
@bp.get("/health")
def health():
    return jsonify(status="ok", version=__version__)


@bp.before_app_request
def _csrf_guard():
    h.check_csrf()


@bp.app_context_processor
def _inject():
    return {
        "me": h.current_user(),
        "csrf_token": h.csrf_token,
        "tz_name": h.config().timezone,
        "role_titles": ROLE_TITLES,
        "policy": policy,
        "version": __version__,
    }


@bp.app_template_filter("dt")
def _fmt_dt(value: datetime) -> str:
    return value.astimezone(h.tz()).strftime("%d.%m.%Y %H:%M")


@bp.app_template_filter("hm")
def _fmt_hm(value: datetime) -> str:
    return value.astimezone(h.tz()).strftime("%H:%M")


def _local_midnight(d: date) -> datetime:
    return datetime(d.year, d.month, d.day, tzinfo=h.tz())


def _parse_date(text: str, errors: list[str], label: str) -> date | None:
    text = (text or "").strip()
    if not text:
        return None
    try:
        parsed = date.fromisoformat(text)
    except ValueError:
        errors.append(f"{label}: неверная дата «{text}», ожидается ГГГГ-ММ-ДД")
        return None
    if not year_in_range(parsed.year):
        errors.append(f"{label}: {RANGE_MESSAGE}")
        return None
    return parsed


def _category_filter(errors: list[str]) -> int | None:
    raw = request.args.get("category", "").strip()
    if not raw:
        return None
    if not raw.isdecimal() or CategoryRepository(h.conn()).get(int(raw)) is None:
        errors.append("Категория не найдена, фильтр сброшен")
        return None
    return int(raw)


def _filtered_events(include_cancelled: bool):
    errors: list[str] = []
    category = _category_filter(errors)
    d_from = _parse_date(request.args.get("date_from", ""), errors, "Дата «с»")
    d_to = _parse_date(request.args.get("date_to", ""), errors, "Дата «по»")
    if d_from and d_to and d_to < d_from:
        errors.append("Дата «по» раньше даты «с»: фильтр по датам сброшен")
        d_from = d_to = None
    start = _local_midnight(d_from) if d_from else None
    end = _local_midnight(d_to + timedelta(days=1)) if d_to else None
    events = h.services().events.list_range(start, end, category, include_cancelled)
    return events, errors, category, d_from, d_to


# ---------- вход ----------
@bp.get("/login")
def login():
    return render_template("login.html", users=h.services().users.list(),
                           next=request.args.get("next", ""))


@bp.post("/login")
def login_post():
    raw_id = request.form.get("user_id", "").strip()
    user = h.services().users.get(int(raw_id)) if raw_id.isdecimal() else None
    if user is None:
        flash("Выберите пользователя из списка", "error")
        return redirect(url_for("main.login"))
    session.clear()
    session["user_id"] = user.id
    nxt = request.form.get("next", "")
    safe = nxt.startswith("/") and not nxt.startswith("//")
    return redirect(nxt if safe else url_for("main.calendar"))


@bp.post("/logout")
def logout():
    session.clear()
    return redirect(url_for("main.login"))


# ---------- календарь ----------
@bp.get("/")
def index():
    return redirect(url_for("main.calendar"))


@bp.get("/calendar")
@h.login_required
def calendar():
    view = request.args.get("view", "month")
    categories = CategoryRepository(h.conn()).list()
    if view == "list":
        return _list_view(categories)
    return _month_view(categories)


def _month_view(categories):
    errors: list[str] = []
    today = datetime.now(UTC).astimezone(h.tz()).date()
    raw = request.args.get("month", "")
    try:
        year, month = (int(x) for x in raw.split("-")) if raw else (today.year, today.month)
        first = date(year, month, 1)
        if not year_in_range(year):
            raise ValueError(year)
    except ValueError:
        errors.append("Неверный месяц, показан текущий")
        first = today.replace(day=1)
    category = _category_filter(errors)
    weeks = pycalendar.Calendar(firstweekday=0).monthdatescalendar(first.year, first.month)
    grid_start, grid_end = weeks[0][0], weeks[-1][-1] + timedelta(days=1)
    events = h.services().events.list_range(
        _local_midnight(grid_start), _local_midnight(grid_end), category, include_cancelled=True
    )
    tz = h.tz()
    by_day: dict[date, list] = {}
    for e in events:
        d = e.starts_at.astimezone(tz).date()
        last = (e.ends_at.astimezone(tz) - timedelta(seconds=1)).date()
        while d <= last:
            by_day.setdefault(d, []).append(e)
            d += timedelta(days=1)
    prev_m = (first - timedelta(days=1)).replace(day=1)
    next_m = (first + timedelta(days=32)).replace(day=1)
    for msg in errors:
        flash(msg, "error")
    return render_template(
        "calendar_month.html", weeks=weeks, by_day=by_day, first=first, today=today,
        prev_month=prev_m.strftime("%Y-%m"), next_month=next_m.strftime("%Y-%m"),
        categories=categories, category=category, count=len(events),
        month_name=MONTHS[first.month - 1],
    )


def _list_view(categories):
    show_cancelled = request.args.get("show_cancelled") == "1"
    events, errors, category, d_from, d_to = _filtered_events(include_cancelled=show_cancelled)
    if not request.args.get("date_from") and not request.args.get("date_to") \
            and "filtered" not in request.args:
        now = datetime.now(UTC)
        events = [e for e in events if e.ends_at > now]
    for msg in errors:
        flash(msg, "error")
    return render_template(
        "calendar_list.html", events=events, categories=categories, category=category,
        date_from=d_from.isoformat() if d_from else "", date_to=d_to.isoformat() if d_to else "",
        show_cancelled=show_cancelled,
    )


MONTHS = ["Январь", "Февраль", "Март", "Апрель", "Май", "Июнь", "Июль", "Август", "Сентябрь",
          "Октябрь", "Ноябрь", "Декабрь"]


# ---------- события ----------
def _form_context(values: dict, errors: dict | None = None, event=None, conflicts=None):
    c = h.conn()
    return dict(
        values=values, errors=errors or {}, event=event, conflicts=conflicts or [],
        categories=CategoryRepository(c).list(), locations=LocationRepository(c).list(),
        organizers=UserRepository(c).list_organizers(),
    )


@bp.get("/events/new")
@h.login_required
def event_new():
    user = h.current_user()
    if not policy.can_create_event(user):
        abort(403)
    return render_template("event_form.html", **_form_context({}))


@bp.post("/events")
@h.login_required
def event_create():
    values = request.form.to_dict()
    try:
        event = h.services().events.create(h.current_user(), values)
    except ValidationError as exc:
        return render_template("event_form.html", **_form_context(values, exc.errors)), 400
    except ConflictError as exc:
        return render_template("event_form.html",
                               **_form_context(values, conflicts=exc.conflicts)), 409
    except PermissionDenied:
        abort(403)
    flash("Событие создано", "success")
    return redirect(url_for("main.event_detail", event_id=event.id))


def _get_event(event_id: int):
    try:
        return h.services().events.get(event_id)
    except NotFound:
        abort(404)


@bp.get("/events/<int:event_id>")
@h.login_required
def event_detail(event_id: int):
    event = _get_event(event_id)
    user = h.current_user()
    subs = h.services().subs
    can_edit = policy.can_edit(user, event)
    return render_template(
        "event_detail.html", event=event, can_edit=can_edit,
        subscribed=subs.is_subscribed(user, event_id),
        subscribers=subs.subscribers(user, event_id) if can_edit else None,
        default_minutes=h.config().reminder_default_minutes,
    )


@bp.get("/events/<int:event_id>/edit")
@h.login_required
def event_edit(event_id: int):
    event = _get_event(event_id)
    if not policy.can_edit(h.current_user(), event):
        abort(403)
    if event.is_cancelled:
        flash("Отменённое событие редактировать нельзя", "error")
        return redirect(url_for("main.event_detail", event_id=event_id))
    values = {
        "title": event.title, "description": event.description,
        "category_id": event.category_id, "location_id": event.location_id,
        "organizer_id": event.organizer_id,
        "starts_at": event.starts_at.astimezone(h.tz()).strftime("%Y-%m-%dT%H:%M"),
        "ends_at": event.ends_at.astimezone(h.tz()).strftime("%Y-%m-%dT%H:%M"),
    }
    return render_template("event_form.html", **_form_context(values, event=event))


@bp.post("/events/<int:event_id>/edit")
@h.login_required
def event_update(event_id: int):
    event = _get_event(event_id)
    values = request.form.to_dict()
    try:
        h.services().events.update(h.current_user(), event_id, values)
    except ValidationError as exc:
        return render_template("event_form.html",
                               **_form_context(values, exc.errors, event=event)), 400
    except ConflictError as exc:
        return render_template("event_form.html",
                               **_form_context(values, event=event, conflicts=exc.conflicts)), 409
    except PermissionDenied:
        abort(403)
    flash("Изменения сохранены. Подписчики увидят актуальные данные в календаре", "success")
    return redirect(url_for("main.event_detail", event_id=event_id))


@bp.post("/events/<int:event_id>/cancel")
@h.login_required
def event_cancel(event_id: int):
    _get_event(event_id)
    try:
        h.services().events.cancel(h.current_user(), event_id)
    except PermissionDenied:
        abort(403)
    flash("Событие отменено", "success")
    return redirect(url_for("main.event_detail", event_id=event_id))


@bp.post("/events/<int:event_id>/subscribe")
@h.login_required
def event_subscribe(event_id: int):
    _get_event(event_id)
    try:
        _, created = h.services().subs.subscribe(
            h.current_user(), event_id, request.form.get("remind_before_minutes"))
    except (ValidationError) as exc:
        for msg in exc.errors.values():
            flash(msg, "error")
        return redirect(url_for("main.event_detail", event_id=event_id))
    flash("Вы подписались на событие" if created else "Вы уже подписаны на это событие",
          "success" if created else "info")
    return redirect(url_for("main.event_detail", event_id=event_id))


@bp.post("/events/<int:event_id>/unsubscribe")
@h.login_required
def event_unsubscribe(event_id: int):
    _get_event(event_id)
    h.services().subs.unsubscribe(h.current_user(), event_id)
    flash("Подписка отменена", "success")
    return redirect(url_for("main.event_detail", event_id=event_id))


@bp.get("/my")
@h.login_required
def my_events():
    events = h.services().subs.my_events(h.current_user())
    return render_template("my_events.html", events=events)


# ---------- экспорт ----------
@bp.get("/export.csv")
@h.login_required
def export_csv():
    events = _filtered_events(include_cancelled=False)[0]
    text = to_csv(events, h.tz())
    return Response(text, mimetype="text/csv; charset=utf-8",
                    headers={"Content-Disposition": "attachment; filename=events.csv"})


@bp.get("/export.ics")
@h.login_required
def export_ics():
    events = _filtered_events(include_cancelled=False)[0]
    return Response(to_ical(events), mimetype="text/calendar; charset=utf-8",
                    headers={"Content-Disposition": "attachment; filename=events.ics"})


# ---------- администрирование ----------
@bp.get("/admin/users")
@h.login_required
def admin_users():
    if not policy.can_assign_roles(h.current_user()):
        abort(403)
    return render_template("admin_users.html", users=h.services().users.list(), roles=ROLES)


@bp.post("/admin/users/<int:user_id>/role")
@h.login_required
def admin_set_role(user_id: int):
    try:
        user = h.services().users.assign_role(
            h.current_user(), user_id, request.form.get("role", ""))
    except PermissionDenied:
        abort(403)
    except ValidationError as exc:
        for msg in exc.errors.values():
            flash(msg, "error")
    except NotFound:
        abort(404)
    else:
        flash(f"Роль пользователя {user.full_name}: {user.role_title}", "success")
    return redirect(url_for("main.admin_users"))


# ---------- ошибки ----------
def _error_page(code: int, title: str, text: str):
    return render_template("error.html", code=code, title=title, text=text), code


@bp.app_errorhandler(403)
def _403(_e):
    return _error_page(403, "Доступ запрещён", "У вас нет прав на это действие.")


@bp.app_errorhandler(404)
def _404(_e):
    return _error_page(404, "Не найдено", "Такой страницы или события нет.")


@bp.app_errorhandler(400)
def _400(e):
    return _error_page(400, "Некорректный запрос", getattr(e, "description", "") or "")


@bp.app_errorhandler(500)
def _500(_e):
    return _error_page(500, "Ошибка сервера", "Что-то пошло не так. Попробуйте ещё раз позже.")
