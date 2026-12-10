import re

import pytest

from calendar_app.db import connect, write_tx
from calendar_app.repositories import CategoryRepository, LocationRepository, UserRepository


@pytest.fixture()
def world(app, config):
    conn = connect(config.database_path)
    with write_tx(conn):
        u, c, loc = UserRepository(conn), CategoryRepository(conn), LocationRepository(conn)
        ids = {
            "admin": u.add("admin@t.local", "Админ", "admin").id,
            "org": u.add("org@t.local", "Орлова", "organizer").id,
            "org2": u.add("org2@t.local", "Петров", "organizer").id,
            "emp": u.add("emp@t.local", "Иванов", "employee").id,
            "cat": c.add("Обучение").id,
            "cat2": c.add("Корпоратив").id,
            "room": loc.add("Переговорная 1").id,
            "room2": loc.add("Переговорная 2").id,
        }
    conn.close()
    return ids


def token(client):
    with client.session_transaction() as s:
        if "csrf" not in s:
            s["csrf"] = "test-token"
        return s["csrf"]


def login(client, user_id):
    t = token(client)
    return client.post("/login", data={"user_id": user_id, "csrf_token": t})


def post(client, url, data=None, **kw):
    d = dict(data or {})
    d["csrf_token"] = token(client)
    return client.post(url, data=d, **kw)


def event_data(w, **over):
    d = {"title": "Обучение по ТБ", "description": "Описание", "category_id": w["cat"],
         "location_id": w["room"], "starts_at": "2026-12-10T10:00", "ends_at": "2026-12-10T11:00"}
    d.update(over)
    return d


def text(resp):
    return resp.get_data(as_text=True)


def test_anonymous_is_redirected_to_login(client):
    for url in ("/calendar", "/events/new", "/my", "/export.csv", "/admin/users"):
        r = client.get(url)
        assert r.status_code == 302 and "/login" in r.headers["Location"]


def test_post_without_csrf_token_rejected(client, world):
    r = client.post("/login", data={"user_id": world["org"]})
    assert r.status_code == 400


def test_login_open_redirect_blocked(client, world):
    t = token(client)
    r = client.post("/login", data={"user_id": world["org"], "csrf_token": t,
                                    "next": "//evil.example"})
    assert r.headers["Location"].endswith("/calendar")


def test_create_event_shows_on_right_day(client, world):
    login(client, world["org"])
    r = post(client, "/events", event_data(world), follow_redirects=True)
    assert r.status_code == 200 and "Событие создано" in text(r)
    month = text(client.get("/calendar?month=2026-12"))
    cell = re.search(r'<td class="[^"]*">\s*<div class="d">10</div>(.*?)</td>', month, re.S)
    assert cell and "Обучение по ТБ" in cell.group(1) and "10:00" in cell.group(1)
    assert "Обучение по ТБ" in text(client.get("/calendar?view=list&date_from=2026-12-01"))


def test_form_errors_keep_input_and_show_messages(client, world):
    login(client, world["org"])
    r = post(client, "/events", event_data(world, title="", ends_at="2026-12-10T09:00"))
    body = text(r)
    assert r.status_code == 400
    assert "Укажите название" in body and "позже начала" in body
    assert 'value="2026-12-10T10:00"' in body


def test_overlap_message_names_conflicting_event(client, world):
    login(client, world["org"])
    post(client, "/events", event_data(world))
    r = post(client, "/events", event_data(world, title="Другое", starts_at="2026-12-10T10:30",
                                           ends_at="2026-12-10T11:30"))
    assert r.status_code == 409
    assert "Место занято" in text(r) and "Обучение по ТБ" in text(r)


def test_employee_has_no_create_ui_and_gets_403(client, world):
    login(client, world["emp"])
    assert "Создать событие" not in text(client.get("/calendar"))
    assert client.get("/events/new").status_code == 403
    assert post(client, "/events", event_data(world)).status_code == 403


def test_foreign_organizer_cannot_edit_or_cancel(client, world):
    login(client, world["org"])
    post(client, "/events", event_data(world))
    client.post("/logout", data={"csrf_token": token(client)})
    login(client, world["org2"])
    assert client.get("/events/1/edit").status_code == 403
    assert post(client, "/events/1/edit", event_data(world, title="Чужое")).status_code == 403
    assert post(client, "/events/1/cancel").status_code == 403
    assert "Редактировать" not in text(client.get("/events/1"))


def test_edit_and_cancel_flow(client, world):
    login(client, world["org"])
    post(client, "/events", event_data(world))
    r = post(client, "/events/1/edit", event_data(world, title="Новое название"),
             follow_redirects=True)
    assert "Новое название" in text(r)
    r = post(client, "/events/1/cancel", follow_redirects=True)
    assert "отменено" in text(r)
    lst = text(client.get("/calendar?view=list&date_from=2026-12-01"))
    assert "Новое название" not in lst
    assert "Новое название" in text(client.get("/calendar?view=list&date_from=2026-12-01&show_cancelled=1"))
    assert 'class="chip cancelled"' in text(client.get("/calendar?month=2026-12"))


