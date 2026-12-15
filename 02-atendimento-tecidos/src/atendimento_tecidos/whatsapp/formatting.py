import re

MAX_LENGTH = 4096

_BOLD = re.compile(r"\*\*(.+?)\*\*", re.S)
_UNDERLINE_BOLD = re.compile(r"__(.+?)__", re.S)
_LINK = re.compile(r"\[([^\]]+)\]\((https?://[^)\s]+)\)")
_HEADING = re.compile(r"^#{1,6}\s+(.+)$", re.M)


def mask_phone(phone: str) -> str:
    """Telefone para logs: só os 4 últimos dígitos."""
    return "***" + phone[-4:] if len(phone) > 4 else "***"


def _sanitize(text: str) -> str:
    text = _BOLD.sub(r"*\1*", text)
    text = _UNDERLINE_BOLD.sub(r"_\1_", text)
    text = _LINK.sub(r"\1: \2", text)
    return _HEADING.sub(r"*\1*", text)


def _split(text: str, limit: int) -> list[str]:
    if len(text) <= limit:
        return [text]
    for sep in ("\n\n", "\n", " "):
        cut = text.rfind(sep, 0, limit + 1)
        if cut > 0:
            head, tail = text[:cut].rstrip(), text[cut + len(sep):].lstrip()
            return [head, *_split(tail, limit)] if tail else [head]
    return [text[:limit], *_split(text[limit:], limit)]


def to_whatsapp(text: str) -> list[str]:
    """Converte a resposta para o formato do WhatsApp e divide em partes de até 4096 caracteres."""
    clean = _sanitize(text).strip()
    return [part for part in _split(clean, MAX_LENGTH) if part] if clean else []
