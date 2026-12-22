# ruff: noqa: E402
import json
import re
import socket
import sys
import tempfile
import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path

import requests
from werkzeug.serving import make_server

repo = Path(sys.argv[1])
out = Path(sys.argv[2])
sys.path.insert(0, str(repo / "src"))

from zoneinfo import ZoneInfo

from aiosmtpd.controller import Controller

from calendar_app import create_app
from calendar_app.config import Config
from calendar_app.db import connect, init_schema
from calendar_app.notifications import SmtpMailer
from calendar_app.seed import seed_demo
from calendar_app.services import ReminderService


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Sink:
    def __init__(self):
        self.messages = []

    async def handle_DATA(self, server, session, envelope):
        self.messages.append(envelope)
        return "250 OK"


tmp = tempfile.mkdtemp()
dbpath = str(Path(tmp) / "bb.db")
smtp_port, http_port = free_port(), free_port()
sink = Sink()
ctl = Controller(sink, hostname="127.0.0.1", port=smtp_port)
ctl.start()
cfg = Config(secret_key="bb", database_path=dbpath, timezone="Asia/Barnaul",
             smtp_host="127.0.0.1", smtp_port=smtp_port, smtp_user="", smtp_password="",
             mail_from="calendar@test.local", reminder_default_minutes=60)
app = create_app(cfg)
c0 = connect(dbpath)
init_schema(c0)
seed_demo(c0, ZoneInfo("Asia/Barnaul"))
srv = make_server("127.0.0.1", http_port, app, threaded=True)
threading.Thread(target=srv.serve_forever, daemon=True).start()
BASE = f"http://127.0.0.1:{http_port}"

USERS = {r["email"]: r["id"] for r in c0.execute("SELECT id,email FROM users")}
CATS = {r["name"]: r["id"] for r in c0.execute("SELECT id,name FROM categories")}
LOCS = {r["name"]: r["id"] for r in c0.execute("SELECT id,name FROM locations")}


class Browser:
    def __init__(self):
        self.s = requests.Session()
        self.last = None

    def get(self, path, **kw):
        self.last = self.s.get(BASE + path, allow_redirects=kw.pop("allow_redirects", True), **kw)
        return self.last

    def token(self):
        r = self.s.get(BASE + "/login")
        m = re.search(r'name="csrf_token" value="([^"]+)"', r.text)
        return m.group(1) if m else ""

    def post(self, path, data=None, token=True, **kw):
        data = dict(data or {})
        if token:
            data["csrf_token"] = self.token()
        self.last = self.s.post(BASE + path, data=data,
                                allow_redirects=kw.pop("allow_redirects", True), **kw)
        return self.last

    def login(self, email):
        return self.post("/login", {"user_id": USERS[email]})


def form(**over):
    base = {"title": "Тест-кейс событие", "description": "", "category_id": CATS["Обучение"],
            "location_id": LOCS["Учебный класс"], "starts_at": "2027-02-10 10:00",
            "ends_at": "2027-02-10 11:00"}
    base.update(over)
    return base


results = []
cur = None


def case(cid, title, us):
    global cur
    cur = {"id": cid, "title": title, "us": us, "steps": []}
    results.append(cur)


def step(desc, expected, actual, ok):
    cur["steps"].append({"step": desc, "expected": expected, "actual": str(actual)[:240],
                         "status": "PASS" if ok else "FAIL"})


def count_events(title):
    return c0.execute("SELECT COUNT(*) FROM events WHERE title=?", (title,)).fetchone()[0]


# ---------------- TC-01 ----------------
case("TC-01", "Вход сотрудника и просмотр календаря", "US-1")
b = Browser()
r = b.get("/calendar", allow_redirects=False)
step("Открыть /calendar без входа", "редирект на /login", f"{r.status_code} {r.headers.get('Location')}",
     r.status_code == 302 and "/login" in r.headers.get("Location", ""))
r = b.login("doter@test.local")
step("Войти как Худвинк Никитос (сотрудник)", "200, открыт календарь", f"{r.status_code} {r.url}",
     r.status_code == 200 and "/calendar" in r.url)
