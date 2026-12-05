import datetime as dt

from medical_appointment.utils.dates import parse_datetime, to_js_iso, to_utc

PROFESSIONALS: list[dict] = [
    {"id": 1, "name": "Dr. Alicio da Silva", "specialty": "Cardiologia"},
    {"id": 2, "name": "Dra. Ana Pereira", "specialty": "Dermatologia"},
    {"id": 3, "name": "Dra. Carol Gomes", "specialty": "Neurologia"},
]


class AppointmentService:
    def __init__(self) -> None:
        now = dt.datetime.now(dt.timezone.utc)
        today_11 = now.replace(hour=11, minute=0, second=0, microsecond=0)
        tomorrow_14 = (now + dt.timedelta(days=1)).replace(
            hour=14, minute=0, second=0, microsecond=0
        )
        self._appointments: list[dict] = [
            {
                "date": to_js_iso(today_11),
                "patientName": "Joao da Silva",
                "reason": "check-up regular",
                "professionalId": PROFESSIONALS[0]["id"],
            },
            {
                "date": to_js_iso(tomorrow_14),
                "patientName": "Luana Costa",
                "reason": "Erupção cutânea",
                "professionalId": PROFESSIONALS[1]["id"],
            },
        ]

    def get_appointment(
        self, professional_id: int, date: dt.datetime, patient_name: str | None = None
    ) -> dict | None:
        target = to_utc(date)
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
            "date": to_js_iso(date),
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
