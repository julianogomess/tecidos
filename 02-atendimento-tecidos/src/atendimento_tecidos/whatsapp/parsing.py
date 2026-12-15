import hashlib
import hmac
from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class IncomingMessage:
    id: str
    wa_id: str
    profile_name: str | None
    kind: Literal["text", "other"]
    text: str | None


def verify_signature(raw: bytes, header: str | None, app_secret: str) -> bool:
    """Confere o cabeçalho X-Hub-Signature-256 (HMAC-SHA256 do corpo com o App Secret)."""
    if not header or not header.startswith("sha256=") or not app_secret:
        return False
    expected = hmac.new(app_secret.encode(), raw, hashlib.sha256).hexdigest()
    return hmac.compare_digest(header[len("sha256="):], expected)


def _as_list(value) -> list:
    return value if isinstance(value, list) else []


def parse_webhook(payload) -> list[IncomingMessage]:
    """Mensagens recebidas no corpo do webhook; ignora status e itens malformados."""
    found: list[IncomingMessage] = []
    if not isinstance(payload, dict):
        return found
    for entry in _as_list(payload.get("entry")):
        for change in _as_list(entry.get("changes") if isinstance(entry, dict) else None):
            value = change.get("value") if isinstance(change, dict) else None
            if not isinstance(value, dict):
                continue
            names = {
                c.get("wa_id"): (c.get("profile") or {}).get("name")
                for c in _as_list(value.get("contacts")) if isinstance(c, dict)
            }
            for msg in _as_list(value.get("messages")):
                if not isinstance(msg, dict):
                    continue
                msg_id, wa_id = msg.get("id"), msg.get("from")
                if not isinstance(msg_id, str) or not isinstance(wa_id, str) or not msg_id or not wa_id:
                    continue
                body = (msg.get("text") or {}).get("body") if msg.get("type") == "text" else None
                is_text = isinstance(body, str) and body.strip() != ""
                found.append(IncomingMessage(
                    id=msg_id,
                    wa_id=wa_id,
                    profile_name=names.get(wa_id),
                    kind="text" if is_text else "other",
                    text=body if is_text else None,
                ))
    return found
