import datetime as dt

from atendimento_tecidos.content import get_content
from atendimento_tecidos.utils.dates import to_js_iso

ATTENDANTS: list[str] = ["Mariana Souza", "Carlos Lima", "Fernanda Alves"]
BUSINESS_HOURS: str = get_content().store["horario"]
SUPPORT_WHATSAPP: str = get_content().store["whatsappLink"]  # fonte única; SOCIAL_MEDIA reutiliza


class SupportService:
    def __init__(self) -> None:
        self._counter = 0

    def open_ticket(self, customer_name: str, subject: str) -> dict:
        number = self._counter + 1
        attendant = ATTENDANTS[self._counter % len(ATTENDANTS)]
        self._counter = number
        return {
            "protocol": f"AUR-{number:06d}",
            "attendant": attendant,
            "customerName": customer_name,
            "subject": subject,
            "businessHours": BUSINESS_HOURS,
            "whatsapp": SUPPORT_WHATSAPP,
            "createdAt": to_js_iso(dt.datetime.now(dt.timezone.utc)),
        }
