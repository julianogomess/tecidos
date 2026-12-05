import datetime as dt

import pytest

from medical_appointment.services.appointment_service import (
    PROFESSIONALS,
    AppointmentService,
    parse_datetime,
)


def _today_11() -> dt.datetime:
    now = dt.datetime.now(dt.timezone.utc)
    return now.replace(hour=11, minute=0, second=0, microsecond=0)


def test_professionals_seed():
    assert [p["id"] for p in PROFESSIONALS] == [1, 2, 3]
    assert PROFESSIONALS[0]["name"] == "Dr. Alicio da Silva"


def test_book_free_slot_returns_appointment():
    svc = AppointmentService()
    date = _today_11() + dt.timedelta(hours=2)
    appt = svc.book_appointment(1, date, "Maria", "dor")
    assert appt["patientName"] == "Maria"
    assert appt["professionalId"] == 1
    assert appt["reason"] == "dor"
    assert parse_datetime(appt["date"]) == date
    assert not svc.check_availability(1, date)


def test_book_taken_slot_raises():
    svc = AppointmentService()
    with pytest.raises(ValueError, match="Horário indisponível para este profissional"):
        svc.book_appointment(1, _today_11(), "Maria", "dor")


def test_cancel_existing_removes():
    svc = AppointmentService()
    svc.cancel_appointment(1, "Joao da Silva", _today_11())
    assert svc.check_availability(1, _today_11())


def test_cancel_missing_raises():
    svc = AppointmentService()
    with pytest.raises(ValueError, match="Agendamento não encontrado para cancelamento"):
        svc.cancel_appointment(1, "Ninguem", _today_11())


def test_offset_datetime_matches_same_instant():
    svc = AppointmentService()
    day = _today_11().strftime("%Y-%m-%d")
    a = parse_datetime(f"{day}T08:00:00-03:00")
    b = parse_datetime(f"{day}T11:00:00Z")
    assert a == b
    assert svc.get_appointment(1, a)["patientName"] == "Joao da Silva"


def test_naive_is_utc():
    assert parse_datetime("2026-12-06T16:00:00") == dt.datetime(
        2026, 12, 6, 16, tzinfo=dt.timezone.utc
    )


def test_instances_have_independent_seed():
    a, b = AppointmentService(), AppointmentService()
    a.cancel_appointment(1, "Joao da Silva", _today_11())
    assert b.get_appointment(1, _today_11()) is not None