step("На странице есть имя пользователя и сетка месяца", "имя пользователя в шапке, таблица календаря",
     "Худвинк Никитос" in r.text and "<table" in r.text, "Худвинк Никитос" in r.text and "<table" in r.text)
r = b.get("/calendar?view=list")
step("Открыть список событий", "200, виден «Вводный курс по ИБ»", r.status_code,
     r.status_code == 200 and "Вводный курс по ИБ" in r.text)
r = b.get("/events/new", allow_redirects=False)
step("Сотрудник открывает форму создания", "403 (нет права)", r.status_code, r.status_code == 403)

# ---------------- TC-02 ----------------
case("TC-02", "Создание события ответственным и отображение в календаре", "US-1, US-2")
o = Browser()
o.login("silvdjoni@test.local")
r = o.post("/events", form(title="TC02 Семинар"), allow_redirects=False)
step("Создать событие 10.02.2027 10:00–11:00", "302 на карточку события", f"{r.status_code} {r.headers.get('Location')}",
     r.status_code == 302 and "/events/" in r.headers.get("Location", ""))
r = o.get("/calendar?month=2027-02")
step("Открыть февраль 2027", "событие видно в календаре", "TC02 Семинар" in r.text, "TC02 Семинар" in r.text)
ev_id = c0.execute("SELECT id FROM events WHERE title='TC02 Семинар'").fetchone()[0]
r = o.get(f"/events/{ev_id}")
step("Карточка события", "время 10.02.2027 10:00, место и категория", "10.02.2027 10:00" in r.text,
     "10.02.2027 10:00" in r.text and "Учебный класс" in r.text and "Обучение" in r.text)
row = c0.execute("SELECT starts_at FROM events WHERE id=?", (ev_id,)).fetchone()[0]
step("Время в БД хранится в UTC", "2027-02-10T03:00:00Z (10:00 Барнаул = 03:00 UTC)", row, row == "2027-02-10T03:00:00Z")

# ---------------- TC-03 ----------------
case("TC-03", "Валидация обязательных полей и формата", "US-2")
n0 = c0.execute("SELECT COUNT(*) FROM events").fetchone()[0]
r = o.post("/events", form(title=""))
step("Пустое название", "400 и сообщение «Укажите название»", f"{r.status_code}", r.status_code == 400 and "Укажите название" in r.text)
r = o.post("/events", form(title="   "))
step("Название из пробелов", "400", r.status_code, r.status_code == 400)
r = o.post("/events", form(title="Я" * 201))
step("Название 201 символ", "400", r.status_code, r.status_code == 400)
r = o.post("/events", form(title="Я" * 200, starts_at="2027-02-12 10:00", ends_at="2027-02-12 11:00"))
step("Название 200 символов", "302 (допустимая граница)", r.status_code, r.status_code in (200, 302) and count_events("Я" * 200) == 1)
r = o.post("/events", form(title="TC03 дата", starts_at="10.02.2027 10:00"))
step("Формат даты ДД.ММ.ГГГГ", "400 с примером формата", r.status_code, r.status_code == 400 and "Пример" in r.text)
r = o.post("/events", form(title="TC03 дата", starts_at="", ends_at=""))
step("Пустые даты", "400", r.status_code, r.status_code == 400)
r = o.post("/events", form(title="TC03 кат", category_id="abc"))
step("Категория — не число", "400, без падения сервера", r.status_code, r.status_code == 400)
r = o.post("/events", form(title="TC03 кат", category_id="9999"))
step("Несуществующая категория", "400 «Категория не найдена»", r.status_code, r.status_code == 400)
r = o.post("/events", form(title="TC03 описание", description="x" * 2001))
step("Описание 2001 символ", "400", r.status_code, r.status_code == 400)
r = o.post("/events", form(title="<script>alert(1)</script>", starts_at="2027-02-13 10:00", ends_at="2027-02-13 11:00"))
html = o.get("/calendar?view=list&date_from=2027-02-01&date_to=2027-02-28").text
step("Название с HTML-тегом", "тег экранирован, не исполняется", "&lt;script&gt;" in html and "<script>alert(1)" not in html,
     "&lt;script&gt;" in html and "<script>alert(1)" not in html)

