import pytest

from calendar_app.domain.errors import ConflictError, NotFound, PermissionDenied, ValidationError
from calendar_app.services import EventService
from conftest import TZ, form


@pytest.fixture()
def svc(conn, data):
    return EventService(conn, TZ)


def test_create_event_saved_and_listed(svc, data):
    e = svc.create(data["org"], form(data))
    assert e.id and e.organizer_id == data["org"].id
    assert e.starts_at.hour == 3
    assert [x.id for x in svc.list_range()] == [e.id]


@pytest.mark.parametrize("field", ["title", "starts_at", "ends_at"])
def test_required_fields_block_saving(svc, data, field):
    with pytest.raises(ValidationError) as exc:
        svc.create(data["org"], form(data, **{field: ""}))
    assert field in exc.value.errors
    assert svc.list_range() == []


def test_end_before_start_gives_clear_error(svc, data):
    with pytest.raises(ValidationError) as exc:
        svc.create(data["org"], form(data, starts_at="2026-12-10 12:00", ends_at="2026-12-10 11:00"))
    assert "позже начала" in exc.value.errors["ends_at"]


def test_end_equal_start_rejected(svc, data):
    with pytest.raises(ValidationError):
        svc.create(data["org"], form(data, ends_at="2026-12-10 10:00"))


def test_bad_date_format(svc, data):
    with pytest.raises(ValidationError) as exc:
        svc.create(data["org"], form(data, starts_at="10.12.2026"))
    assert "формат" in exc.value.errors["starts_at"]


def test_title_too_long(svc, data):
    with pytest.raises(ValidationError):
        svc.create(data["org"], form(data, title="x" * 201))


def test_overlap_same_location_blocked(svc, data):
    svc.create(data["org"], form(data))
    with pytest.raises(ConflictError) as exc:
        svc.create(data["org2"], form(data, starts_at="2026-12-10 10:30", ends_at="2026-12-10 11:30"))
    assert exc.value.conflicts[0].title == "Обучение по ТБ"
    assert len(svc.list_range()) == 1


@pytest.mark.parametrize(
    "start,end",
    [
        ("2026-12-10 09:00", "2026-12-10 10:00"),
        ("2026-12-10 11:00", "2026-12-10 12:00"),
        ("2026-12-11 10:00", "2026-12-11 11:00"),
    ],
)
def test_touching_intervals_are_not_conflicts(svc, data, start, end):
    svc.create(data["org"], form(data))
    assert svc.create(data["org"], form(data, starts_at=start, ends_at=end)).id


@pytest.mark.parametrize(
    "start,end",
    [
        ("2026-12-10 10:00", "2026-12-10 11:00"),
        ("2026-12-10 09:00", "2026-12-10 12:00"),
        ("2026-12-10 10:15", "2026-12-10 10:45"),
        ("2026-12-10 09:30", "2026-12-10 10:01"),
    ],
)
def test_overlap_variants(svc, data, start, end):
    svc.create(data["org"], form(data))
    with pytest.raises(ConflictError):
        svc.create(data["org2"], form(data, starts_at=start, ends_at=end))


def test_same_time_other_location_ok(svc, data):
    svc.create(data["org"], form(data))
    assert svc.create(data["org2"], form(data, location_id=data["room2"].id)).id


def test_cancelled_event_frees_the_slot(svc, data):
    e = svc.create(data["org"], form(data))
    svc.cancel(data["org"], e.id)
    assert svc.create(data["org2"], form(data)).id


def test_employee_cannot_create(svc, data):
    with pytest.raises(PermissionDenied):
        svc.create(data["emp"], form(data))


def test_organizer_cannot_edit_foreign_event(svc, data):
    e = svc.create(data["org"], form(data))
    with pytest.raises(PermissionDenied):
        svc.update(data["org2"], e.id, form(data, title="Чужое"))
    with pytest.raises(PermissionDenied):
        svc.cancel(data["org2"], e.id)
    assert svc.get(e.id).title == "Обучение по ТБ"


def test_employee_cannot_edit(svc, data):
    e = svc.create(data["org"], form(data))
    with pytest.raises(PermissionDenied):
        svc.update(data["emp"], e.id, form(data))


def test_update_own_event_and_no_self_conflict(svc, data):
    e = svc.create(data["org"], form(data))
    u = svc.update(data["org"], e.id, form(data, title="Новое", ends_at="2026-12-10 11:30"))
    assert u.title == "Новое" and u.ends_at.minute == 30


def test_update_conflict_with_other_event(svc, data):
    svc.create(data["org"], form(data))
    e2 = svc.create(data["org"], form(data, starts_at="2026-12-10 12:00", ends_at="2026-12-10 13:00"))
    with pytest.raises(ConflictError):
        svc.update(data["org"], e2.id, form(data, starts_at="2026-12-10 10:30",
                                            ends_at="2026-12-10 12:30"))


def test_cancel_marks_status_and_is_idempotent(svc, data):
    e = svc.create(data["org"], form(data))
    assert svc.cancel(data["org"], e.id).is_cancelled
    assert svc.cancel(data["org"], e.id).is_cancelled
    assert svc.get(e.id).is_cancelled


def test_cancelled_event_cannot_be_edited(svc, data):
    e = svc.create(data["org"], form(data))
    svc.cancel(data["org"], e.id)
    with pytest.raises(ValidationError):
        svc.update(data["org"], e.id, form(data))


def test_admin_can_edit_and_assign_organizer(svc, data):
    e = svc.create(data["org"], form(data))
    u = svc.update(data["admin"], e.id, form(data, organizer_id=data["org2"].id))
    assert u.organizer_id == data["org2"].id


def test_admin_cannot_assign_employee_as_organizer(svc, data):
    with pytest.raises(ValidationError):
        svc.create(data["admin"], form(data, organizer_id=data["emp"].id))


def test_unknown_category_rejected(svc, data):
    with pytest.raises(ValidationError):
        svc.create(data["org"], form(data, category_id=999))


def test_get_missing_event(svc):
    with pytest.raises(NotFound):
        svc.get(12345)


def test_list_range_and_category_filter(svc, data):
    a = svc.create(data["org"], form(data))
    b = svc.create(data["org"], form(data, category_id=data["party"].id,
                                     starts_at="2026-12-20 10:00", ends_at="2026-12-20 11:00"))
    from conftest import utc
    assert [e.id for e in svc.list_range(utc(2026, 12, 1), utc(2026, 12, 15))] == [a.id]
    assert [e.id for e in svc.list_range(category_id=data["party"].id)] == [b.id]


def test_sql_injection_in_title_is_harmless(svc, data):
    e = svc.create(data["org"], form(data, title="x'); DROP TABLE events;--"))
    assert svc.get(e.id).title == "x'); DROP TABLE events;--"
