import datetime as dt

PROFESSIONALS: list[dict] = [
    {"id": 1, "name": "Dr. Alicio da Silva", "specialty": "Cardiologia"},
    {"id": 2, "name": "Dra. Ana Pereira", "specialty": "Dermatologia"},
    {"id": 3, "name": "Dra. Carol Gomes", "specialty": "Neurologia"},
]


def parse_datetime(value: str) -> dt.datetime:
    """Parse an ISO string (Z/offset/naive) into an aware UTC datetime. Naive means UTC."""
    text = value.strip()
    if text.endswith(("Z", "z")):
        text = text[:-1] + "+00:00"
    parsed = dt.datetime.fromisoformat(text)
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=dt.timezone.utc)
    return parsed.astimezone(dt.timezone.utc)


def _to_utc(value: dt.datetime) -> dt.datetime:
    if value.tzinfo is None:
        value = value.replace(tzinfo=dt.timezone.utc)
    return value.astimezone(dt.timezone.utc)


def _iso(value: dt.datetime) -> str:
    """Serialize like JS toISOString: 2026-12-05T11:00:00.000Z"""
    utc = _to_utc(value)
    return utc.strftime("%Y-%m-%dT%H:%M:%S.") + f"{utc.microsecond // 1000:03d}Z"


class AppointmentService:
    def __init__(self) -> None:
        now = dt.datetime.now(dt.timezone.utc)
        today_11 = now.replace(hour=11, minute=0, second=0, microsecond=0)
        tomorrow_14 = (now + dt.timedelta(days=1)).replace(
            hour=14, minute=0, second=0, microsecond=0
        )
        self._appointments: list[dict] = [
            {
                "date": _iso(today_11),
                "patientName": "Joao da Silva",
                "reason": "check-up regular",
                "professionalId": PROFESSIONALS[0]["id"],
            },
            {
                "date": _iso(tomorrow_14),
                "patientName": "Luana Costa",
                "reason": "Erupção cutânea",
                "professionalId": PROFESSIONALS[1]["id"],
            },
        ]

    def get_appointment(
        self, professional_id: int, date: dt.datetime, patient_name: str | None = None
    ) -> dict | None:
        target = _to_utc(date)
        for appt in self._appointments:
            if (
                appt["professionalId"] == professional_id
                and parse_datetime(appt["date"]) == target
                and (not patient_name or appt["patientName"] == patient_name)
            ):
                return appt
        return None

    def check_availability(self, professional_id: int, date: dt.datetime) -> bool:
        return self.get_appointment(professional_id, date) is None

    def book_appointment(
        self, professional_id: int, date: dt.datetime, patient_name: str, reason: str
    ) -> dict:
        if not self.check_availability(professional_id, date):
            raise ValueError("Horário indisponível para este profissional")
        appt = {
            "date": _iso(date),
            "patientName": patient_name,
            "reason": reason,
            "professionalId": professional_id,
        }
        self._appointments.append(appt)
        return appt

    def cancel_appointment(
        self, professional_id: int, patient_name: str, date: dt.datetime
    ) -> None:
        found = self.get_appointment(professional_id, date, patient_name)
        if found is None:
            raise ValueError("Agendamento não encontrado para cancelamento")
        self._appointments.remove(found)