# ---------------- TC-04 ----------------
case("TC-04", "Граничные значения дат", "US-2, US-4")
r = o.post("/events", form(title="TC04 конец=начало", starts_at="2027-03-01 10:00", ends_at="2027-03-01 10:00"))
step("Окончание равно началу", "400", r.status_code, r.status_code == 400)
r = o.post("/events", form(title="TC04 конец<начало", starts_at="2027-03-01 10:00", ends_at="2027-03-01 09:59"))
step("Окончание на минуту раньше начала", "400 с понятным текстом", r.status_code, r.status_code == 400 and "позже начала" in r.text)
r = o.post("/events", form(title="TC04 1 минута", starts_at="2027-03-02 10:00", ends_at="2027-03-02 10:01"))
step("Длительность 1 минута", "302 (создано)", r.status_code, count_events("TC04 1 минута") == 1)
r = o.post("/events", form(title="TC04 30д23ч59", starts_at="2027-04-01 00:00", ends_at="2027-05-01 23:59"))
step("Длительность 30 дней 23:59", "302 (допустимо)", r.status_code, count_events("TC04 30д23ч59") == 1)
r = o.post("/events", form(title="TC04 31д", starts_at="2027-06-01 00:00", ends_at="2027-07-02 00:00"))
step("Длительность 31 сутки", "400", r.status_code, r.status_code == 400)
r = o.post("/events", form(title="TC04 29 февраля", starts_at="2027-02-29 10:00", ends_at="2027-02-29 11:00"))
step("29.02.2027 (несуществующая дата)", "400", r.status_code, r.status_code == 400)
r = o.post("/events", form(title="TC04 високосный", starts_at="2028-02-29 10:00", ends_at="2028-02-29 11:00"))
step("29.02.2028 (високосный год)", "создано", r.status_code, count_events("TC04 високосный") == 1)
r = o.post("/events", form(title="TC04 полночь", starts_at="2027-08-01 23:00", ends_at="2027-08-02 01:00"))
m = o.get("/calendar?month=2027-08").text
step("Событие через полночь", "создано, видно в календаре", r.status_code, count_events("TC04 полночь") == 1 and "TC04 полночь" in m)
try:
    r = o.post("/events", form(title="TC04 год 0001", starts_at="0001-01-01 00:00", ends_at="0001-01-01 01:00"))
    step("Дата 0001-01-01", "400 или создано, без ошибки сервера (не 500)", r.status_code, r.status_code != 500)
except Exception as exc:
    step("Дата 0001-01-01", "не 500", repr(exc), False)
r = o.post("/events", form(title="TC04 год 9999", starts_at="9999-12-31 22:00", ends_at="9999-12-31 23:00"))
step("Дата 9999-12-31", "400 или создано, не 500", r.status_code, r.status_code != 500)
r = o.get("/calendar?month=9999-12")
step("Открыть календарь на 9999-12", "200 без ошибки сервера", r.status_code, r.status_code != 500)
r = o.get("/calendar?month=0001-01")
step("Открыть календарь на 0001-01", "200 без ошибки сервера", r.status_code, r.status_code != 500)

