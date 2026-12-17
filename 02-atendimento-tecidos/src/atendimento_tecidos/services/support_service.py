import datetime as dt

from atendimento_tecidos.config import DEFAULT_STAFF, load_staff
from atendimento_tecidos.content import get_content
from atendimento_tecidos.utils.dates import to_js_iso

ATTENDANTS: list[str] = [m["nome"] for m in DEFAULT_STAFF]


def business_hours() -> str:
    return get_content().store["horario"]


def support_whatsapp() -> str:
    """Link de WhatsApp da loja: fonte única (as redes sociais reutilizam)."""
    return get_content().store["whatsappLink"]


class SupportService:
    """Abre chamados. Com `store`, protocolo e rodízio ficam no banco; sem ele, em memória (demo)."""

    def __init__(self, store=None, staff: list[dict] | None = None) -> None:
        self._store = store
        self._staff = staff if staff is not None else load_staff()
        self._counter = 0

    async def _assign(self, customer_name: str, subject: str, customer_phone: str | None) -> tuple[str, str]:
        names = [m["nome"] for m in self._staff]
        if self._store is not None:
            ticket = await self._store.next_ticket(customer_name, subject, customer_phone, names)
            return ticket["protocol"], ticket["attendant"]
        number = self._counter + 1
        attendant = names[self._counter % len(names)]
        self._counter = number
        return f"AUR-{number:06d}", attendant

    async def open_ticket(self, customer_name: str, subject: str, customer_phone: str | None = None) -> dict:
        protocol, attendant = await self._assign(customer_name, subject, customer_phone)
        phone = next((m["telefone"] for m in self._staff if m["nome"] == attendant), None)
        return {
            "protocol": protocol,
            "attendant": attendant,
            "attendantPhone": phone,
            "customerName": customer_name,
            "customerPhone": customer_phone,
            "subject": subject,
            "businessHours": business_hours(),
            "whatsapp": support_whatsapp(),
            "createdAt": to_js_iso(dt.datetime.now(dt.timezone.utc)),
        }
