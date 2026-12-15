import re
from typing import Literal

_COMMAND = re.compile(r"^#fim\s+(aur-\d+)$", re.I)
_SPACES = re.compile(r"\s+")


def template_param(text: str, limit: int = 200) -> str:
    """Variável de template: uma linha, sem espaços repetidos, até `limit` caracteres, nunca vazia."""
    clean = _SPACES.sub(" ", text or "").strip()
    if not clean:
        return "-"
    return clean if len(clean) <= limit else clean[: limit - 1].rstrip() + "…"


def _with_ninth_digit(phone: str) -> str:
    # números brasileiros antigos chegam sem o 9 depois do DDD: 55 + DDD + 8 dígitos
    if len(phone) == 12 and phone.startswith("55"):
        return phone[:4] + "9" + phone[4:]
    return phone


def same_phone(a: str, b: str) -> bool:
    return a == b or _with_ninth_digit(a) == _with_ninth_digit(b)


def find_staff(phone: str, staff: list[dict]) -> dict | None:
    return next((m for m in staff if m.get("telefone") and same_phone(phone, m["telefone"])), None)


def parse_staff_command(text: str | None) -> tuple[Literal["fim", "ajuda"], str | None]:
    match = _COMMAND.match((text or "").strip())
    if match:
        return "fim", match.group(1).upper()
    return "ajuda", None