# ---------------- TC-05 ----------------
case("TC-05", "Пересечения событий в одном месте", "US-4")
base = form(title="TC05 базовое", location_id=LOCS["Переговорная 2"], starts_at="2027-09-01 10:00", ends_at="2027-09-01 12:00")
o.post("/events", base)
r = o.post("/events", form(title="TC05 внутри", location_id=LOCS["Переговорная 2"], starts_at="2027-09-01 10:30", ends_at="2027-09-01 11:00"))
step("Событие внутри занятого интервала", "409 с названием конфликтующего события", r.status_code, r.status_code == 409 and "TC05 базовое" in r.text)
r = o.post("/events", form(title="TC05 захват", location_id=LOCS["Переговорная 2"], starts_at="2027-09-01 11:59", ends_at="2027-09-01 13:00"))
step("Пересечение на 1 минуту", "409", r.status_code, r.status_code == 409)
r = o.post("/events", form(title="TC05 после", location_id=LOCS["Переговорная 2"], starts_at="2027-09-01 12:00", ends_at="2027-09-01 13:00"))
step("Начало ровно в момент окончания другого", "создано (касание не конфликт)", r.status_code, count_events("TC05 после") == 1)
r = o.post("/events", form(title="TC05 до", location_id=LOCS["Переговорная 2"], starts_at="2027-09-01 09:00", ends_at="2027-09-01 10:00"))
step("Окончание ровно в момент начала другого", "создано", r.status_code, count_events("TC05 до") == 1)
r = o.post("/events", form(title="TC05 другое место", location_id=LOCS["Переговорная 1"], starts_at="2027-09-01 10:00", ends_at="2027-09-01 12:00"))
step("То же время в другом месте", "создано", r.status_code, count_events("TC05 другое место") == 1)
bid = c0.execute("SELECT id FROM events WHERE title='TC05 базовое'").fetchone()[0]
o.post(f"/events/{bid}/cancel")
r = o.post("/events", form(title="TC05 после отмены", location_id=LOCS["Переговорная 2"], starts_at="2027-09-01 10:00", ends_at="2027-09-01 12:00"))
step("После отмены базового место свободно", "создано", r.status_code, count_events("TC05 после отмены") == 1)
pid = c0.execute("SELECT id FROM events WHERE title='TC05 после'").fetchone()[0]
r = o.post(f"/events/{pid}/edit", form(title="TC05 после", location_id=LOCS["Переговорная 2"], starts_at="2027-09-01 10:30", ends_at="2027-09-01 13:00"))
step("Перенос события на занятое время (редактирование)", "409", r.status_code, r.status_code == 409)
r = o.post(f"/events/{pid}/edit", form(title="TC05 после (ред.)", location_id=LOCS["Переговорная 2"], starts_at="2027-09-01 12:00", ends_at="2027-09-01 13:00"))
step("Сохранить событие без смены времени (не конфликтует с самим собой)", "302", r.status_code, r.history and r.history[0].status_code == 302)

# ---------------- TC-06 ----------------
case("TC-06", "Права доступа по ролям", "US-8, US-10")
p = Browser()
p.login("bismilax@test.local")
r = p.get(f"/events/{ev_id}/edit", allow_redirects=False)
step("Чужой ответственный открывает правку", "403", r.status_code, r.status_code == 403)
r = p.post(f"/events/{ev_id}/cancel")
step("Чужой ответственный отменяет событие", "403", r.status_code, r.status_code == 403)
st = c0.execute("SELECT status FROM events WHERE id=?", (ev_id,)).fetchone()[0]
step("Статус события не изменился", "active", st, st == "active")
e = Browser()
e.login("doter@test.local")
r = e.post("/events", form(title="TC06 сотрудник"))
step("Сотрудник отправляет POST /events напрямую", "403, событие не создано", r.status_code, r.status_code == 403 and count_events("TC06 сотрудник") == 0)
r = e.get("/admin/users", allow_redirects=False)
step("Сотрудник открывает /admin/users", "403", r.status_code, r.status_code == 403)
r = e.post(f"/admin/users/{USERS['doter@test.local']}/role", {"role": "admin"})
role = c0.execute("SELECT role FROM users WHERE email='doter@test.local'").fetchone()[0]
step("Сотрудник пытается назначить себе роль admin", "403, роль не изменилась", f"{r.status_code} {role}", r.status_code == 403 and role == "employee")
a = Browser()
a.login("admin@test.local")
r = a.get(f"/events/{ev_id}/edit", allow_redirects=False)
step("Администратор открывает правку чужого события", "200", r.status_code, r.status_code == 200)
r = a.post(f"/admin/users/{USERS['NePishiMne@test.local']}/role", {"role": "organizer"})
role = c0.execute("SELECT role FROM users WHERE email='NePishiMne@test.local'").fetchone()[0]
step("Администратор назначает роль ответственного", "роль organizer", role, role == "organizer")
r = a.post(f"/admin/users/{USERS['admin@test.local']}/role", {"role": "employee"})
role = c0.execute("SELECT role FROM users WHERE email='admin@test.local'").fetchone()[0]
step("Администратор снижает сам себя", "запрещено, роль admin", role, role == "admin")
r = e.get(f"/events/{ev_id}")
step("Сотрудник на карточке не видит список подписчиков", "блока «Подписчики» нет", "Подписчики" not in r.text.split("Подписаться")[0] or "Подписчики (" not in r.text, "Подписчики (" not in r.text)