def test_subscribe_flow_and_duplicate(client, world, config):
    login(client, world["org"])
    post(client, "/events", event_data(world))
    client.post("/logout", data={"csrf_token": token(client)})
    login(client, world["emp"])
    r = post(client, "/events/1/subscribe", {"remind_before_minutes": "30"}, follow_redirects=True)
    assert "Вы подписались" in text(r) and "Вы подписаны" in text(r)
    r = post(client, "/events/1/subscribe", {"remind_before_minutes": "30"}, follow_redirects=True)
    assert "Вы подписаны" in text(r)
    conn = connect(config.database_path)
    assert conn.execute("SELECT COUNT(*) FROM subscriptions").fetchone()[0] == 1
    conn.close()
    assert "Обучение по ТБ" in text(client.get("/my"))
    r = post(client, "/events/1/unsubscribe", follow_redirects=True)
    assert "Подписка отменена" in text(r)
    assert "ни на что не подписаны" in text(client.get("/my"))


def test_subscribers_list_only_for_responsible(client, world):
    login(client, world["org"])
    post(client, "/events", event_data(world))
    client.post("/logout", data={"csrf_token": token(client)})
    login(client, world["emp"])
    post(client, "/events/1/subscribe", {"remind_before_minutes": "60"})
    assert "emp@t.local" not in text(client.get("/events/1"))
    client.post("/logout", data={"csrf_token": token(client)})
    login(client, world["org"])
    assert "emp@t.local" in text(client.get("/events/1"))


def test_filters_category_and_dates(client, world):
    login(client, world["org"])
    post(client, "/events", event_data(world))
    post(client, "/events", event_data(world, title="Вечеринка", category_id=world["cat2"],
                                       starts_at="2026-12-20T18:00", ends_at="2026-12-20T20:00"))
    url = "/calendar?view=list&filtered=1"
    both = text(client.get(url))
    assert "Обучение по ТБ" in both and "Вечеринка" in both
    only = text(client.get(f"{url}&category={world['cat2']}"))
    assert "Вечеринка" in only and "Обучение по ТБ" not in only
    ranged = text(client.get(f"{url}&date_from=2026-12-15&date_to=2026-12-31"))
    assert "Вечеринка" in ranged and "Обучение по ТБ" not in ranged
    last_day = text(client.get(f"{url}&date_from=2026-12-10&date_to=2026-12-10"))
    assert "Обучение по ТБ" in last_day


def test_bad_filters_do_not_crash(client, world):
    login(client, world["org"])
    for q in ("date_from=abc", "category=zzz", "category=999", "date_from=2026-12-10&date_to=2026-12-01",
              "month=2026-13", "month=garbage", "view=unknown"):
        assert client.get(f"/calendar?view=list&{q}").status_code == 200
        assert client.get(f"/calendar?{q}").status_code == 200


def test_empty_states(client, world):
    login(client, world["emp"])
    assert "событий нет" in text(client.get("/calendar?month=2026-12"))
    assert "Событий по выбранным условиям нет" in text(client.get("/calendar?view=list"))


def test_404_and_error_pages(client, world):
    login(client, world["emp"])
    r = client.get("/events/9999")
    assert r.status_code == 404 and "Не найдено" in text(r)
    assert post(client, "/events/9999/subscribe").status_code == 404


def test_xss_in_title_is_escaped(client, world):
    login(client, world["org"])
    post(client, "/events", event_data(world, title="<script>alert(1)</script>"))
    assert "<script>alert(1)</script>" not in text(client.get("/events/1"))
    assert "&lt;script&gt;" in text(client.get("/events/1"))


def test_admin_assigns_role(client, world):
    login(client, world["admin"])
    r = post(client, f"/admin/users/{world['emp']}/role", {"role": "organizer"},
             follow_redirects=True)
    assert "Ответственный" in text(r)
    client.post("/logout", data={"csrf_token": token(client)})
    login(client, world["org"])
    assert client.get("/admin/users").status_code == 403
    assert post(client, f"/admin/users/{world['emp']}/role", {"role": "admin"}).status_code == 403


def test_exports_download(client, world):
    login(client, world["org"])
    post(client, "/events", event_data(world))
    csv_r = client.get("/export.csv")
    assert csv_r.mimetype == "text/csv" and "attachment" in csv_r.headers["Content-Disposition"]
    assert "Обучение по ТБ" in csv_r.get_data(as_text=True)
    ics_r = client.get("/export.ics")
    assert ics_r.mimetype == "text/calendar" and "BEGIN:VEVENT" in ics_r.get_data(as_text=True)
    only_other = client.get(f"/export.ics?category={world['cat2']}").get_data(as_text=True)
    assert "VEVENT" not in only_other


def test_event_spanning_midnight_shown_on_both_days(client, world):
    login(client, world["org"])
    post(client, "/events", event_data(world, title="Ночная смена", starts_at="2026-12-10T22:00",
                                       ends_at="2026-12-11T02:00"))
    month = text(client.get("/calendar?month=2026-12"))
    for day in ("10", "11"):
        cell = re.search(rf'<div class="d">{day}</div>(.*?)</td>', month, re.S)
        assert "Ночная смена" in cell.group(1)
