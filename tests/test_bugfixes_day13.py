import pytest

from calendar_app.domain.errors import ValidationError
from calendar_app.services.validation import MAX_YEAR, MIN_YEAR, clean_event_data
from conftest import TZ, form
from test_web import event_data, login, post, text, world

@pytest.mark.parametrize("bad", ["abc", "²", "1.5", "-1", " ", "1; DROP TABLE users"])
def test_bug01_login_with_non_numeric_user_id_is_not_500(client, world, bad):
    r = post(client, "/login", {"user_id": bad})
    assert r.status_code == 302
    assert "/login" in r.headers["Location"]


def test_bug01_login_empty_user_id(client, world):
    assert post(client, "/login", {"user_id": ""}).status_code == 302


@pytest.mark.parametrize("starts", ["0001-01-01 00:00", "1999-12-31 23:00", "9999-12-31 22:00",
                                    "2101-01-01 10:00"])
def test_bug02_dates_outside_allowed_years_rejected(data, starts):
    raw = form(data, starts_at=starts, ends_at=starts[:11] + "23:30")
    with pytest.raises(ValidationError) as exc:
        clean_event_data(raw, TZ)
    assert "starts_at" in exc.value.errors


def test_bug02_year_boundaries_are_inclusive(data):
    first = clean_event_data(form(data, starts_at=f"{MIN_YEAR}-01-01 10:00",
                                  ends_at=f"{MIN_YEAR}-01-01 11:00"), TZ)
    last = clean_event_data(form(data, starts_at=f"{MAX_YEAR}-12-31 10:00",
                                 ends_at=f"{MAX_YEAR}-12-31 11:00"), TZ)
    assert first["starts_at"].year == MIN_YEAR
    assert last["starts_at"].year == MAX_YEAR


def test_bug02_web_form_year_0001_gives_400(client, world):
    login(client, world["org"])
    r = post(client, "/events", event_data(world, starts_at="0001-01-01T00:00",
                                           ends_at="0001-01-01T01:00"))
    assert r.status_code == 400
    assert "Допустимы даты" in text(r)


@pytest.mark.parametrize("month", ["9999-12", "0001-01", "1999-12", "2101-01"])
def test_bug03_month_outside_range_shows_message(client, world, month):
    login(client, world["emp"])
    r = client.get(f"/calendar?month={month}")
    assert r.status_code == 200
    assert "Неверный месяц" in text(r)


@pytest.mark.parametrize("url", [
    "/calendar?view=list&date_from=0001-01-01",
    "/calendar?view=list&date_to=9999-12-31",
    "/export.csv?date_to=9999-12-31",
    "/export.ics?date_from=0001-01-01",
])
def test_bug04_filter_dates_outside_range_do_not_crash(client, world, url):
    login(client, world["emp"])
    assert client.get(url).status_code == 200


def test_bug05_category_filter_with_unicode_digit(client, world):
    login(client, world["emp"])
    for url in ("/calendar?view=list&category=²", "/calendar?category=²"):
        r = client.get(url)
        assert r.status_code == 200
        assert "Категория не найдена" in text(r)