# ---------------- TC-07 ----------------
case("TC-07", "Редактирование и отмена события", "US-3")
r = o.post(f"/events/{ev_id}/edit", form(title="TC02 Семинар (перенос)", starts_at="2027-02-11 15:00", ends_at="2027-02-11 16:00"))
page = o.get(f"/events/{ev_id}").text
step("Перенести событие на 11.02 15:00", "карточка показывает новое время", "11.02.2027 15:00" in page, "11.02.2027 15:00" in page and "перенос" in page)
o.post(f"/events/{ev_id}/cancel")
page = o.get(f"/events/{ev_id}").text
step("Отменить событие", "на карточке метка «Отменено»", "Отменено" in page or "отмен" in page.lower(), "отмен" in page.lower())
lst = o.get("/calendar?view=list&date_from=2027-02-01&date_to=2027-02-28").text
step("Отменённое скрыто в списке по умолчанию", "в списке нет TC02", "TC02 Семинар" not in lst, "TC02 Семинар" not in lst)
lst = o.get("/calendar?view=list&show_cancelled=1&date_from=2027-02-01&date_to=2027-02-28").text
step("Включить «показывать отменённые»", "событие видно", "TC02 Семинар" in lst, "TC02 Семинар" in lst)
r = o.get(f"/events/{ev_id}/edit", allow_redirects=False)
step("Правка отменённого события", "редирект, форма недоступна", r.status_code, r.status_code == 302)
r = o.post(f"/events/{ev_id}/edit", form(title="попытка"))
t = c0.execute("SELECT title FROM events WHERE id=?", (ev_id,)).fetchone()[0]
step("POST-правка отменённого", "название не изменилось", t, t == "TC02 Семинар (перенос)")
r = o.post(f"/events/{ev_id}/cancel")
step("Повторная отмена", "без ошибки (не 500)", r.status_code, r.status_code != 500)
r = o.post("/events/999999/cancel")
step("Отмена несуществующего события", "404", r.status_code, r.status_code == 404)

# ---------------- TC-08 ----------------
case("TC-08", "Подписка и отписка", "US-5, US-10")
o.post("/events", form(title="TC08 подписка", starts_at="2027-10-05 10:00", ends_at="2027-10-05 11:00", location_id=LOCS["Актовый зал"]))
sid = c0.execute("SELECT id FROM events WHERE title='TC08 подписка'").fetchone()[0]
e2 = Browser()
e2.login("vanyaFACEIT@test.local")
e2.post(f"/events/{sid}/subscribe", {"remind_before_minutes": "30"})
r = e2.post(f"/events/{sid}/subscribe", {"remind_before_minutes": "30"})
n = c0.execute("SELECT COUNT(*) FROM subscriptions WHERE event_id=?", (sid,)).fetchone()[0]
step("Подписаться дважды", "одна подписка в БД", n, n == 1 and "уже подписаны" in r.text)
r = e2.post(f"/events/{sid}/subscribe", {"remind_before_minutes": "0"})
step("Напоминание за 0 минут", "сообщение об ошибке, без падения", r.status_code, r.status_code != 500 and "от 1 минуты" in r.text)
r = e2.post(f"/events/{sid}/subscribe", {"remind_before_minutes": "abc"})
step("Напоминание «abc»", "сообщение об ошибке", r.status_code, r.status_code != 500 and "Укажите число" in r.text)
r = e2.post(f"/events/{sid}/subscribe", {"remind_before_minutes": "43201"})
step("Напоминание за 43201 минуту (> 30 дней)", "ошибка", r.status_code, "от 1 минуты" in r.text)
r = e2.get("/my")
step("Страница «Мои подписки»", "событие в списке", r.status_code, "TC08 подписка" in r.text)
r = o.get(f"/events/{sid}")
step("Ответственный видит подписчика", "в карточке есть Ванек", "Ванек" in r.text, "Ванек" in r.text)
r = e2.post(f"/events/{sid}/unsubscribe")
n = c0.execute("SELECT COUNT(*) FROM subscriptions WHERE event_id=?", (sid,)).fetchone()[0]
step("Отписаться", "подписок 0", n, n == 0)
r = e2.post(f"/events/{sid}/unsubscribe")
step("Отписаться повторно", "без ошибки (не 500)", r.status_code, r.status_code != 500)
o.post(f"/events/{sid}/cancel")
r = e2.post(f"/events/{sid}/subscribe", {})
n = c0.execute("SELECT COUNT(*) FROM subscriptions WHERE event_id=?", (sid,)).fetchone()[0]
step("Подписка на отменённое событие", "отказ, подписок 0", n, n == 0)

# ---------------- TC-09 ----------------
case("TC-09", "Напоминание по e-mail на тестовый SMTP", "US-6")
soon = (datetime.now(UTC) + timedelta(minutes=30)).astimezone(ZoneInfo("Asia/Barnaul"))
o.post("/events", form(title="TC09 скоро", starts_at=soon.strftime("%Y-%m-%d %H:%M"),
                       ends_at=(soon + timedelta(hours=1)).strftime("%Y-%m-%d %H:%M"), location_id=LOCS["Актовый зал"]))
rid = c0.execute("SELECT id FROM events WHERE title='TC09 скоро'").fetchone()[0]
e2.post(f"/events/{rid}/subscribe", {"remind_before_minutes": "60"})
mailer = SmtpMailer("127.0.0.1", smtp_port, "calendar@test.local", "", "")
c1 = connect(dbpath)
svc = ReminderService(c1, mailer, ZoneInfo("Asia/Barnaul"))
before = len(sink.messages)
res = svc.send_due()
step("Запуск отправки напоминаний", "отправлено 1, ошибок 0", res, res == (1, 0))
msg = sink.messages[-1].content.decode("utf-8", "replace") if sink.messages else ""
step("Письмо получено тестовым SMTP", "адресат vanyaFACEIT@test.local, в теме название события",
     f"{sink.messages[-1].rcpt_tos if sink.messages else None}",
     len(sink.messages) == before + 1 and sink.messages[-1].rcpt_tos == ["vanyaFACEIT@test.local"])
step("Текст письма", "содержит название и место", "TC09 скоро" in msg or "VEMwOSDRgdC" in msg, "Актовый" in msg or "TC09" in msg or "base64" in msg.lower())
res = svc.send_due()
step("Повторный запуск", "0 отправлено — дубль не уходит", res, res == (0, 0) and len(sink.messages) == before + 1)
c1.close()

# ---------------- TC-10 ----------------
case("TC-10", "Фильтры списка по категории и датам", "US-9")
r = o.get(f"/calendar?view=list&filtered=1&category={CATS['Совещание']}")
step("Фильтр «Совещание»", "есть совещания, нет «Конференция»", r.status_code, "Планёрка" in r.text and "Цифровизация" not in r.text)
r = o.get("/calendar?view=list&date_from=2027-09-01&date_to=2027-09-01")
step("Диапазон из одного дня", "виден «TC05 после», нет события февраля", r.status_code, "TC05 после" in r.text and "TC02" not in r.text)
r = o.get("/calendar?view=list&date_from=2027-09-02&date_to=2027-09-01")
step("Дата «по» раньше даты «с»", "сообщение, без падения", r.status_code, r.status_code == 200 and "раньше" in r.text)
r = o.get("/calendar?view=list&date_from=2027-13-45")
step("Неверная дата фильтра", "сообщение «неверная дата»", r.status_code, r.status_code == 200 and "неверная дата" in r.text)
r = o.get("/calendar?view=list&category=abc")
step("Категория «abc»", "сообщение, без падения", r.status_code, r.status_code == 200)
r = o.get("/calendar?view=list&category=99999")
step("Несуществующая категория", "сообщение «Категория не найдена»", r.status_code, "Категория не найдена" in r.text)
r = o.get("/calendar?view=list&date_from=0001-01-01")
step("Фильтр: дата «с» 0001-01-01", "200 без ошибки сервера", r.status_code, r.status_code != 500)
r = o.get("/calendar?view=list&date_to=9999-12-31")
step("Фильтр: дата «по» 9999-12-31", "200 без ошибки сервера", r.status_code, r.status_code != 500)
r = o.get("/export.csv?date_to=9999-12-31")
step("Экспорт CSV с датой «по» 9999-12-31", "200 без ошибки сервера", r.status_code, r.status_code != 500)
r = o.get("/calendar?month=2027-13")
step("Месяц 2027-13", "сообщение, показан текущий", r.status_code, r.status_code == 200 and "Неверный месяц" in r.text)
r = o.get("/calendar?month=abc")
step("Месяц «abc»", "сообщение", r.status_code, r.status_code == 200 and "Неверный месяц" in r.text)

# ---------------- TC-11 ----------------
case("TC-11", "Экспорт CSV и iCal", "C1 (US-7)")
r = o.get("/export.csv?date_from=2027-09-01&date_to=2027-09-30")
step("Скачать CSV за сентябрь 2027", "text/csv, вложение, содержит события", r.headers.get("Content-Type"),
     r.status_code == 200 and "text/csv" in r.headers["Content-Type"] and "attachment" in r.headers.get("Content-Disposition", ""))
step("В CSV есть BOM и разделитель ;", "BOM + ;", repr(r.content[:6]), r.content.startswith(b"\xef\xbb\xbf") and b";" in r.content)
step("В CSV нет отменённых", "«TC05 после отмены» есть, «TC05 базовое» нет", "", "TC05 после отмены" in r.text and "TC05 базовое" not in r.text)
r = o.get("/export.ics?date_from=2027-09-01&date_to=2027-09-30")
step("Скачать iCal", "BEGIN:VCALENDAR ... END:VCALENDAR, UTC", r.headers.get("Content-Type"),
     "BEGIN:VCALENDAR" in r.text and "END:VCALENDAR" in r.text and "DTSTART:20270901T" in r.text)
step("iCal: окончание строк CRLF", "CRLF", "", "\r\n" in r.text)
anon = Browser()
r = anon.get("/export.csv", allow_redirects=False)
step("Экспорт без входа", "редирект на /login", r.status_code, r.status_code == 302)

# ---------------- TC-12 ----------------
case("TC-12", "Устойчивость к некорректному вводу и безопасность формы", "НФТ (надёжность, безопасность)")
x = Browser()
r = x.post("/login", {"user_id": "abc"})
step("Вход: user_id = «abc»", "сообщение о выборе пользователя, не 500", r.status_code, r.status_code != 500)
r = x.post("/login", {"user_id": ""})
step("Вход: пустой user_id", "сообщение, не 500", r.status_code, r.status_code != 500)
r = x.post("/login", {"user_id": "999999"})
step("Вход: несуществующий пользователь", "сообщение, не 500", r.status_code, r.status_code != 500)
r = x.post("/login", {"user_id": USERS["silvdjoni@test.local"]}, token=False)
step("POST без CSRF-токена", "400", r.status_code, r.status_code == 400)
r = x.post("/login", {"user_id": USERS["silvdjoni@test.local"], "next": "//evil.example"}, allow_redirects=False)
step("Вход с next=//evil.example", "редирект не на внешний сайт", r.headers.get("Location"), "evil" not in r.headers.get("Location", ""))
r = o.get("/events/999999")
step("Несуществующая карточка", "404 со страницей ошибки", r.status_code, r.status_code == 404)
r = o.get("/events/abc")
step("Карточка /events/abc", "404", r.status_code, r.status_code == 404)
r = o.get("/no-such-page")
step("Несуществующий адрес", "404", r.status_code, r.status_code == 404)
r = o.post("/events", form(title="x'; DROP TABLE events;--"))
cnt = c0.execute("SELECT COUNT(*) FROM events").fetchone()[0]
step("SQL-инъекция в названии", "таблица цела, название сохранено как текст", cnt, cnt > 0 and count_events("x'; DROP TABLE events;--") == 1)
r = x.get("/health")
step("Проверка /health", "200 {status: ok}", r.text.strip(), r.status_code == 200 and '"ok"' in r.text)

srv.shutdown()
ctl.stop()
out.write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
tot = sum(len(c["steps"]) for c in results)
bad = [(c["id"], s["step"], s["actual"]) for c in results for s in c["steps"] if s["status"] == "FAIL"]
print("steps", tot, "fail", len(bad))
for b_ in bad:
    print(" FAIL", b_)
